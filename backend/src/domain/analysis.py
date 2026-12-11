from collections import Counter

import numpy as np

from .calendar import collect_centers
from .smoothing import fit, predict
from .spec import SETTINGS
from .timetable import suggest
from .validation import evaluate


def compute(rows: list[dict], settings: dict) -> dict:
    params = {key: settings.get(key, limits[0]) for key, limits in SETTINGS.items()}
    weights = (params["level_weight"], params["trend_weight"], params["season_weight"], params["damping"])
    centers = collect_centers(rows)
    assessments = {}
    items = []
    for center, groups in centers.items():
        reference, candidates = groups["reference"], groups["candidate"]
        series = np.asarray([row["values"]["actual_requests"] for _, row in reference], dtype=float)
        assessments[center] = evaluate(reference, series, weights)
        final = fit(series, *weights)
        estimates = predict(final, len(candidates), weights[-1])
        items.extend(
            suggest(row, forecast, params["standby_ratio"])
            for (_, row), forecast in zip(candidates, estimates, strict=True)
        )
        assessments[center]["completed_days"] = len(reference)
        assessments[center]["forecast_days"] = len(candidates)
    return {"metrics": {"centers": assessments, "action_counts": dict(Counter(item["action"] for item in items))},
            "items": items}
