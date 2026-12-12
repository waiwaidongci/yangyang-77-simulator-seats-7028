"""Canonical 2026-12-14 coach-week data from the task brief.

The two centers each have 2,380 consecutive historical days.  Registrations
repeat by weekday as Monday..Sunday = 20, 25, 26, 26, 31, 19, 17.  The next
week starts on Monday 2026-12-14; all days except Monday reserve the weekly
count, while Monday has 18 seats at JETTY-N and 19 at JETTY-S.
"""

from datetime import date, timedelta

WEEKLY_REGISTRATIONS = (20, 25, 26, 26, 31, 19, 17)
HISTORY_DAYS = 2380
NEXT_MONDAY = date(2026, 12, 14)
HISTORY_START = NEXT_MONDAY - timedelta(days=HISTORY_DAYS)
CENTERS = ('JETTY-N', 'JETTY-S')
MONDAY_SEATS = {'JETTY-N': 18, 'JETTY-S': 19}
COACH_ID = 'MOBILE-COACH-01'
COACH_EXTRA_CAPACITY = 2

CANONICAL_COACH_CONTEXT = {
    'day': NEXT_MONDAY.isoformat(),
    'coach_id': COACH_ID,
    'extra_capacity': COACH_EXTRA_CAPACITY,
    'centers': [
        {
            'training_center': 'JETTY-N',
            'waiting_learners': 2,
            'urgent_learners': 0,
            'hard_deadline': False,
            'deadline': '两名学员均可改期',
            'priority': 1,
        },
        {
            'training_center': 'JETTY-S',
            'waiting_learners': 1,
            'urgent_learners': 1,
            'hard_deadline': True,
            'deadline': '次日登船，错过需等下次靠港',
            'priority': 100,
        },
    ],
}


def coach_week_rows() -> list[dict]:
    rows = []
    for center in CENTERS:
        for offset in range(HISTORY_DAYS):
            day = HISTORY_START + timedelta(days=offset)
            demand = WEEKLY_REGISTRATIONS[day.weekday()]
            rows.append({
                'key': f'{center}-H-{offset:04d}',
                'group': 'reference',
                'values': {
                    'day': day.isoformat(),
                    'training_center': center,
                    'scheduled_seats': demand,
                    'actual_requests': demand,
                },
            })
        seats = [MONDAY_SEATS[center]] + list(WEEKLY_REGISTRATIONS[1:])
        for offset, seats_for_day in enumerate(seats):
            day = NEXT_MONDAY + timedelta(days=offset)
            rows.append({
                'key': f'{center}-C-{offset}',
                'group': 'candidate',
                'values': {
                    'day': day.isoformat(),
                    'training_center': center,
                    'scheduled_seats': seats_for_day,
                },
            })
    return rows
