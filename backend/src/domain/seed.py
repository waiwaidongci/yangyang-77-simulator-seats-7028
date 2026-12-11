from datetime import date, timedelta

import numpy as np

START = date(2026, 9, 21)
HISTORY_DAYS = 63
CAPACITY = {
    "JETTY-N": (34, 25, 26, 26, 31, 19, 17),
    "JETTY-S": (33, 30, 32, 32, 30, 20, 20),
}


def _sample(center, day, group, capacity, requested=None):
    values = {"training_center": center, "day": day.isoformat(), "scheduled_seats": capacity}
    if requested is not None:
        values["actual_requests"] = requested
    return {"key": f"{center}-{day:%m%d}", "group": group, "values": values}


def demo() -> list[dict]:
    rng = np.random.default_rng(7721)
    rows = []
    weekday_slots = (4, 9, 11, 10, 6, -3, -6)
    for center_idx, (center, capacity) in enumerate(CAPACITY.items()):
        for offset in range(HISTORY_DAYS):
            day = START + timedelta(days=offset)
            weekday = day.weekday()
            demand = round(16 - 4 * center_idx + weekday_slots[weekday] +
                           offset * (0.16 - 0.025 * center_idx) + rng.normal(0, 0.66))
            rows.append(_sample(center, day, "reference", capacity[weekday], demand))
        for offset in range(HISTORY_DAYS, HISTORY_DAYS + 7):
            day = START + timedelta(days=offset)
            rows.append(_sample(center, day, "candidate", capacity[day.weekday()]))
    return rows
