import numpy as np

from .smoothing import SEASON_LENGTH, fit, predict

BACKTEST_WEEKS = 3


def evaluate(reference, series, weights):
    windows = []
    errors = []
    baseline_errors = []
    horizon = SEASON_LENGTH * BACKTEST_WEEKS
    for start in range(len(series) - horizon, len(series), SEASON_LENGTH):
        fit_to = series[:start]
        actual = series[start:start + SEASON_LENGTH]
        model = fit(fit_to, *weights)
        expected = predict(model, SEASON_LENGTH, weights[-1])
        seasonal_naive = fit_to[-SEASON_LENGTH:]
        residuals = np.abs(actual - expected)
        baseline_residuals = np.abs(actual - seasonal_naive)
        errors.extend(residuals)
        baseline_errors.extend(baseline_residuals)
        windows.append({
            "first_day": reference[start][0].isoformat(),
            "last_day": reference[start + SEASON_LENGTH - 1][0].isoformat(),
            "history_days": start,
            "mae": round(float(residuals.mean()), 4),
            "seasonal_naive_mae": round(float(baseline_residuals.mean()), 4),
        })
    return {
        "backtest_windows": windows,
        "mae": round(float(np.mean(errors)), 4),
        "seasonal_naive_mae": round(float(np.mean(baseline_errors)), 4),
    }
