from datetime import date, timedelta

MIN_HISTORY_DAYS = 49
MAX_FORECAST_DAYS = 14


def parse_day(row):
    value = row["values"]["day"]
    try:
        day = date.fromisoformat(value)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"{row['key']}: day must use YYYY-MM-DD") from exc
    if day.isoformat() != value:
        raise ValueError(f"{row['key']}: day must use YYYY-MM-DD")
    return day


def require_continuity(center, series):
    for (earlier, _), (later, _) in zip(series, series[1:]):
        if later - earlier != timedelta(days=1):
            raise ValueError(f"{center}: missing daily observation after {earlier.isoformat()}")


def collect_centers(rows):
    centers = {}
    seen = set()
    for row in rows:
        center = row["values"]["training_center"]
        day = parse_day(row)
        if (center, day) in seen:
            raise ValueError(f"{row['key']}: duplicate center date")
        seen.add((center, day))
        completed = row["values"].get("actual_requests") is not None
        group = row["group"]
        if group not in ("reference", "candidate") or completed != (group == "reference"):
            raise ValueError(f"{row['key']}: only reference days may carry actual requests")
        centers.setdefault(center, {"reference": [], "candidate": []})[group].append((day, row))

    if not centers:
        raise ValueError("at least one training center is required")
    for center, groups in centers.items():
        reference = groups["reference"]
        candidates = groups["candidate"]
        reference.sort(key=lambda pair: pair[0])
        candidates.sort(key=lambda pair: pair[0])
        if len(reference) < MIN_HISTORY_DAYS:
            raise ValueError(f"{center}: at least {MIN_HISTORY_DAYS} completed days are required")
        if not 1 <= len(candidates) <= MAX_FORECAST_DAYS:
            raise ValueError(f"{center}: provide 1 to {MAX_FORECAST_DAYS} future days")
        require_continuity(center, reference + candidates)
    return dict(sorted(centers.items()))
