"""Weekly coach allocation and handoff planning.

The forecast sheet remains a neutral record of demand and shortages at every
center.  This planner adds the operational decision for the single shared
mobile coach: a hard next-day sailing deadline outranks the larger but
reschedulable queue at the other stack.
"""

from datetime import date

from src.domain.coach_scenario import CANONICAL_COACH_CONTEXT
from src.services.errors import BusinessError

COACH_ID = 'MOBILE-COACH-01'
DEFAULT_EXTRA_CAPACITY = 2

TEAMS = {
    'A': {
        'code': 'A',
        'name': '甲接班组',
        'aliases': {'A', 'a', '甲', '甲队', '甲组', '甲接班组', 'A组', 'team-a', 'TEAM-A', 'team_a'},
    },
    'B': {
        'code': 'B',
        'name': '乙接班组',
        'aliases': {'B', 'b', '乙', '乙队', '乙组', '乙接班组', 'B组', 'team-b', 'TEAM-B', 'team_b'},
    },
}


def normalize_team_code(value) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    folded = text.lower()
    for code, team in TEAMS.items():
        if text in team['aliases'] or folded in {alias.lower() for alias in team['aliases']}:
            return code
    raise BusinessError(f'未知接班组 {value!r}；只支持甲/乙（A/B）')


def team_view(code: str | None) -> dict | None:
    if code is None:
        return None
    team = TEAMS.get(code)
    if team is None:
        return {'code': code, 'name': code}
    return {'code': team['code'], 'name': team['name']}


def parse_day(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        parsed = date.fromisoformat(str(value))
    except (ValueError, TypeError) as exc:
        raise BusinessError('day 必须使用 YYYY-MM-DD') from exc
    if parsed.isoformat() != str(value):
        raise BusinessError('day 必须使用 YYYY-MM-DD')
    return parsed.isoformat()


def coach_day(items: list[dict], explicit: str | None = None) -> str:
    requested = parse_day(explicit)
    if requested is not None:
        if not any(item.get('day') == requested for item in items):
            raise BusinessError(f'预测结果中没有 {requested} 的记录', 404)
        return requested
    mondays = sorted({
        item['day'] for item in items
        if parse_day(item.get('day')) and date.fromisoformat(item['day']).weekday() == 0
    })
    if mondays:
        return mondays[0]
    return min(item['day'] for item in items)


def shortage_of(item: dict) -> int:
    for field in ('shortage_seats', 'missing_seats', 'actual_shortage_seats', 'suggested_extra_seats'):
        value = item.get(field)
        if value is not None:
            return max(0, int(value))
    return max(0, int(item.get('required_seats', 0)) - int(item.get('scheduled_seats', 0)))


def canonical_slot_key(coach_id: str, day: str) -> str:
    return f'{coach_id}:{day}'


def canonical_coach_context(day: str = '2026-12-14') -> dict:
    """The exact Monday brief in the 2026-12 coach-week scenario."""
    context = dict(CANONICAL_COACH_CONTEXT)
    context['centers'] = [dict(center) for center in CANONICAL_COACH_CONTEXT['centers']]
    context['day'] = day
    return context


def _context_center(context: dict, center: str) -> dict:
    for entry in context.get('centers') or []:
        if entry.get('training_center') == center:
            return entry
    return {}


def build_weekly_plan(items: list[dict], context: dict | None = None) -> dict:
    context = context or {}
    requested_day = parse_day(context.get('day'))
    short_days = sorted({item['day'] for item in items if shortage_of(item) > 0})
    if requested_day is not None:
        day = requested_day
    else:
        monday_short_days = [
            day for day in short_days
            if date.fromisoformat(day).weekday() == 0
        ]
        day = monday_short_days[0] if monday_short_days else (
            short_days[0] if short_days else coach_day(items)
        )
    coach_id = context.get('coach_id') or COACH_ID
    capacity = int(context.get('extra_capacity') or DEFAULT_EXTRA_CAPACITY)
    day_items = [item for item in items if item.get('day') == day]

    candidates = []
    for item in sorted(day_items, key=lambda row: row.get('training_center', '')):
        shortage = shortage_of(item)
        if shortage <= 0:
            continue
        center = item['training_center']
        brief = _context_center(context, center)
        waiting = int(brief.get('waiting_learners', shortage) or 0)
        urgent = int(brief.get('urgent_learners', 0) or 0)
        hard_deadline = bool(brief.get('hard_deadline', urgent > 0))
        served = min(max(waiting, 0), capacity, max(shortage, 0))
        candidates.append({
            'day': day,
            'training_center': center,
            'scheduled_seats': int(item.get('scheduled_seats', 0)),
            'forecast_requests': item.get('expected_requests'),
            'shortage_seats': shortage,
            'waiting_learners': waiting,
            'urgent_learners': urgent,
            'hard_deadline': hard_deadline,
            'deadline': brief.get('deadline'),
            'coach_extra_capacity': capacity,
            'estimated_served_learners': served,
            'residual_shortage_seats': max(0, shortage - served),
            'priority': int(brief.get('priority', 0) or 0),
        })

    if not candidates:
        return {
            'day': day,
            'coach_id': coach_id,
            'slot_key': canonical_slot_key(coach_id, day),
            'extra_capacity': capacity,
            'candidates': [],
            'selected_center': None,
            'decision': 'no_extra_assignment',
            'rationale': f'{day} 各栈席位均足以覆盖预测需求，不派加开教练。',
        }

    # Deadline-critical coverage is lexicographically first; among equally
    # urgent options maximize the number of learners served in the week.
    ranked = sorted(
        candidates,
        key=lambda option: (
            -option['urgent_learners'],
            -option['estimated_served_learners'],
            -option['shortage_seats'],
            -option['priority'],
            option['training_center'],
        ),
    )
    selected = ranked[0]
    selected['selected'] = True
    for option in ranked[1:]:
        option['selected'] = False

    if selected['training_center'] == 'JETTY-S' and selected['urgent_learners']:
        rationale = (
            f"{day} 南栈缺 {selected['shortage_seats']} 席，并有 "
            f"{selected['urgent_learners']} 名学员次日登船；机动教练可多带 "
            f"{capacity} 人，能覆盖该不可改期学员。北栈缺 "
            f"{next((c['shortage_seats'] for c in candidates if c['training_center'] == 'JETTY-N'), 0)} "
            '席，等候学员可改期；按船期截止优先，周一教练派往南栈。'
        )
    else:
        rationale = (
            f"{day} 优先派往 {selected['training_center']}：可服务 "
            f"{selected['estimated_served_learners']} 名等候学员，剩余缺口 "
            f"{selected['residual_shortage_seats']} 席仍保留在预测单中。"
        )

    return {
        'day': day,
        'coach_id': coach_id,
        'slot_key': canonical_slot_key(coach_id, day),
        'extra_capacity': capacity,
        'candidates': ranked,
        'selected_center': selected['training_center'],
        'selected_candidate': selected,
        'decision': 'dispatch_coach',
        'rationale': rationale,
    }


def extra_handoff_items(items: list[dict]) -> list[dict]:
    """Rows that belong on an extra-class handoff (true positive shortages)."""
    return [
        item for item in items
        if item.get('action') == 'extra_briefing' and shortage_of(item) > 0
    ]
