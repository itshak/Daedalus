"use client";
import {parseScope,scopedAccounts,reconcileScope,eligibleTarget,type AccountScope} from "../lib/account-scope";
import {lifecycleDisplay,sessionDisplay,sessionIndicator} from "../lib/lifecycle-display";
import {AccountScopeSelector} from "./account-scope-selector";
import {ReleasePanel} from "./release-panel";
import {AdminStatusPanel} from "./admin-status-panel";
import {ReviewedBatchProvider,ReviewedBatchPanel} from "./reviewed-batch-queue";
import Image from "next/image";
import { LanguageSelector, useLanguage } from "@/components/language-provider";
import { formatNumber, formatDate } from "@/lib/i18n";
import { militaryInventory, type MilitaryRow } from "@/lib/military-inventory";
import { flexRender, getCoreRowModel, getSortedRowModel, useReactTable, type ColumnDef, type SortingState } from "@tanstack/react-table";
import { WarehouseCache, settleWarehouseReads, WAREHOUSE_TTL_MS, savedPage, filterWarehouseRows, warehouseIsland, type DashboardPage, type WarehouseCity, type WarehouseResult, type WarehouseResource } from "@/lib/warehouse-dashboard";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {WorldReportsPanel} from "./world-reports-panel";
import { ActivityHistory } from "./activity-history";
import {LogicalTaskMonitor} from "./logical-task-monitor";
import { RecoveryPanel } from "./recovery-panel";
import {ALL_SELECTED_ACCOUNTS,isAccountWideReviewTask,supportsAllSelected} from "../lib/account-wide-review";
import {AccountWideEditor} from "./account-wide-editor";
import { NativeAutomationEditor } from "./native-automation-editor";
import { VacationEditor } from "./vacation-editor";
import { AttackEditor } from "./attack-editor";
import { GrindEditor } from "./grind-editor";
import { TrainingEditor } from "./training-editor";
import { StationEditor } from "./station-editor";
import { NewBuildingEditor } from "./new-building-editor";
import { LayoutEditor } from "./layout-editor";
import { ProductionPanel } from "./production-panel";
import { WorkerEditor } from "./worker-editor";
import { DonationEditor } from "./donation-editor";
import { ConstructionEditor } from "./construction-editor";
import { NativeDomainEditor } from "./native-domain-editor";
import { NativeCityEditor } from "./native-city-editor";
import { isCityTask, isDomainTask, isNativeTask, isWorkerTask, playerNames } from "@/lib/native-task-contract";
import {
  Activity, ArrowDownToLine, ArrowRight, Bell, Building2, CheckCircle2, ChevronDown,
  ChevronRight, CircleAlert, CircleHelp, ClipboardList, CloudOff, Compass,
  Download, Filter, Landmark, Layers3, LayoutDashboard, LockKeyhole,
  LogOut, Menu, Moon, MoreHorizontal, Printer, RefreshCw, Search, Settings2,
  ShieldCheck, Ship, Sun, UsersRound, Warehouse, Workflow, X
} from "lucide-react";

type Account = { id: string; email?: string | null; world?: string; player?: string; label?: string; name?: string; enabled?: boolean; session_status?: string; lifecycle?: unknown; synthetic?: boolean };
type Page = DashboardPage;
type Result = Record<string, unknown>;
const NAV: { id: Page; title: string; icon: typeof LayoutDashboard; subtitle: string }[] = [
  { id: "overview", title: "Overview", icon: LayoutDashboard, subtitle: "Your workspace at a glance" },
  { id: "accounts", title: "Accounts", icon: UsersRound, subtitle: "Players, worlds and sessions" },
  { id: "warehouses", title: "Warehouses", icon: Warehouse, subtitle: "One combined report across your accounts" },
  { id: "production", title: "Production", icon: Layers3, subtitle: "City workforce and resource capacity" },
  { id: "automations", title: "Automations", icon: Workflow, subtitle: "Supported game operations" },
  { id: "military", title: "Military", icon: ShieldCheck, subtitle: "Troops, fleets and movements" },
  { id: "activity", title: "Tasks", icon: Activity, subtitle: "Tasks, receipts and reconciliation" },
  { id: "settings", title: "Settings", icon: Settings2, subtitle: "Preferences, access and connection" }
];
const RESOURCES = ["wood", "wine", "marble", "glass", "sulfur"] as const;
type Resource = (typeof RESOURCES)[number];
// Native Ikariam top-bar sprite dimensions, not the larger island-resource paintings.
const RESOURCE_ICON_SIZE: Record<Resource, {width: number; height: number}> = {
  wood: {width: 25, height: 20},
  wine: {width: 24, height: 20},
  marble: {width: 25, height: 19},
  glass: {width: 23, height: 18},
  sulfur: {width: 25, height: 19},
};
function ResourceIcon({resource, small = false}: {resource: Resource; small?: boolean}) {
  return <Image
    src={`/ikariam-resources/${resource}.webp`}
    alt=""
    aria-hidden="true"
    width={RESOURCE_ICON_SIZE[resource].width}
    height={RESOURCE_ICON_SIZE[resource].height}
    className={small ? "resource-image resource-image-small" : "resource-image"}
    unoptimized
  />;
}

