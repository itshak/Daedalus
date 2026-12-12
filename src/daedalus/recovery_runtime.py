"""Single-authority, opt-in host recovery and safe task reconciliation.

Live Gameforge operations are delegated exclusively to maintained IkaBot,
isolated in account-specific process groups and protected IPC endpoints. The
controller never reimplements game HTTP or shares credentials with a browser.
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from filelock import FileLock, Timeout

from daedalus.account_sessions import (
    AccountSessionCoordinator,
    SessionBusyError,
    SessionPhase,
)
from daedalus.accounts import Account
from daedalus.engine_ipc import ControlledIPCClient, EngineIPCUnavailable
from daedalus.lifecycle_observation import (
    Authentication,
    CredentialAvailability,
    Desired,
    Process,
    Reason,
)
from daedalus.local_process import LocalChild, LocalProcessError
from daedalus.recovery_credentials import (
    RecoveryCredentials,
    RecoveryCredentialsUnavailable,
)
from daedalus.recovery_reconcile import (
    construction_plan,
    convergent_transport_plan,
    fixed_transfer_plan,
    warehouse_fill_plan,
)
from daedalus.recovery_state import RecoveryConflict, RecoveryStore, identity
from daedalus.task_control import TRANSPORT_TASKS, TaskController, TaskUnavailable
from daedalus.verification_diagnostics import upstream_exit_reason

logger = logging.getLogger("daedalus.recovery_runtime")

_ACCOUNT_METHODS = frozenset({
    "has_account", "validate_account", "cities", "buildings",
    "construction_preview", "workshop_upgrades", "trainable_units",
    "vacation_preview", "attack_inventory", "attack_preview", "grind_preview",
    "station_preview", "build_options", "build_preview", "layout_preview",
    "worker_preview", "production_inventory", "donation_preview", "island_destinations", "shipment_preview", "native_reward_distribution_preview", "recurring_preview", "fill_preview",
    "market_quotes", "academies", "taverns", "miracles",
    "shrine_status", "pirate_fortresses", "military_overview", "administrative_status",
    "ship_movements", "warehouses", "preflight_task",
    "notification_settings_begin", "notification_settings_complete", "extension_settings", "challenge_policy", "world_reports", "proxy_profiles",
    "start_managed_task", "list_managed_tasks", "stop_managed_task", "task_telemetry",
})


class RoutedAccountIPC:
    """Route a validated account to its own worker IPC; preserve legacy IPC."""

    def __init__(self, fallback: ControlledIPCClient | None = None) -> None:
        self.fallback = fallback or ControlledIPCClient()
        self._active: dict[str, ControlledIPCClient] = {}
        self._mutex = threading.RLock()

    def use(self, account_id: str, descriptor: Path) -> None:
        with self._mutex:
            self._active[account_id] = ControlledIPCClient(descriptor)

    def drop(self, account_id: str) -> None:
        with self._mutex:
            self._active.pop(account_id, None)

    def _client(self, account: Account) -> ControlledIPCClient:
        with self._mutex:
            return self._active.get(account.id, self.fallback)

    def list_sessions(self):
        with self._mutex:
            clients = tuple(self._active.values())
        rows = []
        try:
            rows.extend(self.fallback.list_sessions())
        except (EngineIPCUnavailable, ValueError, OSError):
            pass
        for client in clients:
            try:
                rows.extend(client.list_sessions())
            except (EngineIPCUnavailable, ValueError, OSError):
                continue
        return rows

    def __getattr__(self, name: str):
        if name not in _ACCOUNT_METHODS:
            raise AttributeError(name)

        def invoke(account: Account, *args, **kwargs):
            return getattr(self._client(account), name)(account, *args, **kwargs)
        return invoke


class RecoveryWorkerError(RuntimeError):
    """A sanitized recovery failure; no secret material is exposed."""


class ManagedAccountWorker:
    """The daemon owns the lease, while IkaBot runs in a killable process group."""

    def __init__(self, account: Account, descriptor: Path, process: subprocess.Popen,
                 lease, router: RoutedAccountIPC):
        self.account = account
        self.descriptor = descriptor
        self.process = process
        self._child = LocalChild(process)
        self.lease = lease
        self.router = router
        self._stopped = False

    def alive(self) -> bool:
        return self._child.alive()

    def stop(self) -> None:
        if self._stopped:
            return
        self.router.drop(self.account.id)
        try:
            self._child.stop()
        except LocalProcessError as exc:
            raise RecoveryWorkerError("Recovery worker cleanup is uncertain") from exc
        self.descriptor.unlink(missing_ok=True)
        self._stopped = True


class RecoveryWorkers:
    def __init__(self, owner: AccountSessionCoordinator,
                 controller: TaskController, router: RoutedAccountIPC,
                 credentials: RecoveryCredentials, broker=None,
                 *, launch_timeout: float = 35.0) -> None:
        self.owner = owner
        self.controller = controller
        self.router = router
        self.credentials = credentials
        self.broker = broker
        self.launch_timeout = launch_timeout
        self._workers: dict[str, ManagedAccountWorker] = {}
        self._mutex = threading.RLock()

    def get(self, account: Account) -> ManagedAccountWorker | None:
        with self._mutex:
            return self._workers.get(account.id)

    def adopt_cookie_worker(self, worker: ManagedAccountWorker) -> None:
        """Transfer an independently verified native worker to the recovery owner."""
        account = worker.account
        with self._mutex:
            if (account.id in self._workers or worker.router is not self.router
                    or self.owner.active_lease(account.id) is not worker.lease
                    or worker.lease.phase is not SessionPhase.AUTHENTICATED
                    or not worker.alive()):
                raise RecoveryWorkerError("Cookie worker is not an eligible local owner")
            self.controller.adopt_verified_saved_worker(account.id, worker.lease)
            if self.broker is not None:
                self.broker.verified_auto_reconnect(worker.lease, confirmed=True)
            self._workers[account.id] = worker

    def quiesce_suspended(self, account: Account) -> bool:
        """Stop only our own managed process; retain its lease and receipts.

        No game request, new authentication or reconciliation is performed.
        A failed local cleanup never grants permission to replace the worker.
        """
        with self._mutex:
            if not self.owner.upstream.status(account.world)["suspended"]:
                return False
            worker = self._workers.get(account.id)
            if worker is None:
                return False
            if worker.lease.phase is SessionPhase.AUTHENTICATED:
                worker.lease.transition(SessionPhase.NEEDS_ASSISTANCE)
            worker.stop()
            return True

    def release_stopped_for_manual_login(self, account: Account) -> None:
        """Explicit native handoff may replace only a confirmed stopped owner."""
        with self._mutex:
            worker = self._workers.get(account.id)
            if (worker is None or worker.account != account or worker.alive()
                    or worker.lease.phase is SessionPhase.AUTHENTICATED):
                raise RecoveryWorkerError("No stopped recovery worker to release")
            worker.stop()
            worker.lease.close()
            del self._workers[account.id]

    @staticmethod
    def _descriptor(account: Account) -> Path:
        root = Path.home() / ".local" / "state" / "daedalus" / "account-ipc"
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if root.is_symlink():
            raise RecoveryWorkerError("Unsafe private IPC directory")
        if os.name == "posix":
            os.chmod(root, 0o700)
        return root / f"{identity(account)}.json"

    def _promote(self, account: Account, lease) -> None:
        """Promote ONLY after a current authenticated IPC/world/player probe."""
        if lease.phase != SessionPhase.AUTHENTICATED:
            if self.broker is not None:
                self.broker.verified_auto_reconnect(lease, confirmed=True)
            else:
                if lease.phase not in (SessionPhase.PAUSED, SessionPhase.FAILED):
                    lease.transition(SessionPhase.PAUSED)
                lease.transition(SessionPhase.VALIDATING_SESSION)
                lease.transition(SessionPhase.AUTHENTICATED)
        if account.id not in self.controller._owned:
            self.controller.adopt_verified_saved_worker(account.id, lease)

    def start(self, account: Account) -> ManagedAccountWorker:
        """Bounded, one-account trusted refresh; caller serializes login attempts."""
        with self._mutex:
            if self.owner.upstream.status(account.world)["suspended"]:
                raise RecoveryWorkerError("Upstream activity suspended")
            prior = self._workers.get(account.id)
            if prior is not None:
                prior.stop()
                # Remove old process entry BEFORE launching the replacement.
                # A failed new launch must not be mistaken for a live worker.
                del self._workers[account.id]
                # Keep the same account lease through replacement.
            if prior is not None:
                lease = prior.lease
            else:
                if self.owner.status(account.id) != "not_connected":
                    raise RecoveryWorkerError("Another session already owns this account")
                # Existing global IkaBot owner for this exact player must not
                # be silently overtaken by an account-scoped auto worker.
                try:
                    if self.router.fallback.has_account(account):
                        raise RecoveryWorkerError("A separate IkaBot owner is already running")
                except EngineIPCUnavailable:
                    pass
                lease = self.owner.acquire(account.id)

            child = None
            descriptor = self._descriptor(account)
            try:
                email, token = self.credentials.retrieve(account)
                if descriptor.exists():
                    # Never overwrite a still-live separate IPC owner.
                    stale = ControlledIPCClient(descriptor)
                    try:
                        if stale.has_account(account):
                            raise RecoveryWorkerError("Existing account IPC owner is still running")
                    except EngineIPCUnavailable:
                        pass
                    descriptor.unlink()
                if self.owner.upstream.status(account.world)["suspended"]:
                    raise RecoveryWorkerError("Upstream activity suspended")
                env = os.environ.copy()
                env["DAEDALUS_ACCOUNT_IPC_FILE"] = str(descriptor)
                child = subprocess.Popen(
                    [sys.executable, "-m", "daedalus.recovery_child"],
                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, env=env,
                    start_new_session=(os.name=="posix"),
                )
                assert child.stdin is not None
                request={"id":account.id,"world":account.world,"player":account.player,
                         "email":email,"lobby_token":token}
                child.stdin.write(json.dumps(request,separators=(",",":")).encode()+b"\n")
                child.stdin.close()
                # Wait for the actual protected IkaBot IPC and independent
                # read-only world player validation; a PID alone is not proof.
                deadline=time.monotonic()+self.launch_timeout
                candidate=ControlledIPCClient(descriptor)
                while time.monotonic()<deadline:
                    if self.owner.upstream.status(account.world)["suspended"]:
                        break
                    exit_code = child.poll()
                    if exit_code is not None:
                        reason = upstream_exit_reason(exit_code)
                        if reason is not None:
                            self.owner.upstream.suspend(account.world, reason)
                        break
                    if descriptor.exists():
                        try:
                            if candidate.validate_account(account) is True:
                                if self.owner.upstream.status(account.world)["suspended"]:
                                    break
                                self.router.use(account.id,descriptor)
                                self._promote(account,lease)
                                worker=ManagedAccountWorker(account,descriptor,child,lease,self.router)
                                self._workers[account.id]=worker
                                logger.info("Verified isolated recovered worker for account ID %s",account.id)
                                return worker
                        except (EngineIPCUnavailable,ValueError,OSError):
                            pass
                        # Do not repeat an ambiguous verification.
                        break
                    time.sleep(.2)
                self.owner.upstream.suspend(account.world, "inconclusive")
                raise RecoveryWorkerError("Trusted IkaBot account refresh unavailable or unverified")
            except (RecoveryCredentialsUnavailable, SessionBusyError) as exc:
                raise RecoveryWorkerError("Protected login unavailable or owner busy") from exc
            except Exception as exc:
                if isinstance(exc,RecoveryWorkerError):
                    raise
                raise RecoveryWorkerError("Isolated Gameforge login could not be verified") from exc
            finally:
                new_worker=self._workers.get(account.id)
                if child is not None and (
                    new_worker is None or new_worker.process is not child
                ):
                    ManagedAccountWorker(account,descriptor,child,lease,self.router).stop()
                if new_worker is None:
                    if prior is not None:
                        # Preserve stopped old owner/lease for a later retry;
                        # never allow a second process to acquire this identity.
                        self._workers[account.id]=prior
                    elif lease is not None:
                        lease.close()

    def close(self) -> None:
        with self._mutex:
            for aid, item in tuple(self._workers.items()):
                try:
                    item.stop()
                except (OSError,RecoveryWorkerError):
                    logger.warning("Account worker shutdown could not be verified")
                else:
                    item.lease.close()
                    del self._workers[aid]


class RecoverySupervisor:
    """Process-wide single login lane, with opt-in and private durable timing."""

    def __init__(self, accounts: list[Account], store: RecoveryStore,
                 workers: RecoveryWorkers, controller: TaskController,
                 credentials: RecoveryCredentials, *,
                 clock=None, poll_seconds: float = 30.0, observe_lifecycle: bool = False):
        self.accounts={a.id:a for a in accounts}
        self.store=store
        self.workers=workers
        self.controller=controller
        self.credentials=credentials
        self._clock=clock or time.time
        self.poll_seconds=poll_seconds
        self.observe_lifecycle = observe_lifecycle
        self._lifecycle_lock = (FileLock(str(store.path) + ".lifecycle-writer.lock", thread_local=False)
                                if observe_lifecycle else None)
        self._stop=threading.Event()
        self._wake=threading.Event()
        self._thread: threading.Thread | None=None
        self._suspected: dict[str,float]={}
        self._force: set[str]=set()
        self._mutex=threading.RLock()

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        if self._lifecycle_lock is not None:
            try:
                self._lifecycle_lock.acquire(timeout=0)
            except Timeout as exc:
                raise RecoveryWorkerError("Lifecycle observation writer already active") from exc
            try:
                self.store.invalidate_lifecycle_observations(list(self.accounts.values()))
            except BaseException:
                self._lifecycle_lock.release()
                raise
        try:
            self._start_runtime()
        except BaseException:
            if self._lifecycle_lock is not None:
                self._lifecycle_lock.release()
            raise

    def _start_runtime(self) -> None:
        self.store.protect_after_restart(list(self.accounts.values()))
        # A verified prior recovery or a durable accepted warehouse start
        # proves prior authenticated ownership. A policy alone never does.
        for account in self.accounts.values():
            event=self.store.event(account)
            policy=self.store.policy(account)
            if not policy["enabled"] or self.workers.get(account) is not None:
                continue
            if event and event["phase"]=="restored":
                self.store.record_loss(account)
            elif event is None and policy["auto_resume"] and not self.controller._ledger.has_unresolved(account.id):
                for job in self.store.desired(account,include_config=True):
                    if (job["restart_class"]!="warehouse_fill" or job["desired_state"]!="running"
                            or not job["last_task_id"]):
                        continue
                    try:
                        progress=self.store.fixed_transfer_progress(account,job["config"],task=job["task"])
                    except (RecoveryConflict,ValueError,OSError):
                        continue
                    if progress["uncertain"]:
                        continue
                    if progress["completed"]:
                        self.store.complete_job(account,job["id"],revision=job["revision"],
                                                warehouse_reason=progress.get("hold_reason") or "warehouse_intent_exhausted")
                        continue
                    self.store.record_loss(account)
                    break
        with self._mutex:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread=threading.Thread(target=self._loop,daemon=True,
                                          name="daedalus-auto-recovery")
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=3)
            if not self._thread.is_alive():
                self._thread=None
        self.workers.close()
        if self._lifecycle_lock is not None and self._thread is None:
            try:
                self.store.invalidate_lifecycle_observations(list(self.accounts.values()))
            finally:
                self._lifecycle_lock.release()

    def _upstream_suspended(self, account: Account) -> bool:
        owner = getattr(self.workers, "owner", None)
        return owner is not None and owner.upstream.status(account.world)["suspended"]

    def request_now(self, account: Account) -> dict[str,str]:
        """Queue a single forced attempt; HTTP never waits on game networking."""
        if account.id not in self.accounts or self.accounts[account.id]!=account:
            raise RecoveryWorkerError("Unknown configured recovery account")
        if self._upstream_suspended(account):
            raise RecoveryWorkerError("Upstream activity suspended")
        if not self.store.policy(account)["enabled"]:
            raise RecoveryWorkerError("Automatic recovery is not enabled")
        if self.workers.get(account) is not None and self.workers.get(account).alive():
            raise RecoveryWorkerError("Account worker is already running")
        self.store.reset_failed_for_manual_retry(account)
        self.store.record_loss(account)
        self.store.unpause(account)
        with self._mutex:
            self._force.add(account.id)
        self._wake.set()
        return {"account_id":account.id,"status":"queued"}

    def _observation_generation(self, account: Account) -> int | None:
        if not self.observe_lifecycle or self._stop.is_set():
            return None
        try:
            return self.store.lifecycle_generation(account)
        except Exception:  # noqa: BLE001 - observation failure cannot change existing authority
            logger.warning("Lifecycle observation unavailable")
            return None

    def _publish_observation(
        self, account: Account, *, generation: int | None, observed_at: float, process: Process,
        authentication: Authentication = Authentication.UNKNOWN,
        reason: Reason = Reason.NONE,
    ) -> None:
        """Project existing verification evidence; never perform another game probe."""
        if not self.observe_lifecycle or self._stop.is_set() or generation is None:
            return
        try:
            self.store.publish_lifecycle_observation(
                account, generation=generation, observed_at=observed_at,
                desired=Desired.RUNNING if account.enabled else Desired.STOPPED,
                process=process, authentication=authentication,
                credentials=CredentialAvailability.UNKNOWN, reason=reason,
            )
        except Exception:  # noqa: BLE001 - shadow status cannot change recovery authority
            logger.warning("Lifecycle observation unavailable")

    def _observe(self, account: Account) -> None:
        generation = self._observation_generation(account)
        observed_at = self._clock()
        worker=self.workers.get(account)
        if worker is None:
            # Existing sessions attached through the previous task controller
            # can still be observed safely, without claiming a second owner.
            existing=next((lease for lease in self.controller.owned_sessions()
                           if lease.account==account),None)
            if (existing is None or existing.phase not in (
                SessionPhase.AUTHENTICATED,SessionPhase.NEEDS_ASSISTANCE)):
                self._publish_observation(account, generation=generation, observed_at=observed_at, process=Process.UNKNOWN)
                return
        else:
            existing=worker.lease
        # A dead managed worker is definitive loss, not a transient timeout.
        if worker is not None and not worker.alive():
            self._publish_observation(account, generation=generation, observed_at=observed_at, process=Process.STOPPED)
            if existing.phase is SessionPhase.AUTHENTICATED:
                existing.transition(SessionPhase.NEEDS_ASSISTANCE)
            self.store.record_loss(account)
            worker.stop()
            return
        try:
            valid=self.workers.router.validate_account(account)
        except (EngineIPCUnavailable,ValueError,OSError):
            # A transport/parse failure is not independent proof of rotation.
            # Break the consecutive-negative sequence without authorizing login.
            self._suspected.pop(account.id,None)
            self._publish_observation(
                account, generation=generation, observed_at=observed_at,
                process=Process.RUNNING if worker is not None and worker.alive() else Process.UNKNOWN,
                reason=Reason.VERIFICATION_UNAVAILABLE,
            )
            return
        if valid:
            self._suspected.pop(account.id,None)
            verified = (
                valid is True and existing.phase is SessionPhase.AUTHENTICATED
                and (worker is None or worker.alive())
            )
            self._publish_observation(
                account, generation=generation, observed_at=observed_at,
                process=Process.RUNNING if verified or (worker is not None and worker.alive()) else Process.UNKNOWN,
                authentication=Authentication.VERIFIED if verified else Authentication.UNKNOWN,
                reason=Reason.NONE if verified else Reason.VERIFICATION_UNAVAILABLE,
            )
            return
        self._publish_observation(
            account, generation=generation, observed_at=observed_at,
            process=Process.RUNNING if worker is not None and worker.alive() else Process.UNKNOWN,
            authentication=Authentication.REJECTED if valid is False else Authentication.UNKNOWN,
            reason=Reason.VERIFICATION_REJECTED if valid is False else Reason.VERIFICATION_UNAVAILABLE,
        )
        now=self._clock()
        first=self._suspected.setdefault(account.id,now)
        if now-first >= 10:
            self.store.record_loss(account)
            # Block the old game's child tasks as soon as loss is confirmed.
            # The owner lease is intentionally held through grace/recovery.
            if existing.phase is SessionPhase.AUTHENTICATED:
                existing.transition(SessionPhase.NEEDS_ASSISTANCE)
            if worker is not None:
                worker.stop()
            self._suspected.pop(account.id,None)

    def _resume_jobs(self, account: Account, epoch: str) -> dict[str,int]:
        totals={"restored":0,"completed":0,"skipped":0,"unconfirmed":0}
        if (self._stop.is_set() or self._upstream_suspended(account)
                or not self.store.resume_permitted(account, epoch)):
            return totals
        if self.controller._ledger.has_unresolved(account.id) or self.store.production_blocked(account):
            totals["skipped"]=len(self.store.desired(account))
            return totals
        try:
            running=self.controller.list_tasks(account.id)["engine_tasks"]
        except (EngineIPCUnavailable,TaskUnavailable,ValueError,OSError):
            totals["skipped"]=len(self.store.desired(account))
            return totals
        active={str(row["task"]) for row in running
                if row.get("status") in ("running","stopping")}
        if "fillCityWarehouse" not in active:
            self.store.settle_warehouse_jobs(account)
        jobs=self.store.desired(account,include_config=True)
        uncertain_warehouse=self.store.warehouse_transport_uncertain(account)
        for job in jobs:
            if self._stop.is_set() or self._upstream_suspended(account):
                break
            if job["desired_state"]!="running":
                continue
            if job["restart_class"] not in (
                    "continuous", "reconcile_construction", "convergent_transport",
                    "fixed_transfer", "warehouse_fill"
                ) or job["task"] in active:
                totals["skipped"]+=1
                continue
            # Two identical task types with different configs are ambiguous
            # because the current engine's task listing omits config hashes.
            if sum(j["task"]==job["task"] and j["desired_state"]=="running"
                   for j in jobs)>1:
                totals["skipped"]+=1
                continue
            if (job["task"] in TRANSPORT_TASKS and
                    (uncertain_warehouse or "fillCityWarehouse" in active or
                     (job["task"]=="fillCityWarehouse" and active & TRANSPORT_TASKS))):
                totals["skipped"]+=1
                continue
            resume_config=job["config"]
            if job["restart_class"] in (
                "reconcile_construction", "convergent_transport", "fixed_transfer", "warehouse_fill"
            ):
                try:
                    if job["restart_class"]=="reconcile_construction":
                        plan=construction_plan(self.controller._ipc,account,resume_config)
                    elif job["restart_class"]=="fixed_transfer":
                        plan=fixed_transfer_plan(
                            self.store,self.controller._ipc,account,resume_config,
                        )
                    elif job["restart_class"]=="warehouse_fill":
                        plan=warehouse_fill_plan(self.store,self.controller._ipc,account,resume_config)
                    else:
                        plan=convergent_transport_plan(
                            self.controller._ipc,account,job["task"],resume_config,
                        )
                except (EngineIPCUnavailable,TaskUnavailable,ValueError,OSError):
                    # Cannot prove the remaining operations: retry only a
                    # read-only preflight in a future healthy supervisor tick.
                    if job["restart_class"]=="warehouse_fill":
                        self.store.record_warehouse_reason(account, job["id"], job["revision"],
                                                           "warehouse_observation_unavailable")
                    totals["skipped"]+=1
                    continue
                if job["restart_class"]=="warehouse_fill":
                    self.store.record_warehouse_reason(account, job["id"], job["revision"], plan.reason)
                if plan.state=="completed":
                    if self.store.complete_job(
                        account,job["id"],revision=job["revision"], epoch=epoch,
                        warehouse_reason=plan.reason if job["restart_class"]=="warehouse_fill" else None,
                    ):
                        totals["completed"]+=1
                    else:
                        totals["skipped"]+=1
                    continue
                if plan.state!="ready" or plan.config is None:
                    totals["skipped"]+=1
                    continue
                resume_config=plan.config
            prepared=self.store.begin_resume(account,job["id"],epoch)
            if prepared is None:
                totals["skipped"]+=1
                continue
            # Recheck a possible user stop after reserving the durable
            # receipt; a recovery racing a policy change cannot revive a job.
            latest=next((row for row in self.store.desired(account)
                        if row["id"]==job["id"]),None)
            if (self._upstream_suspended(account) or not self.store.resume_permitted(account, epoch)
                    or latest is None or latest["desired_state"]!="running"
                    or latest["revision"]!=prepared["revision"]):
                self.store.finish_resume(
                    account,job["id"],epoch,status="skipped",
                )
                totals["skipped"]+=1
                continue
            self._telemetry_resume(account, job["id"], epoch, prepared["request_id"], "dispatching")
            receipt_resolved=False
            try:
                result=self.controller.start(
                    account.id,prepared["task"],resume_config,
                    prepared["request_id"],confirmed=True,track_desired=False,
                )
                if result.get("status")!="started":
                    raise TaskUnavailable("No fresh engine start receipt")
                live=self.controller.list_tasks(account.id)["engine_tasks"]
                fast_completion=None
                if not any(x.get("task_id")==result["task_id"] and
                           x.get("status")=="running" for x in live):
                    if job["restart_class"] != "warehouse_fill":
                        raise TaskUnavailable("New task is not verified as running")
                    progress = self.store.fixed_transfer_progress(account, resume_config, task=job["task"])
                    if progress["uncertain"] or not progress["completed"]:
                        raise TaskUnavailable("New warehouse task has no verified completion")
                    fast_completion=progress.get("hold_reason") or "warehouse_intent_exhausted"
                latest=next((row for row in self.store.desired(account)
                            if row["id"]==job["id"]),None)
                if (not self.store.resume_permitted(account, epoch)
                        or latest is None or latest["desired_state"]!="running"
                        or latest["revision"]!=prepared["revision"]):
                    # User requested stop while IPC was in flight. Stop the
                    # newly started task; never label it as desired-running.
                    self.controller.stop(account.id,result["task_id"])
                    self.store.finish_resume(
                        account,job["id"],epoch,status="skipped",
                    )
                    self._telemetry_resume(account, job["id"], epoch, prepared["request_id"], "skipped")
                    totals["skipped"]+=1
                    continue
                self.store.finish_resume(
                    account,job["id"],epoch,status="started",
                    task_id=result["task_id"],revision=prepared["revision"],
                )
                receipt_resolved=True
                self._telemetry_resume(account, job["id"], epoch, prepared["request_id"],
                                       "started", result["task_id"])
                if fast_completion:
                    # A very short warehouse job may complete before the task
                    # listing sees it. Resolve its launch receipt first, then
                    # retire the intent without treating it as stopped.
                    if self.store.complete_job(account,job["id"],revision=prepared["revision"],
                                               epoch=epoch,warehouse_reason=fast_completion):
                        totals["completed"]+=1
                    else:
                        latest=next((row for row in self.store.desired(account)
                                     if row["id"]==job["id"]),None)
                        totals["completed" if latest and latest["desired_state"]=="completed" else "skipped"]+=1
                else:
                    active.add(job["task"])
                    totals["restored"]+=1
            except Exception:  # noqa: BLE001 - sanitized boundary or independent recovery loop
                # A lost IPC response may already have launched the task.
                # Stop the account's entire reconciliation, never retry it.
                if receipt_resolved:
                    # The launch receipt is already durable; a later local
                    # terminal-state write failure cannot make it unconfirmed.
                    totals["skipped"]+=1
                else:
                    self.store.finish_resume(account,job["id"],epoch,status="unconfirmed")
                    self._telemetry_resume(account, job["id"], epoch, prepared["request_id"], "unconfirmed")
                    totals["unconfirmed"]+=1
                break
        return totals

    def _telemetry_resume(self, account, job_id, epoch, request_id, state, task_id=None):
        observe = getattr(self.controller, "observe_recovery_receipt", None)
        if callable(observe):
            try:
                observe(account, job_id, epoch, request_id, state, task_id)
            except Exception:  # noqa: BLE001 - observations must not alter recovery
                logger.warning("Task telemetry unavailable during recovery")

    def _record_failed_attempt(self, account: Account, epoch: str, reason: str) -> None:
        """Respect concurrent policy revocation on every failure path."""
        try:
            self.store.outcome(account, epoch, success=False, reason=reason)
        except RecoveryConflict:
            logger.info("Recovery approval changed before failure was recorded")

    def tick(self) -> None:
        """One bounded reconciliation cycle; called only in backend thread/tests."""
        for account in self.accounts.values():
            if self._upstream_suspended(account):
                process = Process.UNKNOWN
                try:
                    quiesce = getattr(self.workers, "quiesce_suspended", None)
                    if callable(quiesce) and quiesce(account):
                        process = Process.STOPPED
                except (RecoveryWorkerError, OSError):
                    logger.warning("Suspended worker cleanup is uncertain; lease retained")
                self._publish_observation(
                    account, generation=self._observation_generation(account),
                    observed_at=self._clock(), process=process,
                    reason=Reason.VERIFICATION_UNAVAILABLE,
                )
                continue
            if not account.enabled:
                self._publish_observation(
                    account, generation=self._observation_generation(account),
                    observed_at=self._clock(), process=Process.UNKNOWN,
                )
                continue
            try:
                self._observe(account)
            except (RecoveryWorkerError, OSError):
                # A failed cleanup must not block independent accounts.
                logger.warning("Account worker cleanup requires reconciliation")
        for account in self.accounts.values():
            if self._stop.is_set():
                break
            with self._mutex:
                force=account.id in self._force
                self._force.discard(account.id)
            if self._upstream_suspended(account):
                continue
            # A pending recovery record is historical state, not proof that
            # the current owner has lost authentication. Never make a second
            # login attempt against an already authenticated owner.
            worker = self.workers.get(account)
            if ((worker is not None and worker.alive()
                    and worker.lease.phase is SessionPhase.AUTHENTICATED)
                    or any(lease.account == account
                           and lease.phase is SessionPhase.AUTHENTICATED
                           for lease in self.controller.owned_sessions())):
                continue
            attempt=self.store.claim_due(account,force=force)
            if attempt is None:
                continue
            try:
                credentials_available = self.credentials.available(account)
            except Exception:  # noqa: BLE001 - provider failure must not strand a claimed epoch
                # Never log provider exception text or interpret it as token expiry.
                self._record_failed_attempt(account, attempt["epoch"], "credential_check_error")
                continue
            if not credentials_available:
                self._record_failed_attempt(account, attempt["epoch"], "token_unavailable")
                continue
            try:
                self.workers.start(account)
            except RecoveryWorkerError:
                self._record_failed_attempt(account, attempt["epoch"], "needs_assistance")
                continue
            except Exception:  # noqa: BLE001 - unknown startup failure is terminal, not replayed
                self._record_failed_attempt(account, attempt["epoch"], "worker_start_error")
                continue
            if self._upstream_suspended(account):
                self._record_failed_attempt(account, attempt["epoch"], "needs_assistance")
                continue
            try:
                self.store.outcome(account,attempt["epoch"],success=True)
            except RecoveryConflict:
                # The user revoked recovery while the login was in flight.
                # Never restore jobs against a deleted or superseded epoch.
                logger.info("Recovery approval changed during worker startup")
                continue
            self._resume_jobs(account,attempt["epoch"])
        # Building work may already be queued in-game, or resources may be
        # missing during the first fresh read. Re-check only after a verified
        # worker is live. No dispatch receipt exists until a plan is ready.
        for account in self.accounts.values():
            policy=self.store.policy(account)
            event=self.store.event(account)
            worker=self.workers.get(account)
            if (self._stop.is_set() or self._upstream_suspended(account) or not policy["enabled"]
                    or not policy["auto_resume"] or not event
                    or event["phase"]!="restored" or worker is None
                    or not worker.alive()):
                continue
            self._resume_jobs(account,event["epoch"])

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:  # noqa: BLE001 - sanitized boundary or independent recovery loop
                logger.warning("One recovery cycle failed safely; retry will remain bounded")
            self._wake.wait(self.poll_seconds)
            self._wake.clear()
