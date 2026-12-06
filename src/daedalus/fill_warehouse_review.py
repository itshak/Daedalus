"""Account-specific, independently checked warehouse fill allocation."""
from daedalus.daily_distribution_review import _city

TASK = "fillCityWarehouse"
RESOURCES = ("wood", "wine", "marble", "crystal", "sulfur")
FILL_PREVIEW_MESSAGES = {
    "fill_session_unavailable": "The selected account worker is disconnected or busy. Refresh account status and retry.",
    "fill_inventory_unavailable": "The selected account city list could not be verified.",
    "fill_worker_unavailable": "The warehouse preview worker did not return a usable response.",
    "fill_scope_changed": "The owned city list changed or the warehouse observation could not be verified. Refresh city data.",
    "fill_preflight_unavailable": "The selected account is not ready for a new automation. Check Activity and account status.",
    "fill_destination_unavailable": "Destination warehouse could not be read. Refresh city data and retry.",
    "fill_incoming_unavailable": "Incoming cargo could not be verified. No transfer was started.",
    "fill_source_unavailable": "Source city stock could not be read. Refresh city data and retry.",
    "fill_fleet_unavailable": "Selected fleet is unavailable or its capacity could not be verified.",
}



def draft_fill(v):
    required = {"destination_city", "resource", "useFreighters"}
    if (not isinstance(v, dict) or not required <= set(v) <= required | {"source_city_ids", "source_reserve", "target_stock"}
            or v["resource"] not in RESOURCES or type(v["useFreighters"]) is not bool):
        raise ValueError("Choose a destination, resource and fleet")
    clean = {**v, "destination_city": _city(v["destination_city"])}
    if "source_city_ids" in v:
        ids = v["source_city_ids"]
        if not isinstance(ids, list) or not 1 <= len(ids) <= 99:
            raise ValueError("Choose at least one source city")
        ids = [_city(cid) for cid in ids]
        if len(set(ids)) != len(ids) or clean["destination_city"] in ids:
            raise ValueError("Choose distinct source cities other than the destination")
        clean["source_city_ids"] = sorted(ids)
    for key in ("source_reserve", "target_stock"):
        if key in v:
            if not amount(v[key]):
                raise ValueError("Invalid warehouse stock limit")
            if key == "source_reserve" and v[key] == 0:
                clean.pop(key)
    return clean


def amount(v, max_value=10**12):
    return type(v) is int and 0 <= v <= max_value


def name(v):
    return isinstance(v, str) and 0 < len(v) <= 120 and not any(ord(c) < 32 or c in "<>" for c in v)


def fill_budget(d, stock, free, incoming):
    budget = max(0, free - incoming)
    if "target_stock" in d:
        budget = min(budget, max(0, d["target_stock"] - stock - incoming))
    return budget


def validate_fill(d, o):
    keys = {"destination_city", "destination_name", "stock", "free_space", "incoming",
            "budget", "amount", "sources", "capacity", "total_ships", "available_ships"}
    if (not isinstance(o, dict) or set(o) != keys or o["destination_city"] != d["destination_city"]
            or not name(o["destination_name"]) or any(not amount(o[k]) for k in ("stock", "free_space", "incoming", "budget", "amount"))
            or o["budget"] != fill_budget(d, o["stock"], o["free_space"], o["incoming"])
            or any(not amount(o[k], 10**8) for k in ("capacity", "total_ships", "available_ships"))
            or o["available_ships"] > o["total_ships"] or not isinstance(o["sources"], list)
            or not 0 <= len(o["sources"]) <= 99):
        raise ValueError("Invalid fill observation")
    remaining, last = o["budget"], 0
    for row in o["sources"]:
        if (not isinstance(row, dict) or set(row) != {"city_id", "city_name", "stock", "amount"}
                or type(row["city_id"]) is not int or not last < row["city_id"] < 10**12
                or row["city_id"] == d["destination_city"] or not name(row["city_name"])
                or not amount(row["stock"]) or not amount(row["amount"])
                or row["amount"] != min(remaining, max(0, row["stock"] - d.get("source_reserve", 0)))):
            raise ValueError("Invalid source allocation")
        last = row["city_id"]
        remaining -= row["amount"]
    if "source_city_ids" in d and [r["city_id"] for r in o["sources"]] != d["source_city_ids"]:
        raise ValueError("Reviewed source scope changed")
    if o["amount"] != o["budget"]-remaining or o["amount"] and not (o["capacity"] and o["total_ships"]):
        raise ValueError("Invalid warehouse budget or fleet")
    return o


