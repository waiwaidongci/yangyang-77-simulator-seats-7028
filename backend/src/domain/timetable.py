from math import ceil


def suggest(row, forecast, standby_ratio):
    values = row["values"]
    seats = values["scheduled_seats"]
    if forecast > seats:
        action = "extra_briefing"
    elif seats > 0 and forecast >= seats * standby_ratio:
        action = "standby_instructor"
    else:
        action = "normal_timetable"
    return {
        "key": row["key"],
        "action": action,
        "day": values["day"],
        "training_center": values["training_center"],
        "expected_requests": round(float(forecast), 3),
        "scheduled_seats": seats,
        "suggested_extra_seats": max(0, ceil(forecast) - seats),
    }
