"""Validated fixed tavern observations and one-shot review drafts."""


def validate_serving_options(value, current, wine):
    if value is None:
        return None
    if (not isinstance(value, list) or not 1 <= len(value) <= 151
            or any(not isinstance(row, list) or len(row) != 2
                   or type(row[0]) is not int or not 0 <= row[0] <= 150
                   or type(row[1]) is not int or not 0 <= row[1] <= 10**9 for row in value)):
        raise ValueError("Invalid tavern serving options")
    levels = dict(value)
    if len(levels) != len(value) or current not in levels or levels[current] != wine:
        raise ValueError("Inconsistent tavern serving options")
    return value


def fixed_tavern_review(rows, percentage):
    if type(percentage) is not int or not 0 <= percentage <= 100:
        raise ValueError("Choose a percentage from 0 to 100")
    result = []
    for row in rows:
        current, wine = row["serving_level"], row["wine_per_hour"]
        options = validate_serving_options(row.get("serving_options"), current, wine)
        if options is None:
            raise ValueError("Serving choices unavailable for a selected tavern")
        levels = dict(options)
        maximum = max(levels)
        target = maximum * percentage // 100
        if target not in levels:
            raise ValueError("Target serving unavailable")
        result.append({"city_id": row["city_id"], "city_name": row["city_name"],
                       "current_level": current, "max_level": maximum, "target_level": target,
                       "current_wine": wine, "target_wine": levels[target]})
    return validate_fixed_tavern({"percentage": percentage, "rows": result})


def validate_fixed_tavern(value):
    if (not isinstance(value, dict) or set(value) != {"percentage", "rows"}
            or type(value["percentage"]) is not int or not 0 <= value["percentage"] <= 100
            or not isinstance(value["rows"], list) or not 1 <= len(value["rows"]) <= 100):
        raise ValueError("Invalid fixed tavern review")
    seen = set()
    for row in value["rows"]:
        if (not isinstance(row, dict) or set(row) != {"city_id", "city_name", "current_level", "max_level",
                    "target_level", "current_wine", "target_wine"}
                or type(row["city_id"]) is not int or not 0 < row["city_id"] < 10**12
                or row["city_id"] in seen or not isinstance(row["city_name"], str)
                or not 0 < len(row["city_name"]) <= 100
                or any(ord(c) < 32 or c in "<>" for c in row["city_name"])
                or type(row["max_level"]) is not int or not 0 <= row["max_level"] <= 150
                or any(type(row[k]) is not int or not 0 <= row[k] <= row["max_level"]
                       for k in ("current_level", "target_level"))
                or row["target_level"] != row["max_level"] * value["percentage"] // 100
                or any(type(row[k]) is not int or not 0 <= row[k] <= 10**9
                       for k in ("current_wine", "target_wine"))):
            raise ValueError("Invalid reviewed tavern row")
        seen.add(row["city_id"])
    return value

def validate_wine_alert_inputs(value):
    if (not isinstance(value, dict) or set(value) != {"wine_spendings", "wine_press_level", "wine_producer"}
            or any(value[k] is not None and (type(value[k]) is not int or not 0 <= value[k] <= bound)
                   for k, bound in (("wine_spendings", 10**9), ("wine_press_level", 100)))
            or (value["wine_producer"] is not None and type(value["wine_producer"]) is not bool)):
        raise ValueError("Invalid wine alert inputs")
    return dict(value)


def wine_alert_snapshot(rows):
    """Render only the existing verified gross serving observations.

    Optional alert inputs expose the current wine-spendings observation and
    press level used by the alert. They are not a shipment allocation.
    """
    if not isinstance(rows, list) or len(rows) > 100:
        raise ValueError("Invalid wine observation")
    seen = set()
    lines = ["Selected account · current wine snapshot (read only)."]
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid wine city")  # noqa: TRY004 - malformed remote observation
        cid, name = row.get("city_id"), row.get("city_name")
        wine, rate, has = row.get("wine"), row.get("wine_per_hour"), row.get("has_tavern")
        if (type(cid) is not int or not 0 < cid < 10**12 or cid in seen
                or not isinstance(name, str) or not 0 < len(name) <= 100
                or any(ord(c) < 32 or c in "<>" for c in name)
                or type(wine) is not int or not 0 <= wine <= 10**15
                or type(has) is not bool
                or (rate is not None and (type(rate) is not int or not 0 <= rate <= 10**9))):
            raise ValueError("Invalid wine city")
        seen.add(cid)
        if not has:
            status = "no tavern; skipped by low-wine alert"
        elif rate is None:
            status = "serving consumption unavailable"
        elif rate == 0:
            status = "no serving consumption"
        else:
            minutes = wine * 60 // rate
            status = f"{rate:,} gross wine/hour; {minutes//60:,}h {minutes%60:02d}m at observed serving"
        lines.append(f"{name}: {wine:,} wine; {status}.")
        if "alert_inputs" in row:
            inputs = validate_wine_alert_inputs(row["alert_inputs"])
            spend, press = inputs["wine_spendings"], inputs["wine_press_level"]
            if has and spend is not None and press is not None:
                adjusted = spend * (100 - press)
                if adjusted:
                    minutes = wine * 6000 // adjusted
                    lines.append(f"  Alert-model stock duration: {minutes//60:,}h {minutes%60:02d}m "
                                 f"(wine spendings {spend:,}/h; press level {press}).")
                else:
                    lines.append("  Alert model: no adjusted consumption.")
            elif has:
                lines.append("  Alert-model duration unavailable.")
            producer = inputs["wine_producer"]
            if producer is True:
                lines.append("  Observed wine-producing island; donor candidate only, not verified transfer availability.")
            elif producer is None:
                lines.append("  Island resource type unavailable.")
    if not rows:
        lines.append("No city observations returned.")
    lines.append("Gross duration is not the alert trigger estimate. When available, the separate alert-model "
                 "duration applies the observed press reduction; it is a constant-stock snapshot, "
                 "not a prediction of future production, consumption or incoming shipments.")
    lines.append("If enabled, the engine checks for existing wine cargo and chooses an eligible "
                 "wine-producing donor with enough stock at execution. Donor availability is not verified here.")
    return "\n".join(lines)