const TASK_GROUPS = [
  { name: "City & research", icon: Building2, tasks: ["constructionList", "research", "tavernManager", "loginDaily", "activateMiracle", "activateShrine","modifyProduction","modifyAcademyWorkers","modifyTempleWorkers","reorganizeCityBuildings","constructBuilding"] },
  { name: "Resources & trade", icon: Layers3, tasks: ["fillCityWarehouse", "sendResources", "resourceTransportManager", "consolidateResources", "distributeResources", "buyResources", "sellResources", "donate", "donationBot"] },
  { name: "Military & missions", icon: Ship, tasks: ["trainArmy", "UpgradeUnits", "stationArmy", "attackBarbarians", "autoBarbarians", "autoPirate"] },
  { name: "Alerts & exploration", icon: Compass, tasks: ["alertAttacks", "alertLowWine", "searchForIslandSpaces", "testTelegramBot", "testDiscordBot"] },
  { name: "System & advanced", icon: Settings2, tasks: ["dumpWorld", "viewArmy", "shipMovements"] }
];
const INVENTORIES: Record<string, { resource: string; scope: "account" | "city"; title: string }> = {
  research: {resource: "academies", scope: "account", title: "Academy research & cooldowns"},
  tavernManager: {resource: "taverns", scope: "account", title: "City taverns & wine"},
  activateMiracle: {resource: "miracles", scope: "account", title: "Miracles & cooldowns"},
  activateShrine: {resource: "shrine-status", scope: "account", title: "Shrine status"},
  autoPirate: {resource: "pirate-fortresses", scope: "account", title: "Pirate fortresses"},
  trainArmy: {resource: "trainable-units", scope: "city", title: "Trainable units"},
  UpgradeUnits: {resource: "workshop-upgrades", scope: "city", title: "Workshop upgrades"},
  buyResources: {resource: "market-quotes", scope: "city", title: "Market offers"},
  sellResources: {resource: "market-quotes", scope: "city", title: "Market offers"},
  viewArmy: {resource: "military", scope: "account", title: "Military inventory"},
  shipMovements: {resource: "ship-movements", scope: "account", title: "Ship movements"}
};
function name(a: Account) { return a.email || a.name || a.player || a.id; }
function readable(text: string) { if(text==="fillCityWarehouse")return "Fill city warehouse"; return text.replace(/([a-z])([A-Z])/g, "$1 $2").replace(/[_-]/g, " ").replace(/\b\w/g, c => c.toUpperCase()); }
function accountWorld(a: Account) { return a.world || "Unknown world"; }
function safeCsv(value: unknown) { const str=String(value??""); const protectedValue=/^[=+@-]/.test(str)?"'"+str:str;return '"'+protectedValue.replace(/"/g,'""')+'"'; }
async function controller<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch("/api/controller/" + path, { ...init, cache: "no-store", headers: { ...(init?.body ? { "Content-Type": "application/json" } : {}), ...init?.headers } });
  if (!response.ok) {
    const details = await response.json().catch(() => ({}));
    throw new Error(details.error || "Unable to load this resource");
  }
  return await response.json() as T;
}
function download(filename: string, contents: string, mime: string) {
  const url = URL.createObjectURL(new Blob([contents], { type: mime }));
  const element = document.createElement("a"); element.href = url; element.download = filename; element.click();
  setTimeout(() => URL.revokeObjectURL(url), 400);
}
function Status({ ok, label }: { ok: boolean | null; label: string }) {
  return <span className={"status " + (ok === true ? "status-ok" : ok === false ? "status-error" : "status-neutral")}>
    <span className="status-dot" /> {label}
  </span>;
}
function LifecycleDetails({account, receivedAge}:{account:Account; receivedAge?: number}) {
  const {t:tr,locale}=useLanguage();
  const view=lifecycleDisplay(account, receivedAge !== undefined ? { receivedAge } : {});
  if(!view)return null;
  return <div className="muted"><small>{tr("Worker")}: {tr(readable(view.worker))} · {tr("Recovery")}: {tr(readable(view.policy))} · {tr("Readiness")}: {tr(readable(view.readiness))}</small><small style={{display:"block"}}>{tr(readable(view.freshness))}{view.observed_at!==null?" · "+formatDate(new Date(view.observed_at*1000).toISOString(),locale):""}</small></div>;
}
function Empty({ title, description, icon: Icon = CircleHelp }: { title: string; description: string; icon?: typeof CircleHelp }) {
  return <div className="empty-state"><div className="empty-glyph"><Icon size={24}/></div><strong>{title}</strong><p>{description}</p></div>;
}
function DataTable({ rows }: { rows: Record<string, unknown>[] }) {
  const { t: tr } = useLanguage();
  if (!rows.length) return <Empty title={tr("No observed records")} description={tr("The backend has not returned any items for this view.")} />;
  const keys = Array.from(new Set(rows.flatMap(r=>Object.keys(r)))).filter(k=>!["account_id","raw","cookie","token"].includes(k)).slice(0,10);
  return <div className="table-scroll"><table><thead><tr>{keys.map(k=><th key={k}>{tr(readable(k))}</th>)}</tr></thead><tbody>
    {rows.map((row,i)=><tr key={i}>{keys.map(k=><td key={k}>{typeof row[k]==="object" && row[k]!==null ? tr("Details available in controller") : String(row[k] ?? "—")}</td>)}</tr>)}
  </tbody></table></div>;
}

function MilitaryInventoryDetails({ data, accountId }: {data: Result; accountId: string}) {
  const { t: tr, locale } = useLanguage();
  const inventory = militaryInventory(data, accountId);
  if (!inventory) return <div role="alert" className="inline-error">{tr("Military inventory unavailable. Check account connection and refresh.")}</div>;
  function unitsTable(rows: MilitaryRow[], group: "troops" | "fleet") {
    return <div className="military-group"><h4>{tr(group === "troops" ? "Troops by city" : "Fleet by city")}</h4>
      <div className="table-scroll"><table><thead><tr><th>{tr("City")}</th><th>{tr(group === "troops" ? "Unit" : "Ship")}</th><th>{tr("Count")}</th></tr></thead>
      <tbody>{rows.map((row, index) => <tr key={`${row.cityId}:${index}`}><td>{row.city}</td><td>{row.unit ?? tr(group === "troops" ? "No troops" : "No ships")}</td><td>{formatNumber(row.amount, locale)}</td></tr>)}</tbody></table></div>
      {!rows.length && <p>{tr("No observed records")}</p>}
      <div className="key-value"><span>{tr("Total")}</span><strong>{formatNumber(rows.reduce((total, row) => total + row.amount, 0), locale)}</strong></div>
    </div>;
  }
  return <div>{unitsTable(inventory.troops, "troops")}{unitsTable(inventory.fleet, "fleet")}<div className="key-value"><span>{tr("Observed at")}</span><strong>{formatDate(new Date(inventory.observedAt * 1000).toISOString(), locale)}</strong></div></div>;
}

function InventoryDetails({ data }: { data: Result }) {
  const { t: tr } = useLanguage();
  const entries = Object.entries(data).filter(([key]) => !["account_id", "raw", "cookie", "token", "synthetic_demo"].includes(key));
  return <div>{entries.map(([key, value]) => <div key={key} className="military-group">
    <strong className="table-label">{tr(readable(key))}</strong>
    {Array.isArray(value) ? <DataTable rows={value.filter(x => x && typeof x === "object") as Record<string, unknown>[]} />
      : value && typeof value === "object" ? <DataTable rows={Object.entries(value).map(([name, v]) => ({name, value: typeof v === "object" ? tr("See controller details") : v}))} />
      : <div className="key-value"><span>{tr(readable(key))}</span><strong>{String(value ?? tr("Unknown"))}</strong></div>}
  </div>)}</div>;
}

type CenterProps={operatorId:string; email:string;role:string;webVersion:string;webRevision:string|null};
export function ControlCenter(props:CenterProps) {
  // The operator ID namespaces the preference without storing email or game data.
  return <AccountWorkspace key={props.operatorId+":"+props.role} {...props}/>;
}
function AccountWorkspace(props:CenterProps) {
  const storageKey="daedalus-account-scope:"+props.operatorId;
  const [scope,setScope]=useState<AccountScope|null>(null);
  useEffect(()=>{try{setScope(parseScope(localStorage.getItem(storageKey)));}catch{setScope({mode:"explicit",ids:[]});}},[storageKey]);
  const change=useCallback((next:AccountScope)=>{setScope(next);try{localStorage.setItem(storageKey,JSON.stringify(next));}catch{}},[storageKey]);
  if(scope===null)return null;
  // Remount on working-context changes: in-flight reads, city fields and all
  // unsubmitted review tokens belong to the previous context, not this one.
  return <ScopedControlCenter key={JSON.stringify(scope)} {...props} scope={scope} changeScope={change} storageKey={storageKey}/>;
}
function ScopedControlCenter({email,role,webVersion,webRevision,scope,changeScope,storageKey}:CenterProps&{scope:AccountScope;changeScope:(scope:AccountScope)=>void;storageKey:string}) {
  const { t: tr, locale } = useLanguage();
  const format = (value: number | null | undefined) => formatNumber(value, locale);
  const [page, setPage] = useState<Page>("overview");
  const [sidebar, setSidebar] = useState(false);
  const [theme, setTheme] = useState<"light"|"dark">("light");
  const [search, setSearch] = useState("");
  const searchRef = useRef<HTMLInputElement>(null);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [accountsReceivedAt, setAccountsReceivedAt] = useState<number | null>(null);
  const [freshnessNow, setFreshnessNow] = useState<number>(() => Date.now());
  const [health, setHealth] = useState<Result | null>(null);
  const [capabilities, setCapabilities] = useState<Result | null>(null);
  const [loadError, setLoadError] = useState("");
  const [busy, setBusy] = useState(true);
  const [reload, setReload] = useState(0);
  const [manageAll,setManageAll]=useState(false);
  const [warehouseViewScope,setWarehouseViewScope]=useState("");
  const [warehouseMap, setWarehouseMap] = useState<Record<string, WarehouseResult>>({});
  const [warehouseErrors, setWarehouseErrors] = useState<Record<string,string>>({});
  const [reportLoading, setReportLoading] = useState(false);
  const [onlyLarge, setOnlyLarge] = useState(false);
  const [warehouseQuery, setWarehouseQuery] = useState("");
  const [islandFilter, setIslandFilter] = useState("all");
  const [resourceFilter, setResourceFilter] = useState<WarehouseResource | "all">("all");
  const [minimumResource, setMinimumResource] = useState(0);
  const [warehouseSorting, setWarehouseSorting] = useState<SortingState>([{id:"island",desc:false},{id:"city",desc:false}]);
  const [warehouseUpdated, setWarehouseUpdated] = useState<number | null>(null);
  const warehouseCache = useRef(new WarehouseCache());
  const [accountQuery, setAccountQuery] = useState("");
  const [militaryData, setMilitaryData] = useState<Record<string,Result>>({});
  const [militaryErrors, setMilitaryErrors] = useState<Record<string,string>>({});
  const [militaryTab, setMilitaryTab] = useState<"troops"|"movements">("troops");
  const [taskData, setTaskData] = useState<Record<string,Result>>({});
  const [taskErrors, setTaskErrors] = useState<Record<string,string>>({});
  const [pendingAction, setPendingAction] = useState("");
  const [actionMessage, setActionMessage] = useState("");
  const [logoutError,setLogoutError]=useState(false);
  const [automationGroup, setAutomationGroup] = useState("All");
  const [automationQuery, setAutomationQuery] = useState("");
  const operationGroups = useMemo(() => {
    const registered = Array.isArray(capabilities?.operations)
      ? (capabilities.operations as Result[]).map(o=>o.name).filter((n):n is string=>typeof n==="string" && /^[A-Za-z][A-Za-z0-9_]{0,79}$/.test(n))
      : null;
    const groups = TASK_GROUPS.map(g=>({...g,tasks:registered ? g.tasks.filter(t=>registered.includes(t)) : g.tasks}));
    if (registered) {
      const known = new Set(groups.flatMap(g=>g.tasks));
      const other = [...new Set(registered)].filter(t=>!known.has(t)).sort();
      if(other.length)groups.push({name:"Other operations",icon:Settings2,tasks:other});
    }
    return groups.filter(g=>g.tasks.length);
  },[capabilities]);
  const operationWorkflows = useMemo(() => {
    const result: Record<string, Result> = {};
    if (Array.isArray(capabilities?.operations)) {
      for (const entry of capabilities.operations as Result[]) {
        if (typeof entry.name === "string" && entry.workflow && typeof entry.workflow === "object") result[entry.name] = entry.workflow as Result;
      }
    }
    return result;
  }, [capabilities]);
  const [chosenTask, setChosenTask] = useState("constructionList");
  const selectedWorkflow = operationWorkflows[chosenTask];
  const nativeAllowed = !selectedWorkflow || selectedWorkflow.web === "native";
  const existingPage = selectedWorkflow?.web === "existing_view" && (selectedWorkflow.view === "military" || selectedWorkflow.view === "overview" || selectedWorkflow.view === "activity" || selectedWorkflow.view === "settings") ? selectedWorkflow.view : null;
  const [chosenAccount, setAutomationAccount] = useState("");
  const eligibleAccounts=useMemo(()=>scopedAccounts(accounts,scope).filter(a=>a.enabled===true),[accounts,scope]);
  const [alertScope, setAlertScope] = useState<"one"|"selected"|"all">("one");
  const [alertSelected,setAlertSelected]=useState<string[]>([]);
  useEffect(()=>{setAlertSelected(previous=>previous.filter(id=>eligibleAccounts.some(a=>a.id===id)));},[eligibleAccounts]);
  const isAlert=chosenTask==="alertAttacks"||chosenTask==="alertLowWine";
  const allSelected=chosenAccount===ALL_SELECTED_ACCOUNTS&&supportsAllSelected(chosenTask)&&eligibleAccounts.length>1;
  const batchAccounts=allSelected?eligibleAccounts:isAlert&&alertScope!=="one"?eligibleAccounts.filter(a=>alertScope==="all"||alertSelected.includes(a.id)):undefined;
  const automationAccount=batchAccounts?batchAccounts[0]?.id??"":eligibleTarget(eligibleAccounts.map(a=>a.id),chosenAccount);
  useEffect(()=>{if(chosenAccount&&(!eligibleAccounts.some(a=>a.id===chosenAccount)&&!allSelected))setAutomationAccount("");},[chosenAccount,eligibleAccounts,allSelected]);
  const [cities, setCities] = useState<Record<string,unknown>[]>([]);
  const [citiesStamp,setCitiesStamp]=useState("");
  const [inventoryStamp,setInventoryStamp]=useState("");
  const [selectedCity, setSelectedCity] = useState("");
  const [automationError, setAutomationError] = useState("");
  const [preflight, setPreflight] = useState<Result | null>(null);
  const [inventory, setInventory] = useState<Result | null>(null);
  const [inventoryBusy, setInventoryBusy] = useState(false);
  const [inventoryError, setInventoryError] = useState("");
  const [marketResource, setMarketResource] = useState(0);
  const [marketSide, setMarketSide] = useState("buy");

  useEffect(() => {
    try { const stored = localStorage.getItem("daedalus-appearance"); if (stored === "dark") setTheme("dark"); setPage(savedPage(localStorage.getItem("daedalus-page"))); } catch {}
  }, []);
  useEffect(() => { try { localStorage.setItem("daedalus-appearance", theme); } catch {} }, [theme]);
  useEffect(() => {
    const cache=warehouseCache.current;
    const clear=()=>{cache.clear();setWarehouseMap({});setWarehouseUpdated(null);};
    window.addEventListener("offline",clear);
    return ()=>{window.removeEventListener("offline",clear);cache.clear();};
  },[email,role]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {e.preventDefault();searchRef.current?.focus();} };
    window.addEventListener("keydown", key); return () => window.removeEventListener("keydown", key);
  }, []);

  useEffect(() => {
    let alive=true; let timer:ReturnType<typeof setTimeout>|undefined;
    setBusy(true);setLoadError("");
    // Health and capabilities do not block inventory rendering.
    void Promise.allSettled([controller<Result>("health"),controller<Result>("capabilities")]).then(results=>{
      if(!alive)return;
      setHealth(results[0].status==="fulfilled"?results[0].value:null);
      setCapabilities(results[1].status==="fulfilled"?results[1].value:null);
    });
    const load=async(initial:boolean)=>{
      let repeat=!initial;
      try{
        const response=await controller<{accounts:Account[],observed_inventory?:boolean}>("accounts?view=observed");
        if(!alive)return;
        if(!Array.isArray(response.accounts))throw new Error("Account inventory unavailable");
        repeat=response.observed_inventory===true;
        const rows=response.accounts;
        const next=reconcileScope(scope,rows.map(a=>a.id));
        if(next!==scope){changeScope(next);return;}
        setAccounts(rows);
        const stamped=Date.now();
        setAccountsReceivedAt(stamped);setFreshnessNow(stamped);setLoadError("");
      }catch(error){
        if(!alive)return;
        if(initial){setAccounts([]);setAccountsReceivedAt(null);}
        else setAccounts(previous=>previous.map(a=>({...a,session_status:"unknown",lifecycle:null})));
        warehouseCache.current.clear();setWarehouseMap({});setWarehouseUpdated(null);
        setLoadError(error instanceof Error?error.message:"Backend unavailable");
      }finally{
        if(alive){
          setBusy(false);
          // Only a backend explicitly supporting the inexpensive observation
          // inventory is polled. Older APIs retain manual live refresh.
          if(repeat)timer=setTimeout(()=>void load(false),10_000);
        }
      }
    };
    void load(true);
    return ()=>{alive=false;if(timer!==undefined)clearTimeout(timer);};
  },[reload,scope,changeScope]);

  const workingAccounts=useMemo(()=>scopedAccounts(accounts,scope),[accounts,scope]);
  const scopeIds=useMemo(()=>workingAccounts.map(a=>a.id),[workingAccounts]);
  const scopeKey=JSON.stringify(scopeIds);
  const managedAccounts=manageAll?accounts:workingAccounts;
  const filteredAccounts=managedAccounts.filter(a=>(name(a)+" "+accountWorld(a)+" "+(a.player||"")).toLowerCase().includes(accountQuery.toLowerCase()));

  const warehouseScope = JSON.stringify(scopeIds.map(id=>{
    const account=accounts.find(a=>a.id===id);
    return [id,account?.world,account?.player,account?.session_status,account?.enabled];
  }));
  useEffect(() => {
    if(page!=="warehouses" || busy)return;
    let live=true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const cache=warehouseCache.current;
    const identities=JSON.parse(warehouseScope) as [string,string|undefined,string|undefined,string|undefined,boolean|undefined][];
    const key=(identity: typeof identities[number])=>JSON.stringify([email,role,...identity]);
    let generation=0;
    const unavailable=()=>{if(live){setWarehouseViewScope(warehouseScope);setWarehouseMap({});setWarehouseErrors(Object.fromEntries(identities.map(([id])=>[id,"Warehouse response unavailable"])));setWarehouseUpdated(null);setReportLoading(false);}};
    const load=async()=>{
      const current=++generation;
      if(timer!==undefined)clearTimeout(timer);
      if(!navigator.onLine){cache.clear();unavailable();return;}
      const misses=identities.some(identity=>!cache.fresh(key(identity)));
      setReportLoading(misses);
      setWarehouseViewScope(warehouseScope);
      setWarehouseMap(Object.fromEntries(identities.flatMap(identity=>{const entry=cache.fresh(key(identity));return entry?[[identity[0],entry.value]]:[];})));
      setWarehouseErrors({});
      if(misses)setWarehouseUpdated(null);
      const active=()=>live&&current===generation&&navigator.onLine;
      const data:Record<string,WarehouseResult>={}, errors:Record<string,string>={};
      await settleWarehouseReads(identities,identity=>cache.read(key(identity),identity[0],async()=>{
        const result=await controller<WarehouseResult>("warehouses/"+encodeURIComponent(identity[0]));
        if(result.account_id!==identity[0]||!Array.isArray(result.cities)||!result.cities.length)throw new Error("Warehouse response unavailable");
        return result;
      }),active,(i,r)=>{
        const id=identities[i][0];
        if(r.status==="fulfilled"){data[id]=r.value;setWarehouseMap(previous=>({...previous,[id]:r.value}));}
        else {errors[id]=r.reason instanceof Error?r.reason.message:"Unavailable";setWarehouseErrors(previous=>({...previous,[id]:errors[id]}));}
      });
      if(!active())return;
      setWarehouseMap(data);setWarehouseErrors(errors);setReportLoading(false);
      const times=identities.flatMap(identity=>{const entry=cache.fresh(key(identity));return entry?[entry.at]:[];});
      setWarehouseUpdated(times.length?Math.min(...times):null);
      if(Object.keys(errors).length===0&&times.length){
        timer=setTimeout(load,Math.max(1000,Math.min(...times)+WAREHOUSE_TTL_MS-Date.now()));
      }else if(times.length){
        // Do not retry a failed/partial provider read on a timer. Expire
        // successes normally and leave explicit refresh to the operator.
        const expire=()=>{
          if(!active())return;
          const fresh=identities.flatMap(identity=>{
            const entry=cache.fresh(key(identity));
            return entry?[[identity[0],entry] as const]:[];
          });
          setWarehouseMap(Object.fromEntries(fresh.map(([id,entry])=>[id,entry.value])));
          setWarehouseUpdated(fresh.length?Math.min(...fresh.map(([,entry])=>entry.at)):null);
          if(fresh.length)timer=setTimeout(expire,Math.max(1000,Math.min(...fresh.map(([,entry])=>entry.at))+WAREHOUSE_TTL_MS-Date.now()));
        };
        timer=setTimeout(expire,Math.max(1000,Math.min(...times)+WAREHOUSE_TTL_MS-Date.now()));
      }
    };
    const offline=()=>{generation++;if(timer!==undefined)clearTimeout(timer);cache.clear();unavailable();};
    window.addEventListener("offline",offline);window.addEventListener("online",load);
    void load();
    return ()=>{live=false;if(timer!==undefined)clearTimeout(timer);window.removeEventListener("offline",offline);window.removeEventListener("online",load);};
  },[page,warehouseScope,reload,busy,email,role]);

  useEffect(() => {
    if(page!=="military"&&page!=="activity")return;
    let live=true;
    const resource=page==="military"?(militaryTab==="troops"?"military":"ship-movements"):"tasks";
    let timer: ReturnType<typeof setTimeout>|undefined;
    if(page==="military"){setMilitaryData({});setMilitaryErrors({});}
    const load=()=>Promise.allSettled(scopeIds.map(id=>controller<Result>("accounts/"+encodeURIComponent(id)+"/"+resource))).then(results=>{
      if(!live)return;
      const data:Record<string,Result>={}, errors:Record<string,string>={};
      results.forEach((r,i)=>{if(r.status==="fulfilled"){if(r.value?.account_id!==scopeIds[i]||(page==="military"&&resource==="military"&&!militaryInventory(r.value,scopeIds[i])))errors[scopeIds[i]]="Military inventory unavailable. Check account connection and refresh.";else data[scopeIds[i]]=r.value;}else errors[scopeIds[i]]=r.reason instanceof Error?r.reason.message:"Unavailable";});
      if(page==="activity"){setTaskData(data);setTaskErrors(errors);timer=setTimeout(load,5000);}
      else {setMilitaryData(data);setMilitaryErrors(errors);}
    });
    void load();
    return ()=>{live=false;if(timer!==undefined)clearTimeout(timer);};
  // eslint-disable-next-line react-hooks/exhaustive-deps
  },[page,scopeKey,warehouseScope,militaryTab,reload]);

  const cityContext=JSON.stringify([automationAccount,chosenTask,reload,warehouseScope]);
  const inventoryContext=JSON.stringify([cityContext,selectedCity,marketResource,marketSide]);
  useEffect(()=>{
    if(page!=="automations")return;
    const id=automationAccount;
    setSelectedCity("");setCities([]);setPreflight(null);setInventory(null);setAutomationError("");
    if(!id || !nativeAllowed || allSelected)return;
    let live=true;
    Promise.allSettled([
      controller<{account_id:string;cities:Record<string,unknown>[]}>("accounts/"+encodeURIComponent(id)+"/cities"),
      controller<Result>("accounts/"+encodeURIComponent(id)+"/tasks/preflight?task="+encodeURIComponent(chosenTask))
    ]).then(results=>{
      if(!live)return;
      if(results[0].status==="fulfilled"&&results[0].value.account_id===id){setCities(results[0].value.cities??[]);setCitiesStamp(cityContext);}
      else setAutomationError("Cities could not be loaded from the authenticated worker.");
      if(results[1].status==="fulfilled"&&results[1].value.account_id===id&&results[1].value.task===chosenTask)setPreflight(results[1].value);
    });
    return ()=>{live=false};
  // eslint-disable-next-line react-hooks/exhaustive-deps
  },[page,chosenTask,automationAccount,reload,nativeAllowed,warehouseScope,cityContext,allSelected]);

  useEffect(() => {
    const observation = INVENTORIES[chosenTask];
    if (page !== "automations" || !observation || !automationAccount || (observation.scope === "city" && (!selectedCity || citiesStamp!==cityContext))) {
      setInventory(null); setInventoryBusy(false); setInventoryError(""); return;
    }
    let live = true;
    setInventoryBusy(true); setInventoryError(""); setInventory(null);
    const url = "accounts/" + encodeURIComponent(automationAccount)
      + (observation.scope === "city" ? "/cities/" + encodeURIComponent(selectedCity) : "")
      + "/" + observation.resource
      + (observation.resource === "market-quotes" ? "?resource_type=" + marketResource + "&side=" + encodeURIComponent(marketSide) : "");
    controller<Result>(url).then(data => {if (live && data.account_id===automationAccount){setInventory(data);setInventoryStamp(inventoryContext);}else if(live)setInventoryError("Current inventory unavailable");})
      .catch(error => {if (live) setInventoryError(error instanceof Error ? error.message : "Current inventory unavailable");})
      .finally(() => {if (live) setInventoryBusy(false);});
    return () => {live = false;};
  }, [page, chosenTask, automationAccount, selectedCity, marketResource, marketSide, reload,warehouseScope,inventoryContext,citiesStamp,cityContext]);

  const automationNames=useMemo(()=>playerNames(accounts.map(({id,player,world})=>({id,player,world}))),[accounts]);
  // Warehouse reports identify the game player, never the login email.
  const warehouseNames=useMemo(()=>playerNames(accounts.map(({id,player,world})=>({id,player,world}))),[accounts]);
  const accountById=useMemo(()=>Object.fromEntries(accounts.map(a=>[a.id,a])) as Record<string,Account>,[accounts]);
  const productionAccounts=useMemo(()=>workingAccounts.map(a=>({id:a.id,name:automationNames[a.id]??a.id,enabled:a.enabled===true})),[workingAccounts,automationNames]);
  const rows=useMemo(()=>warehouseViewScope===warehouseScope&&!busy?scopeIds.flatMap(id=>(warehouseMap[id]?.cities??[])):[],[scopeIds,warehouseMap,warehouseViewScope,warehouseScope,busy]);
  const warehouseAccount=useCallback((id:string)=>({name:warehouseNames[id]??id,world:accountWorld(accountById[id]||{id})}),[accountById,warehouseNames]);
  const islands=useMemo(()=>[...new Set(rows.map(city=>warehouseIsland(city,warehouseAccount(city.account_id).world)))].sort((a,b)=>a.localeCompare(b,locale,{numeric:true})),[rows,warehouseAccount,locale]);
  const filteredRows=useMemo(()=>filterWarehouseRows(rows,{query:warehouseQuery,island:islandFilter,resource:resourceFilter,minimum:minimumResource,onlyLarge},warehouseAccount),[rows,warehouseQuery,islandFilter,resourceFilter,minimumResource,onlyLarge,warehouseAccount]);
  const columns=useMemo<ColumnDef<WarehouseCity>[]>(()=>[
    {id:"island",accessorFn:c=>warehouseIsland(c,warehouseAccount(c.account_id).world)||undefined,header:tr("Island"),cell:({row})=>row.original.island||tr("Island unknown"),sortUndefined:"last"},
    {id:"city",accessorKey:"city_name",header:tr("City")},
    {id:"account",accessorFn:c=>warehouseAccount(c.account_id).name,header:tr("Account")},
    ...RESOURCES.map(k=>({id:k,accessorFn:(c:WarehouseCity)=>c.resources?.unsecured?.[k]??undefined,header:()=> <span className="resource-heading"><ResourceIcon resource={k} small/>{tr(readable(k))}</span>,cell:({getValue}: {getValue:()=>unknown})=>formatNumber(getValue() as number|undefined,locale),sortUndefined:"last" as const,meta:{numeric:true}})),
    {id:"capacity",accessorFn:c=>c.resources?.capacity??undefined,header:tr("Capacity"),cell:({getValue})=>formatNumber(getValue() as number|undefined,locale),sortUndefined:"last",meta:{numeric:true}}
  ],[warehouseAccount,tr,locale]);
  const warehouseTable=useReactTable({data:filteredRows,columns,state:{sorting:warehouseSorting},onSortingChange:setWarehouseSorting,getCoreRowModel:getCoreRowModel(),getSortedRowModel:getSortedRowModel(),getRowId:c=>c.account_id+":"+c.city_id});
  const displayedRows=warehouseTable.getRowModel().rows.map(row=>row.original);
  const resourceTotals=Object.fromEntries(RESOURCES.map(k=>[k,{value:filteredRows.reduce((sum,c)=>sum+(c.resources?.unsecured?.[k]??0),0),complete:filteredRows.every(c=>typeof c.resources?.unsecured?.[k]==="number") && Object.keys(warehouseErrors).length===0 && !reportLoading}])) as Record<(typeof RESOURCES)[number], {value:number;complete:boolean}>;
  useEffect(() => {
    if (accountsReceivedAt === null) return;
    const timer = window.setInterval(() => setFreshnessNow(Date.now()), 10_000);
    return () => window.clearInterval(timer);
  }, [accountsReceivedAt]);
  const receivedAge = accountsReceivedAt !== null ? Math.max(0, (freshnessNow - accountsReceivedAt) / 1000) : undefined;
  const freshnessOpts = receivedAge !== undefined ? { receivedAge } : {};
  const countConnected=workingAccounts.filter(a=>sessionDisplay(a, freshnessOpts)==="authenticated").length;
  const errorCount=Object.keys(warehouseErrors).length;
  const pageInfo=NAV.find(n=>n.id===page)!;
  const refresh=()=>{warehouseCache.current.clear();setWarehouseMap({});setWarehouseUpdated(null);setReload(v=>v+1);};
  const go=(target:Page)=>{try{localStorage.setItem("daedalus-page",target);}catch{}setPage(target);setManageAll(false);setSearch("");setSidebar(false);setActionMessage("");};
  const exportRows=(kind:"csv"|"json"|"txt")=>{
    const cols=displayedRows.map(city=>({
      account:warehouseAccount(city.account_id).name,world:warehouseAccount(city.account_id).world,
      island:city.island||"—",city:city.city_name,city_id:city.city_id,
      ...Object.fromEntries(RESOURCES.map(r=>[r,city.resources?.unsecured?.[r]??null])),
      captured_at:city.captured_at||null
    }));
    if(kind==="json")download("daedalus-warehouses.json",JSON.stringify({rows:cols,unavailable_accounts:Object.keys(warehouseErrors)},null,2),"application/json");
    if(kind==="csv"){const keys=["account","world","island","city","city_id",...RESOURCES,"captured_at"];download("daedalus-warehouses.csv",keys.join(",")+"\n"+cols.map(r=>keys.map(k=>safeCsv(r[k as keyof typeof r])).join(",")).join("\n"),"text/csv");}
    if(kind==="txt")download("daedalus-warehouses.txt",cols.map(r=>[r.account,r.world,r.island,r.city,...RESOURCES.map(k=>tr(readable(k))+": "+(r[k as keyof typeof r]??tr("Unknown")))].join(" | ")).join("\n"),"text/plain");
  };
  const safeAction=async (path:string, body:unknown, key:string)=>{
    setPendingAction(key);setActionMessage("");
    try { await controller<Result>(path,{method:"POST",body:JSON.stringify(body)});setActionMessage("Request received. Refresh Activity to confirm actual outcome.");refresh(); }
    catch(e) {setActionMessage(e instanceof Error ? e.message : "Outcome uncertain; do not repeat before reviewing Activity.");}
    finally {setPendingAction("");}
  };
  return <ReviewedBatchProvider key={reload+":"+role+":"+warehouseScope} role={role} accountIds={eligibleAccounts.map(a=>a.id)}><div className={"app-shell "+(theme==="dark"?"theme-dark":"theme-light")}>
    {sidebar && <button className="mobile-backdrop" aria-label={tr("Close navigation")} onClick={()=>setSidebar(false)}/>}
    <aside className={"sidebar "+(sidebar?"sidebar-open":"")}>
      <button className="brand" onClick={()=>go("overview")} aria-label={tr("Daedalus overview")}><Image className="sidebar-wordmark" src="/brand/daedalus-horizontal-dark.svg" alt="Daedalus" width={1700} height={520} priority /><small>{tr("CONTROL CENTER")}</small></button>
      <div className="workspace-label">{tr("WORKSPACE")}</div>
      <nav aria-label={tr("Main navigation")} className="navigation">{NAV.map(({id,title,icon:Icon})=><button key={id} className={"nav-item "+(page===id?"nav-active":"")} onClick={()=>go(id)} aria-current={page===id?"page":undefined}><Icon size={18} strokeWidth={1.8}/><span>{tr(title)}</span>{page===id&&<span className="nav-current" />}</button>)}</nav>
      <div className="sidebar-spacer"/>
      <div className="sidebar-card"><div className="sidebar-card-top"><span className="live-mini"/><span>{tr("CONTROLLER STATUS")}</span></div><strong>{health?tr("Connected"):tr("Not observed")}</strong><span className="sidebar-hint">{health ? tr(readable(String(health.mode??"Mode unknown"))) : tr("Check backend connectivity")}</span></div>
      <div className="sidebar-profile"><div className="avatar">{email.charAt(0).toUpperCase()}</div><span className="profile-text"><strong>{email}</strong><small>{tr(readable(role))}</small></span></div>
    </aside>
    <div className="main-panel">
      <header className="topbar">
        <button className="icon-button mobile-menu" aria-label={tr("Open navigation")} onClick={()=>setSidebar(true)}><Menu size={21}/></button>
        <div className="breadcrumb"><span>{tr("Workspace")}</span><ChevronRight size={15}/><strong>{tr(pageInfo.title)}</strong></div>
        <div className="topbar-spacer"/>
        <AccountScopeSelector accounts={accounts} ids={scopeIds} names={warehouseNames} scope={scope} onChange={changeScope} loading={busy||!!loadError}/>
        <LanguageSelector compact />
        <div className="search-box"><Search size={17}/><input ref={searchRef} aria-label={tr("Search navigation")} placeholder={tr("Search pages…")} value={search} onChange={e=>setSearch(e.target.value)}/><kbd>⌘ K</kbd>{search&&<div className="search-results">{NAV.filter(n=>tr(n.title).toLowerCase().includes(search.toLowerCase())).map(n=><button key={n.id} onClick={()=>go(n.id)}>{tr(n.title)}<ArrowRight size={15}/></button>)}</div>}</div>
        <button className="icon-button" aria-label={tr("Switch appearance")} title={tr("Toggle dark mode")} onClick={()=>setTheme(t=>t==="light"?"dark":"light")}>{theme==="light"?<Moon size={19}/>:<Sun size={19}/>}</button>
        <button className="icon-button" title={tr("Refresh data")} aria-label={tr("Refresh all observed data")} onClick={refresh}><RefreshCw size={18}/></button>
        <div className="topbar-avatar" aria-label={email}>{email.charAt(0).toUpperCase()}</div>
      </header>
      <main className="main-content">
        <div className="heading-row"><div><div className="heading-kicker">DAEDALUS / {tr(pageInfo.title).toUpperCase()}</div><h1>{tr(pageInfo.title)}</h1><p className="page-subtitle">{tr(pageInfo.subtitle)}</p></div><div className="page-actions">{page==="warehouses"&&<button className="primary-button" onClick={()=>window.print()} disabled={!displayedRows.length}><Printer size={16}/> {tr("Print combined report")}</button>}{page!=="settings"&&<button className="secondary-button" onClick={refresh}><RefreshCw size={15}/> {tr("Refresh")}</button>}</div></div>
        {loadError&&<div role="alert" className="alert-banner"><CircleAlert size={19}/><div><strong>{tr("Controller connection unavailable")}</strong><span>{tr(loadError)}. {tr("Observed values are not treated as zero.")}</span></div></div>}

        {page==="overview"&&<div className="content-stack">
          <div className="hero-banner"><div className="hero-copy"><div className="hero-eyebrow"><span className="hero-eyebrow-icon">✦</span> {tr("YOUR OPERATIONS, AT A GLANCE")}</div><h2>{tr("Your operations at a glance.")}</h2><p>{tr("Observe your worlds, understand what is running, and take deliberate action from one calm workspace.")}</p><button className="hero-button" onClick={()=>go("warehouses")}>{tr("Explore warehouses")} <ArrowRight size={17}/></button></div><div className="hero-art" aria-hidden="true"><div className="hero-ring ring1"/><div className="hero-ring ring2"/><div className="hero-ring ring3"/><div className="hero-inner" /></div></div>
          <div className="metric-grid">
            <section className="metric-card"><div className="metric-top"><span>{tr("Configured accounts")}</span><UsersRound size={19}/></div><strong>{busy?"—":format(workingAccounts.length)}</strong><small>{tr("Across configured worlds")}</small></section>
            <section className="metric-card"><div className="metric-top"><span>{tr("Authenticated sessions")}</span><CheckCircle2 size={19}/></div><strong>{busy?"—":format(countConnected)}</strong><small>{workingAccounts.length? tr("{count} of {total} accounts", {count: countConnected, total: workingAccounts.length}):tr("No account data yet")}</small></section>
            <section className="metric-card"><div className="metric-top"><span>{tr("Task controller")}</span><Workflow size={19}/></div><strong className="metric-text">{health?.mode==="task_control_opt_in"?tr("Enabled"):health?tr("Read-only"):tr("Unknown")}</strong><small>{tr("Execution is verified per account")}</small></section>
            <section className="metric-card"><div className="metric-top"><span>{tr("Controller")}</span><Activity size={19}/></div><strong className="metric-text">{health?tr("Online"):tr("Not observed")}</strong><small>{health? "Version "+String(health.version??tr("unknown")):tr("Refresh to check reachability")}</small></section>
          </div>
          <div className="two-column"><section className="panel"><div className="panel-heading"><div><h3>{tr("Account readiness")}</h3><p>{tr("Session status reported by the authoritative controller")}</p></div><button className="text-button" onClick={()=>go("accounts")}>{tr("View all")} <ArrowRight size={14}/></button></div>{workingAccounts.length?<div className="simple-list">{workingAccounts.slice(0,6).map(a=><div className="list-row" key={a.id}><div className="row-avatar">{name(a).charAt(0).toUpperCase()}</div><div className="list-main"><strong>{name(a)}</strong><span>{tr(accountWorld(a))} · {a.player||tr("Player not named")}</span></div><Status ok={sessionIndicator(a, freshnessOpts)} label={tr(readable(sessionDisplay(a, freshnessOpts)))}/></div>)}</div>:<Empty title={tr("Accounts unavailable")} description={tr("Connect the backend to display actual configured accounts.")} icon={UsersRound}/>}</section>
            <section className="panel"><div className="panel-heading"><div><h3>{tr("Quick access")}</h3><p>{tr("Jump into your everyday operations")}</p></div></div><div className="quick-actions">{([{id:"warehouses",label:tr("Combined warehouses"),desc:tr("See unsecured stock across accounts"),icon:Warehouse},{id:"automations",label:tr("Configure automations"),desc:tr("Review prerequisites before action"),icon:Workflow},{id:"activity",label:tr("Monitor activity"),desc:tr("Inspect tasks and uncertain results"),icon:Activity}] as const).map(a=><button onClick={()=>go(a.id)} className="quick-action" key={a.id}><span><a.icon size={20}/></span><div><strong>{tr(a.label)}</strong><small>{tr(a.desc)}</small></div><ChevronRight size={16}/></button>)}</div></section></div>
        </div>}
        {page==="accounts"&&<div className="content-stack"><section className="panel">
          <div className="panel-heading"><div><h3>{tr("Managed accounts")} <span className="muted-count">{managedAccounts.length}</span></h3><p>{tr("Identities, worlds and authenticated game sessions")}</p></div><button className="secondary-button" onClick={()=>setManageAll(v=>!v)}>{manageAll?tr("Use working scope"):tr("Manage all accounts")}</button><div className="mini-search"><Search size={16}/><input aria-label={tr("Filter accounts")} placeholder={tr("Find an account…")} value={accountQuery} onChange={e=>setAccountQuery(e.target.value)}/></div></div>
          {filteredAccounts.length?<div className="table-scroll"><table><thead><tr><th>{tr("Account")}</th><th>{tr("World")}</th><th>{tr("Player")}</th><th>{tr("Game session")}</th><th>{tr("Status")}</th></tr></thead><tbody>{filteredAccounts.map(a=><tr key={a.id}><td><div className="table-account"><div className="row-avatar">{name(a).charAt(0).toUpperCase()}</div><span><strong>{name(a)}</strong><small>{a.id}</small></span></div></td><td><div className="world-cell">🌐 {tr(accountWorld(a))}</div></td><td>{a.player||"—"}</td><td><Status ok={sessionIndicator(a, freshnessOpts)} label={tr(readable(sessionDisplay(a, freshnessOpts)))}/><LifecycleDetails account={a} receivedAge={receivedAge}/></td><td><Status ok={a.enabled!==false} label={a.enabled===false?tr("Disabled"):tr("Configured")}/></td></tr>)}</tbody></table></div>:<Empty title={accounts.length?tr("No matching accounts"):tr("No accounts observed")} description={tr("Your controller owns account configuration. The browser does not create game logins.")} icon={UsersRound}/>}
          <div className="panel-footer"><LockKeyhole size={16}/><span>{tr("Gameforge authentication, Selenium and CAPTCHA recovery stay exclusively in the Daedalus macOS app. No passwords are accepted here.")}</span></div>
        </section><RecoveryPanel key={String(manageAll)+":"+JSON.stringify(managedAccounts.map(a=>[a.id,a.enabled]))} accounts={managedAccounts} role={role}/></div>}
        {page==="warehouses"&&<div className="content-stack">
          <div className="report-toolbar"><div><strong>{tr("Warehouse dashboard")}</strong><span>{reportLoading?tr("Fetching selected accounts…"):tr("{cities} city snapshots · {accounts} accounts reported", {cities: rows.length, accounts: Object.keys(warehouseMap).length})}{errorCount>0&&" · "+errorCount+" "+tr("unavailable")}</span></div><div className="report-tools"><label className="check-label"><input type="checkbox" checked={onlyLarge} onChange={e=>setOnlyLarge(e.target.checked)}/> {tr("≥ 220K unsecured")}</label><div className="export-menu"><Download size={16}/><select aria-label={tr("Export report")} disabled={reportLoading} defaultValue="" onChange={e=>{if(e.target.value)exportRows(e.target.value as "csv"|"json"|"txt");e.target.value="";}}><option value="" disabled>{tr("Export report")}</option><option value="csv">CSV</option><option value="json">JSON</option><option value="txt">TXT</option></select></div></div></div>
          {Object.keys(warehouseErrors).length>0&&<div role="alert" className="notice"><CircleAlert size={18}/><span>{tr("Some accounts could not be retrieved:")} {Object.keys(warehouseErrors).map(id=>warehouseAccount(id).name).join(", ")}. {tr("Totals may be incomplete.")}</span></div>}
          <div className="warehouse-filters"><label className="field"><span>{tr("Search warehouses")}</span><input value={warehouseQuery} onChange={e=>setWarehouseQuery(e.target.value)} placeholder={tr("City, island or account")}/></label><label className="field"><span>{tr("Island")}</span><select aria-label={tr("Island")} value={islandFilter} onChange={e=>setIslandFilter(e.target.value)}><option value="all">{tr("All islands")}</option>{islands.map(island=><option value={island} key={island}>{island||tr("Island unknown")}</option>)}</select></label><label className="field"><span>{tr("Resource")}</span><select aria-label={tr("Resource")} value={resourceFilter} onChange={e=>{const value=e.target.value as WarehouseResource|"all";setResourceFilter(value);if(value!=="all")setWarehouseSorting([{id:value,desc:true}]);}}><option value="all">{tr("All resources")}</option>{RESOURCES.map(k=><option key={k} value={k}>{tr(readable(k))}</option>)}</select></label><label className="field"><span>{tr("Minimum unsecured stock")}</span><input aria-label={tr("Minimum unsecured stock")} type="number" min={0} step={1000} disabled={resourceFilter==="all"} value={minimumResource} onChange={e=>setMinimumResource(Math.max(0,Number(e.target.value)||0))}/></label><button className="secondary-button" onClick={()=>{setWarehouseQuery("");setIslandFilter("all");setResourceFilter("all");setMinimumResource(0);setOnlyLarge(false);setWarehouseSorting([{id:"island",desc:false},{id:"city",desc:false}]);}}>{tr("Reset filters")}</button></div>
          <div className="resource-grid">{RESOURCES.map(k=><div className="resource-card" key={k}><span className={"resource-gem resource-"+k}><ResourceIcon resource={k}/></span><div><span>{tr(readable(k))} · {tr("unsecured")}</span><strong>{filteredRows.length?format(resourceTotals[k].value):"—"}</strong><small>{resourceTotals[k].complete?tr("Observed total"):tr("Partial / unknown")}</small></div></div>)}</div>
          <section className="panel print-panel"><div className="panel-heading"><div><h3>{tr("City inventory")} <span className="muted-count">{displayedRows.length}</span></h3><p>{tr("Sortable city inventory · filtered totals")}</p></div><span className="table-info">{reportLoading?tr("Loading…"):warehouseUpdated?tr("Cache checked at {time}",{time:formatDate(new Date(warehouseUpdated).toISOString(),locale)}):tr("No current snapshot")}</span></div>
          {displayedRows.length?<div className="table-scroll"><table className="warehouse-data-table"><thead>{warehouseTable.getHeaderGroups().map(group=><tr key={group.id}>{group.headers.map(header=><th key={header.id} className={(header.column.columnDef.meta as {numeric?:boolean}|undefined)?.numeric?"numeric":""} aria-sort={header.column.getIsSorted()==="asc"?"ascending":header.column.getIsSorted()==="desc"?"descending":"none"}><button className="warehouse-sort" onClick={header.column.getToggleSortingHandler()}>{flexRender(header.column.columnDef.header,header.getContext())}<span aria-hidden="true">{header.column.getIsSorted()==="asc"?"↑":header.column.getIsSorted()==="desc"?"↓":"↕"}</span></button></th>)}</tr>)}</thead><tbody>{warehouseTable.getRowModel().rows.map(row=><tr key={row.id}>{row.getVisibleCells().map(cell=><td key={cell.id} className={(cell.column.columnDef.meta as {numeric?:boolean}|undefined)?.numeric?"numeric tabular":""}>{flexRender(cell.column.columnDef.cell,cell.getContext())}</td>)}</tr>)}</tbody></table></div>:<Empty title={reportLoading?tr("Retrieving warehouses…"):tr("No warehouse snapshots")} description={rows.length?tr("No observed cities satisfy the current filter. Unknown values are not treated as zero."):tr("Use a connected IkaBot session to fetch real warehouses. Unavailable accounts remain explicit.")} icon={Warehouse}/>}</section>
        </div>}
        {page==="production"&&!busy&&<ProductionPanel key={reload+":"+warehouseScope+":"+JSON.stringify(productionAccounts.map(a=>[a.id,a.enabled]))} accounts={productionAccounts} role={role} configureWorkers={task=>{setChosenTask(task);setAutomationGroup("All");setAutomationQuery("");go("automations");}}/>}
        {page==="automations"&&<div className="content-stack">
          <div className="notice"><ShieldCheck size={18}/><span>{tr("Automation uses the existing game engine. Inspect authoritative city data and preflight before preparing a change. No task starts without a separate reviewed, account-specific confirmation.")}</span></div>
          <ReviewedBatchPanel/><div className="automation-layout"><section className="panel action-catalog"><div className="panel-heading"><div><h3>{tr("Operation library")}</h3><p>{tr("Search and select a workflow")}</p></div></div><label className="field"><span>{tr("Search operations")}</span><input value={automationQuery} onChange={e=>setAutomationQuery(e.target.value)} /></label><div className="category-tabs"><button className={automationGroup==="All"?"active":""} onClick={()=>setAutomationGroup("All")}>{tr("All")}</button>{operationGroups.map(g=><button className={automationGroup===g.name?"active":""} onClick={()=>setAutomationGroup(g.name)} key={g.name}>{tr(g.name)}</button>)}</div><div className="action-list">{operationGroups.filter(g=>automationGroup==="All"||g.name===automationGroup).map(g=><div key={g.name}><div className="action-group-title"><g.icon size={15}/>{tr(g.name)}</div>{g.tasks.filter(t=>(t+" "+tr(readable(t))).toLowerCase().includes(automationQuery.trim().toLowerCase())).map(t=><button className={"action-card "+(chosenTask===t?"action-card-selected":"")} onClick={()=>setChosenTask(t)} key={t}><span><strong>{tr(readable(t))}</strong><small>{operationWorkflows[t]?.web==="existing_view"?tr("Existing view"):operationWorkflows[t]?.web==="protected_local"?tr("Protected local workflow"):operationWorkflows[t]?.web==="pending"?tr("Adapter not available"):t==="constructionList"?tr("Construction queue"):t==="donate"||t==="reorganizeCityBuildings"||t==="constructBuilding"||t==="stationArmy"||t==="autoBarbarians"||t==="attackBarbarians"||t==="vacationMode"||isWorkerTask(t)||isNativeTask(t)?tr("Native settings"):tr("Preflight / adapter status")}</small></span><ChevronRight size={16}/></button>)}</div>)}</div></section>
            <section className="panel automation-detail"><div className="panel-heading"><div><div className="section-kicker">{tr("WORKFLOW INSPECTOR")}</div><h3>{tr(readable(chosenTask))}</h3><p>{tr("Live account-bound data and availability")}</p></div><Status ok={allSelected?null:preflight?.ready===true} label={allSelected?tr("Selected account scope"):preflight?.ready===true?tr("Ready to review"):tr("Not approved")}/></div>
              <div className="editor-body">{isAlert&&!allSelected&&<label className="field"><span>{tr("Launch scope")}</span><select aria-label={tr("Launch scope")} value={alertScope} onChange={e=>{setAutomationAccount("");setAlertScope(e.target.value as "one"|"selected"|"all");}}><option value="one">{tr("One account")}</option><option value="selected">{tr("Selected accounts")}</option><option value="all">{tr("All accounts in scope")}</option></select></label>}{isAlert&&!allSelected&&alertScope==="selected"&&<fieldset><legend>{tr("Selected accounts")}</legend>{eligibleAccounts.map(a=><label key={a.id}><input type="checkbox" checked={alertSelected.includes(a.id)} onChange={e=>setAlertSelected(prev=>e.target.checked?[...prev,a.id]:prev.filter(id=>id!==a.id))}/>{automationNames[a.id]}</label>)}</fieldset>}{(!batchAccounts||allSelected)&&eligibleAccounts.length>1?<label className="field"><span>{tr("Account")}</span><select aria-label={tr("Account")} value={allSelected?ALL_SELECTED_ACCOUNTS:automationAccount} onChange={e=>{setAlertScope("one");setAutomationAccount(e.target.value);setCities([]);setSelectedCity("");setPreflight(null);setInventory(null);}}><option value="">{tr("Choose an account")}</option>{supportsAllSelected(chosenTask)&&<option value={ALL_SELECTED_ACCOUNTS}>{tr("All selected accounts")}</option>}{eligibleAccounts.map(a=><option key={a.id} value={a.id}>{automationNames[a.id]}{automationNames[a.id]?.includes(" · ")?"":" · "+tr(accountWorld(a))}</option>)}</select></label>:!batchAccounts&&eligibleAccounts.length===1?<p>{automationNames[automationAccount]}</p>:null}
                {!allSelected&&automationAccount&&preflight?.account_id===automationAccount&&preflight.task===chosenTask&&<div className="preflight-card"><div className="preflight-top"><span><ShieldCheck size={18}/> {tr("Authoritative preflight")}</span><Status ok={preflight.ready===true} label={preflight.ready===true?tr("Ready"):tr("Unavailable")}/></div><p>{typeof preflight.reason==="string"?tr(preflight.reason):tr("The controller has checked prerequisites for this account and operation.")}</p>{preflight.unresolved_request===true&&<p className="warning-text">{tr("An earlier request is unresolved. Review Activity before any new operation.")}</p>}</div>}
                {existingPage?<div className="empty-adapter"><Landmark size={24}/><strong>{tr("Existing view")}</strong><p>{tr("Open the existing controller view for this operation. Full upstream parity is not yet verified.")}</p><button className="secondary-button" onClick={()=>{if(existingPage==="military")setMilitaryTab(chosenTask==="shipMovements"?"movements":"troops");go(existingPage);}}>{tr("Open view")}</button></div>:!nativeAllowed?<div className="empty-adapter"><LockKeyhole size={24}/><strong>{selectedWorkflow?.web==="protected_local"?tr("Protected local workflow"):tr("Adapter not available")}</strong><p>{tr("This operation does not have an approved browser execution adapter.")}</p></div>:!automationAccount?<p className="subtle-message">{tr("Choose an eligible account in scope")}</p>:allSelected&&isAccountWideReviewTask(chosenTask)?<AccountWideEditor key={chosenTask+":"+reload+":"+role+":"+JSON.stringify(eligibleAccounts.map(a=>a.id))} task={chosenTask} role={role} targets={eligibleAccounts.map(a=>({id:a.id,name:(automationNames[a.id]??a.id)+(automationNames[a.id]?.includes(" · ")?"":" · "+accountWorld(a)),enabled:a.enabled===true}))}/>:chosenTask==="vacationMode"?<VacationEditor key={automationAccount+":"+reload+":"+role+":"+String(accountById[automationAccount]?.enabled)} account={automationAccount} accountName={automationNames[automationAccount]??automationAccount} enabled={accountById[automationAccount]?.enabled===true} role={role}/>:chosenTask==="attackBarbarians"?<AttackEditor key={automationAccount+":"+reload+":"+role+":"+String(accountById[automationAccount]?.enabled)} account={automationAccount} accountName={automationNames[automationAccount]??automationAccount} enabled={accountById[automationAccount]?.enabled===true} role={role}/>:chosenTask==="autoBarbarians"?<GrindEditor key={automationAccount+":"+reload+":"+role+":"+String(accountById[automationAccount]?.enabled)} account={automationAccount} accountName={automationNames[automationAccount]??automationAccount} enabled={accountById[automationAccount]?.enabled===true} role={role}/>:chosenTask==="trainArmy"?<TrainingEditor key={automationAccount+":"+reload+":"+role+":"+String(accountById[automationAccount]?.enabled)} account={automationAccount} accountName={automationNames[automationAccount]??automationAccount} enabled={accountById[automationAccount]?.enabled===true} role={role}/>:chosenTask==="stationArmy"?<StationEditor key={automationAccount+":"+reload+":"+role+":"+String(accountById[automationAccount]?.enabled)} account={automationAccount} accountName={automationNames[automationAccount]??automationAccount} enabled={accountById[automationAccount]?.enabled===true} role={role}/>:chosenTask==="constructBuilding"?<NewBuildingEditor key={automationAccount+":"+reload+":"+role+":"+String(accountById[automationAccount]?.enabled)} account={automationAccount} accountName={automationNames[automationAccount]??automationAccount} enabled={accountById[automationAccount]?.enabled===true} role={role}/>:chosenTask==="reorganizeCityBuildings"?<LayoutEditor key={automationAccount+":"+reload+":"+role+":"+String(accountById[automationAccount]?.enabled)} account={automationAccount} accountName={automationNames[automationAccount]??automationAccount} enabled={accountById[automationAccount]?.enabled===true} role={role}/>:isWorkerTask(chosenTask)?<WorkerEditor key={automationAccount+":"+chosenTask+":"+reload+":"+role+":"+String(accountById[automationAccount]?.enabled)} account={automationAccount} accountName={automationNames[automationAccount]??automationAccount} task={chosenTask} enabled={accountById[automationAccount]?.enabled===true} role={role}/>:chosenTask==="donate"?<DonationEditor key={automationAccount+":"+reload+":"+role+":"+String(accountById[automationAccount]?.enabled)} account={automationAccount} accountName={automationNames[automationAccount]??automationAccount} enabled={accountById[automationAccount]?.enabled===true} role={role}/>:isCityTask(chosenTask)?<NativeCityEditor key={automationAccount+":"+chosenTask+":"+reload+":"+String(accountById[automationAccount]?.enabled)+":"+role} account={automationAccount} accountName={automationNames[automationAccount]??automationAccount} task={chosenTask} enabled={accountById[automationAccount]?.enabled===true} role={role}/>:isDomainTask(chosenTask)?<NativeDomainEditor key={automationAccount+":"+chosenTask+":"+reload+":"+String(accountById[automationAccount]?.enabled)+":"+role} account={automationAccount} accountName={automationNames[automationAccount]??automationAccount} task={chosenTask} enabled={accountById[automationAccount]?.enabled===true} role={role}/>:isNativeTask(chosenTask)?<NativeAutomationEditor key={automationAccount+":"+chosenTask+":"+reload+":"+String(accountById[automationAccount]?.enabled)+":"+role+":"+alertScope+":"+JSON.stringify(batchAccounts?.map(a=>[a.id,a.enabled])??[])} account={automationAccount} accountName={automationNames[automationAccount]??automationAccount} task={chosenTask} enabled={accountById[automationAccount]?.enabled===true} role={role} batchTargets={batchAccounts?.map(a=>({id:a.id,name:automationNames[a.id]+(automationNames[a.id]?.includes(" · ")?"":" · "+accountWorld(a)),enabled:a.enabled===true}))}/>:chosenTask==="constructionList"?<ConstructionEditor key={automationAccount+":"+reload+":"+role+":"+String(accountById[automationAccount]?.enabled)} account={automationAccount} accountName={automationNames[automationAccount]??automationAccount} enabled={accountById[automationAccount]?.enabled===true} role={role}/> :INVENTORIES[chosenTask]?<div className="inventory-editor">
                  {INVENTORIES[chosenTask].scope === "city" && <label className="field"><span>{tr("Choose your city")}</span><select value={citiesStamp===cityContext?selectedCity:""} onChange={e=>setSelectedCity(e.target.value)}><option value="">{tr("Select an authenticated city")}</option>{(citiesStamp===cityContext?cities:[]).map((c,i)=><option key={i} value={String(c.city_id??c.id??"")}>{String(c.name??c.city_name??c.id??tr("City"))}</option>)}</select></label>}
                  {INVENTORIES[chosenTask].resource === "market-quotes" && <div className="market-fields"><label className="field"><span>{tr("Resource")}</span><select value={marketResource} onChange={e=>setMarketResource(Number(e.target.value))}>{RESOURCES.map((resource,index)=><option key={resource} value={index}>{tr(readable(resource))}</option>)}</select></label><label className="field"><span>{tr("Market action")}</span><select value={marketSide} onChange={e=>setMarketSide(e.target.value)}><option value="buy">{tr("Buy available offers")}</option><option value="sell_to_offers">{tr("Sell to available offers")}</option><option value="create_offer">{tr("Create offer (preview)")}</option></select></label></div>}
                  <div className="form-section-title">{tr(INVENTORIES[chosenTask].title)}</div>
                  {inventoryBusy ? <p className="soft-loading">{tr("Retrieving authenticated controller data…")}</p> : inventoryError ? <div role="alert" className="inline-error">{tr(inventoryError)}</div> : inventory && inventoryStamp===inventoryContext ? (chosenTask==="viewArmy"?<MilitaryInventoryDetails data={inventory} accountId={automationAccount}/>:<InventoryDetails data={inventory}/>) : <p className="subtle-message">{tr("Select an authenticated city to inspect the available data.")}</p>}
                  <div className="read-only-foot"><LockKeyhole size={16}/><span>{tr("Inventory is read-only. Starting this task requires a separately audited, account-scoped configuration and confirmation flow.")}</span></div>
                </div> :<div className="empty-adapter"><Landmark size={24}/><strong>{tr("Domain editor pending audit")}</strong><p>{tr("This upstream operation is catalogued, but a web-safe, independently reviewed adapter is required before this browser can execute it. The preflight shown above is informational.")}</p></div>}
                {automationError&&<p role="alert" className="form-error">{tr(automationError)}</p>}
                {!isNativeTask(chosenTask)&&chosenTask!=="constructionList"&&chosenTask!=="donate"&&chosenTask!=="reorganizeCityBuildings"&&chosenTask!=="constructBuilding"&&chosenTask!=="stationArmy"&&chosenTask!=="trainArmy"&&chosenTask!=="autoBarbarians"&&chosenTask!=="attackBarbarians"&&chosenTask!=="vacationMode"&&!isWorkerTask(chosenTask)&&<div className="read-only-foot"><LockKeyhole size={16}/><span>{tr("Dispatch unavailable from this panel until configuration parity and per-account approval are verified. No JSON executor is exposed.")}</span></div>}
              </div></section></div>
        </div>}
        {page==="military"&&<div className="content-stack"><div className="under-tabs"><button className={militaryTab==="troops"?"tab-selected":""} onClick={()=>setMilitaryTab("troops")}>{tr("Troops & fleet")}</button><button className={militaryTab==="movements"?"tab-selected":""} onClick={()=>setMilitaryTab("movements")}>{tr("Movements")}</button></div><section className="panel"><div className="panel-heading"><div><h3>{militaryTab==="troops"?tr("Military strength"):tr("Ship movements")}</h3><p>{tr("Read-only observations for the selected accounts")}</p></div><Status ok={Object.keys(militaryErrors).length===0&&Object.keys(militaryData).length>0} label={tr("Controller data")}/></div>{scopeIds.map(id=><div className="account-data-block" key={id}><div className="account-data-title"><div className="row-avatar">{name(accountById[id]||{id}).charAt(0).toUpperCase()}</div><strong>{name(accountById[id]||{id})}</strong><span>{tr(accountWorld(accountById[id]||{id}))}</span></div>{militaryErrors[id]?<div className="inline-error">{tr(militaryErrors[id])}</div>:militaryData[id]?(militaryTab==="troops"?<MilitaryInventoryDetails data={militaryData[id]} accountId={id}/>:<div>{Object.entries(militaryData[id]).filter(([k])=>!["account_id","synthetic_demo"].includes(k)).map(([key,value])=><div key={key} className="military-group"><strong className="table-label">{tr(readable(key))}</strong>{Array.isArray(value)?<DataTable rows={value.filter(x=>x && typeof x==="object") as Record<string,unknown>[]} />:typeof value==="object"&&value!==null?<DataTable rows={Object.entries(value).map(([key,v])=>({type:key,value:typeof v==="object"?tr("See controller details"):v}))}/>:<div className="key-value"><span>{tr(readable(key))}</span><strong>{String(value??tr("Unknown"))}</strong></div>}</div>)}</div>):<div className="soft-loading">{tr("Retrieving current observations…")}</div>}</div>)}</section></div>}
        {page==="activity"&&<div className="content-stack"><LogicalTaskMonitor key={warehouseScope} accounts={scopeIds.map(id=>({id,name:automationNames[id]??id,world:accountWorld(accountById[id]||{id})}))} enabled={capabilities?.task_telemetry_version===2} revision={reload}/><details className="panel" open={capabilities?.task_telemetry_version!==2?true:undefined}><summary>{tr("Technical receipts and queue controls")}</summary><ActivityHistory key={warehouseScope} accounts={scopeIds.map(id=>({id,name:automationNames[id]??id}))} revision={reload} role={role}/></details>
          {actionMessage&&<div role="status" className="notice"><CircleAlert size={18}/>{tr(actionMessage)}</div>}
          <section className="panel"><div className="panel-heading"><div><h3>{tr("Managed task activity")}</h3><p>{tr("Observed engine tasks and durable controller request receipts")}</p></div><span className="table-info">{tr("No automatic replay on uncertain outcomes")}</span></div>{scopeIds.map(id=><div className="account-data-block" key={id}><div className="account-data-title"><div className="row-avatar">{name(accountById[id]||{id}).charAt(0).toUpperCase()}</div><strong>{name(accountById[id]||{id})}</strong><span>{tr(accountWorld(accountById[id]||{id}))}</span></div>{taskErrors[id]?<div className="inline-error">{tr(taskErrors[id])}</div>:taskData[id]?<>
            <div className="form-section-title">{tr("Engine tasks")}</div>{(Array.isArray(taskData[id].engine_tasks)?taskData[id].engine_tasks as Result[]:[]).length?
            <div className="activity-items">{(taskData[id].engine_tasks as Result[]).map((t,i)=><div className="activity-item" key={i}><div><strong>{tr(readable(String(t.task??t.name??tr("Managed task"))))}</strong><small>{String(t.status??tr("Status unknown"))}{t.outcome?" · "+tr(readable(String(t.outcome))):""} · {String(t.task_id??t.id??"")}</small>{t.progress!==null&&typeof t.progress==="object"&&<small>{tr("Execution stage")}: {tr(readable(String((t.progress as Result).stage)))} · {tr("Submitted cargo")}: {format(Number((t.progress as Result).submitted))} · {tr("Verified incoming cargo")}: {format(Number((t.progress as Result).verified))}</small>}</div>{role!=="viewer"&&<button className="danger-outline" disabled={pendingAction===id+":"+String(t.task_id??t.id)} onClick={()=>{if(window.confirm(tr("Stop this managed task? The action may interrupt its running operation.")))safeAction("accounts/"+encodeURIComponent(id)+"/tasks/"+encodeURIComponent(String(t.task_id??t.id))+"/stop",{},id+":"+String(t.task_id??t.id));}}>{tr("Stop")}</button>}</div>)}</div>:<p className="subtle-message">{tr("No currently reported managed tasks.")}</p>}
            <div className="form-section-title">{tr("Request receipts")}</div>{(Array.isArray(taskData[id].requests)?taskData[id].requests as Result[]:[]).length?<div className="activity-items">{(taskData[id].requests as Result[]).map((r,i)=><div className="activity-item" key={i}><div><strong>{String(r.task??tr("Request"))} <span className="status-neutral-label">{String(r.status??tr("unknown"))}</span></strong><small>{String(r.request_id??tr("ID unavailable"))}</small></div>{role!=="viewer"&&r.status==="unconfirmed"&&<button className="danger-outline" onClick={()=>{if(window.confirm(tr("Only acknowledge after independently checking that this request will not execute again. Have you inspected its actual state?")))safeAction("accounts/"+encodeURIComponent(id)+"/tasks/requests/"+encodeURIComponent(String(r.request_id))+"/acknowledge",{confirmed:true},"ack:"+i);}}>{tr("Reconcile")}</button>}</div>)}</div>:<p className="subtle-message">{tr("No durable request receipts returned.")}</p>}</>:<p className="soft-loading">{tr("Checking controller activity…")}</p>}</div>)}</section>
          <details className="panel" open={capabilities?.task_telemetry_version!==2?true:undefined}><summary>{tr("World reports")}</summary><WorldReportsPanel key={"world-reports:"+reload+":"+warehouseScope} accounts={scopeIds.map(id=>({id,name:automationNames[id]??id}))}/></details>
        </div>}
        {page==="settings"&&<div className="settings-grid"><ReleasePanel key={reload+":"+role} webVersion={webVersion} webRevision={webRevision}/><AdminStatusPanel key={reload+":"+role+":"+warehouseScope} role={role} accounts={workingAccounts.filter(a=>a.enabled===true).map(a=>({id:a.id,name:automationNames[a.id]??a.id}))}/><section className="panel settings-panel"><div className="panel-heading"><div><h3>{tr("Appearance")}</h3><p>{tr("Choose a comfortable workspace")}</p></div><Sun size={19}/></div><div className="settings-row"><div><strong>{tr("Color theme")}</strong><small>{tr("System typography, refined for clarity")}</small></div><div className="segmented"><button className={theme==="light"?"segment-on":""} onClick={()=>setTheme("light")}><Sun size={15}/> {tr("Light")}</button><button className={theme==="dark"?"segment-on":""} onClick={()=>setTheme("dark")}><Moon size={15}/> {tr("Dark")}</button></div></div><div className="settings-row"><div><strong>{tr("Reduced motion")}</strong><small>{tr("Respects your device accessibility setting")}</small></div><span className="settings-value">{tr("Automatic")}</span></div><div className="settings-row"><div><strong>{tr("Language preference")}</strong><small>{tr("Choose the language used across Daedalus")}</small></div><LanguageSelector /></div></section>
          <section className="panel settings-panel"><div className="panel-heading"><div><h3>{tr("Authentication")}</h3><p>{tr("Your private administrator session")}</p></div><LockKeyhole size={19}/></div><div className="settings-row"><div><strong>{tr("Signed in as")}</strong><small>{email}</small></div><Status ok={true} label={tr(readable(role))}/></div><div className="settings-row"><div><strong>{tr("Web sessions")}</strong><small>{tr("Validated against Supabase on privileged requests")}</small></div><span className="settings-value">{tr("Secure cookies")}</span></div><button className="secondary-button" onClick={async()=>{setLogoutError(false);try{const response=await fetch("/api/logout",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});if(!response.ok)throw new Error();warehouseCache.current.clear();setWarehouseMap({});try{localStorage.removeItem(storageKey);}catch{}window.location.replace("/login");}catch{setLogoutError(true);}}}><LogOut size={15}/> {tr("Sign out")}</button>{logoutError&&<p role="alert">{tr("Sign out could not be verified. Try again.")}</p>}</section>
          <section className="panel settings-panel"><div className="panel-heading"><div><h3>{tr("Backend connection")}</h3><p>{tr("Safe operational status, no credentials disclosed")}</p></div><Activity size={19}/></div>{[[tr("Availability"),health?tr("Connected"):tr("Unavailable")],[tr("Mode"),health?.mode??tr("Unknown")],[tr("Version"),health?.version??tr("Unknown")],[tr("Synthetic data"),health?.synthetic_demo?tr("Yes"):tr("No or unknown")],[tr("Engine dispatch"),capabilities?.structured_engine_dispatch?tr("Available"):tr("Not reported")]].map(([k,v])=><div className="settings-row" key={String(k)}><strong>{String(k)}</strong><span className="settings-value">{String(v)}</span></div>)}<button className="secondary-button" onClick={refresh}><RefreshCw size={16}/> {tr("Recheck backend")}</button></section>
          <section className="panel settings-panel"><div className="panel-heading"><div><h3>{tr("Security boundaries")}</h3><p>{tr("Safer by design")}</p></div><ShieldCheck size={19}/></div><div className="security-list"><p><CheckCircle2 size={17}/> {tr("No backend bearer token or vault material in the browser")}</p><p><CheckCircle2 size={17}/> {tr("No browser-based Gameforge or Selenium login")}</p><p><CheckCircle2 size={17}/> {tr("Operations require authenticated controllers")}</p><p><CheckCircle2 size={17}/> {tr("Read-only previews before any proposed mutation")}</p><p><CheckCircle2 size={17}/> {tr("No private offline data cache")}</p></div></section>
        </div>}
        <footer className="content-footer"><div>{tr("Daedalus · Private operations workspace")}</div><span>Observed data only · {health?tr("Controller available"):tr("Controller not connected")}</span></footer>
      </main>
    </div>
  </div></ReviewedBatchProvider>;
}