def fill_summary(d, o):
    validate_fill(d, o)
    lines = [f"{o['destination_name']} · {d['resource']}",
             f"Current stock: {o['stock']:,}; free space: {o['free_space']:,}; incoming: {o['incoming']:,}",
             f"Available budget: {o['budget']:,}; planned transfer: {o['amount']:,}",
             f"{o['available_ships']:,}/{o['total_ships']:,} vessels free; {o['capacity']:,} per vessel."]
    accepted_incoming = min(o["incoming"], o["free_space"])
    projected = o["stock"] + accepted_incoming + o["amount"]
    unfilled = o["budget"] - o["amount"]
    remaining_space = max(0, o["free_space"] - o["incoming"] - o["amount"])
    if "target_stock" in d:
        lines.append(f"Destination stock target: {d['target_stock']:,} (includes incoming cargo).")
    if d.get("source_reserve"):
        lines.append(f"Minimum retained stock per source: {d['source_reserve']:,}.")
    lines.append(f"Projected destination stock: {projected:,}; remaining free space: {remaining_space:,} "
                 "if reviewed cargo and incoming cargo fit and arrive.")
    if o["incoming"] > o["free_space"]:
        lines.append(f"Incoming cargo exceeds observed free space by {o['incoming'] - o['free_space']:,}; "
                     "no additional transfer is planned.")
    elif unfilled:
        label = "Unfilled target budget" if "target_stock" in d else "Unfilled storage"
        lines.append(f"{label}: {unfilled:,} (insufficient available source stock above reserve).")
    elif "target_stock" in d:
        lines.append("Reviewed cargo covers the available target budget; physical storage may limit the target.")
    elif not o["amount"]:
        lines.append("No additional cargo needed within the observed storage budget.")
    else:
        lines.append("Reviewed cargo covers the remaining observed storage budget.")
    lines.append("Source scope: selected owned cities only." if "source_city_ids" in d
                 else "Source scope: all other owned cities.")
    lines.append("Source balances (stock → projected remaining after reviewed transfer):")
    lines += [f"{r['city_name']}: {r['stock']:,} → {r['stock'] - r['amount']:,} (send {r['amount']:,})"
              for r in o["sources"]]
    sources = sum(r["amount"] > 0 for r in o["sources"])
    free_capacity = o["available_ships"] * o["capacity"]
    full_capacity = o["total_ships"] * o["capacity"]
    if o["amount"]:
        first_source = next(r for r in o["sources"] if r["amount"])
        first_load = min(first_source["amount"], free_capacity)
        minimum_loads = sum((r["amount"] + full_capacity - 1) // full_capacity
                            for r in o["sources"] if r["amount"])
        lines.append(f"First source load at observed availability: up to {first_load:,}; "
                     f"minimum loads with full fleet: {minimum_loads:,} (separate source cities).")
        if not free_capacity:
            lines.append("Fleet busy: transfer may queue or wait for available vessels.")
    lines.append("Stock and fleet estimates only; excludes later production, consumption and other changes. No ETA.")
    lines.append("One-time transfer. Current storage and incoming cargo rechecked before every load.")
    lines.append("Recovery requires an enabled server policy and verified checkpoints. Ambiguous receipts require review."
                 if 0 < sources <= 40 else "Recovery: manual review (no checkpointable positive allocation or too many sources).")
    return "\n".join(lines)


WAREHOUSE_RECOVERY_MESSAGES = {
    "warehouse_untracked": "Manual review: no eligible positive allocation or more than 40 source cities.",
    "warehouse_recovery_unavailable": "Automatic recovery is unavailable on this server.",
    "warehouse_policy_disabled": "Automatic recovery is disabled for this account.",
    "warehouse_token_unavailable": "Automatic recovery is blocked until a saved server login is available.",
    "warehouse_recovery_paused": "Automatic recovery is paused.",
    "warehouse_checkpoint_eligible": "Automatic recovery eligible: resumes only remaining reviewed cargo after fresh checks.",
}


def warehouse_recovery_message(reason):
    return WAREHOUSE_RECOVERY_MESSAGES.get(reason, "Automatic recovery eligibility was not reported by the server.")
