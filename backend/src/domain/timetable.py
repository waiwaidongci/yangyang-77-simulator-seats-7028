from math import ceil


def planning_forecast(forecast) -> float:
    """Round to the three-decimal precision shown on the prediction sheet.

    Exact periodic histories can leave a few ulps of floating-point noise
    around an integer (for example 17.000000000000004).  Ceiling the raw
    value would invent one seat of shortage on a day whose reported forecast
    and capacity are both 17.
    """
    return round(float(forecast), 3)


def required_seats(forecast) -> int:
    return max(0, ceil(planning_forecast(forecast)))


def suggest(row, forecast, standby_ratio):
    values = row["values"]
    seats = values["scheduled_seats"]
    expected = planning_forecast(forecast)
    required = required_seats(forecast)
    shortage = max(0, required - seats)
    if shortage > 0:
        action = "extra_briefing"
    elif seats > 0 and expected >= seats * standby_ratio:
        action = "standby_instructor"
    else:
        action = "normal_timetable"
    return {
        "key": row["key"],
        "action": action,
        "day": values["day"],
        "training_center": values["training_center"],
        "expected_requests": expected,
        "scheduled_seats": seats,
        "required_seats": required,
        "shortage_seats": shortage,
        "missing_seats": shortage,
        "actual_shortage_seats": shortage,
        "suggested_extra_seats": shortage,
    }
