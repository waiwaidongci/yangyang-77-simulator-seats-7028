from dataclasses import dataclass

import numpy as np

SEASON_LENGTH = 7


@dataclass
class SmoothingState:
    level: float
    trend: float
    seasonal: np.ndarray
    observations: int


def initialize(values):
    days = np.arange(2 * SEASON_LENGTH, dtype=float)
    first_weeks = values[:days.size].reshape(2, SEASON_LENGTH)
    first_center, second_center = first_weeks.mean(axis=1)
    trend = (second_center - first_center) / SEASON_LENGTH
    central_day = SEASON_LENGTH + (SEASON_LENGTH - 1) / 2
    base_rate = second_center + trend * (days - central_day)
    seasonal = (values[:days.size] - base_rate).reshape(2, SEASON_LENGTH).mean(axis=0)
    return SmoothingState(float(base_rate[-1]), float(trend), seasonal, days.size)


def fit(observed, alpha, beta, gamma, damping):
    values = np.asarray(observed, dtype=float)
    if values.size < 2 * SEASON_LENGTH:
        raise ValueError("Holt–Winters initialization requires two complete weeks")
    if not np.all(np.isfinite(values)):
        raise ValueError("seat requests must be finite")
    state = initialize(values)
    for offset, value in enumerate(values[state.observations:], state.observations):
        phase = offset % SEASON_LENGTH
        seasonal = state.seasonal[phase]
        projected_level = state.level + damping * state.trend
        level = alpha * (value - seasonal) + (1 - alpha) * projected_level
        trend = beta * (level - state.level) + (1 - beta) * damping * state.trend
        state.seasonal[phase] = gamma * (value - level) + (1 - gamma) * seasonal
        state.level, state.trend = level, trend
    state.observations = values.size
    return state


def predict(state, periods, damping):
    offsets = np.arange(periods)
    trend_projection = state.trend * np.cumsum(damping ** (offsets + 1))
    seasonal = state.seasonal[(state.observations + offsets) % SEASON_LENGTH]
    prediction = state.level + trend_projection + seasonal
    if not np.all(np.isfinite(prediction)):
        raise ValueError("seat forecast exceeded a finite numeric range")
    return np.maximum(0.0, prediction)
