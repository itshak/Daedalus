"""Strict nonsecret research advisor projection and selection."""
from __future__ import annotations

import re


def validate_study_choice(row):
    if (not isinstance(row, dict) or set(row) != {"index", "name", "research_type"}
            or type(row["index"]) is not int or not 0 <= row["index"] <= 99
            or not isinstance(row["name"], str) or not 0 < len(row["name"]) <= 160
            or any(ord(c) < 32 or c in "<>" for c in row["name"])
            or not isinstance(row["research_type"], str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", row["research_type"])):
        raise ValueError("Invalid research advisor choice")
    return dict(row)


def validate_studies(rows):
    if rows is None:
        return None
    if not isinstance(rows, list) or len(rows) > 16:
        raise ValueError("Invalid research advisor inventory")
    result = [validate_study_choice(row) for row in rows]
    if (len({row["index"] for row in result}) != len(result)
            or len({row["research_type"] for row in result}) != len(result)):
        raise ValueError("Ambiguous research advisor choices")
    return result

# The upstream experiment prerequisite and CLI affordability calculation use
# 300,000 crystal. Treat this as a planning unit, not a verified game debit.
EXPERIMENT_CRYSTAL = 300_000


def experiment_budget(rows, qty):
    """Pure presentation of the selected academies' observed crystal budget."""
    result = []
    for row in rows:
        affordable = row["crystal"] // EXPERIMENT_CRYSTAL
        if row["crystal"] < EXPERIMENT_CRYSTAL:
            state = "Insufficient crystal"
        elif row["cooldown"]:
            state = "Cooling down"
        elif row["can_experiment_now"]:
            state = "Ready now"
        else:
            state = "Not ready (eligibility unconfirmed)"
        result.append({"city_name": row["city_name"], "crystal": row["crystal"],
                       "affordable": affordable, "state": state})
    lines = ["Planning basis: 300,000 crystal per experiment (upstream threshold)."]
    if qty is None:
        lines.append("Automatic: recurring in selected academies; no fixed total spend.")
    else:
        lines.append(f"Requested: {qty:,} experiments; planning budget: {qty * EXPERIMENT_CRYSTAL:,} crystal.")
        if result:
            gap = max(0, qty * EXPERIMENT_CRYSTAL - result[0]["crystal"])
            lines.append(f"Current-stock shortfall: {gap:,} crystal."
                         + (" Fixed run stops if crystal runs out." if gap else ""))
    lines.extend(f"{r['city_name']}: {r['crystal']:,} crystal; {r['affordable']:,} experiments "
                 f"on current stock; {r['state']}." for r in result)
    lines.append("Approximately four-hour cooldown; no exact completion time or verified debit. "
                 "Production, incoming cargo and other spending are excluded.")
    return "\n".join(lines)
