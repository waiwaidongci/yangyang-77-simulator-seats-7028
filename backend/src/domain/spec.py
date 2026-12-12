TITLE = "岬训船务·拖轮模拟训练席位周预测"
SUMMARY = "按训练中心预测拖轮模拟课每日席位需求，向排课组交接正常课表、备班和加开建议。"
ALG = "阻尼趋势 Holt–Winters 加法平滑与按周滚动回测"

FIELDS = {
    "day": "text",
    "training_center": "text",
    "scheduled_seats": "count",
    "actual_requests": "?count",
    "request_unit": "?text",
    "seat_unit": "?text",
    "group_size": "?count",
    "request_group_size": "?count",
    "seat_group_size": "?count",
}
SETTINGS = {
    "level_weight": (0.45, 0.05, 0.95),
    "trend_weight": (0.23, 0.01, 0.9),
    "season_weight": (0.30, 0.05, 0.95),
    "damping": (0.91, 0.60, 0.999),
    "standby_ratio": (0.80, 0.5, 0.99),
}
REQUIRED_GROUPS = ("reference", "candidate")
ACTIONS = ("normal_timetable", "standby_instructor", "extra_briefing")
