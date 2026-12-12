"""Normalization for classes reported by group rather than by individual.

The prediction and seat-planning domain always works in person-equivalent
counts.  A group report is multiplied by the number of people represented by
one reported group; seat reports use the same conversion when the seat count
is also expressed in group units.
"""

from src.services.errors import BusinessError

PERSON = 'person'
GROUP = 'group'
UNITS = (PERSON, GROUP)

_GROUP_SIZE_ALIASES = (
    'group_size', 'people_per_group', 'persons_per_group', 'people_per_class',
    'group_capacity', 'size_per_group', 'members_per_group',
)
_REQUEST_SIZE_ALIASES = (
    'request_group_size', 'registration_group_size', 'request_people_per_group',
)
_SEAT_SIZE_ALIASES = (
    'seat_group_size', 'seats_per_group', 'seat_people_per_group',
)
_REQUEST_UNIT_ALIASES = (
    'request_unit', 'request_count_unit', 'registration_unit',
    'actual_requests_unit',
)
_SEAT_UNIT_ALIASES = (
    'seat_unit', 'seat_count_unit', 'scheduled_seats_unit', 'scheduled_seat_unit',
    'seat_report_unit',
)


def _alias_map(values: dict, canonical: str, aliases: tuple[str, ...]) -> None:
    if canonical in values and values[canonical] is not None:
        return
    for alias in aliases:
        if alias in values and values[alias] is not None:
            values[canonical] = values.pop(alias)
            return
    for alias in aliases:
        values.pop(alias, None)


def prepare_unit_fields(values: dict) -> dict:
    """Move supported external spellings onto the canonical field names."""
    result = dict(values)
    _alias_map(result, 'group_size', _GROUP_SIZE_ALIASES)
    _alias_map(result, 'request_group_size', _REQUEST_SIZE_ALIASES)
    _alias_map(result, 'seat_group_size', _SEAT_SIZE_ALIASES)
    _alias_map(result, 'request_unit', _REQUEST_UNIT_ALIASES)
    _alias_map(result, 'seat_unit', _SEAT_UNIT_ALIASES)
    return result


def _unit(value, key: str) -> str:
    if value is None:
        return PERSON
    if not isinstance(value, str):
        raise BusinessError(f'{key} 的计数单位必须是 person 或 group')
    normalized = value.strip().lower()
    if normalized in ('person', 'people', 'individual', '人', '每人'):
        return PERSON
    if normalized in ('group', 'groups', 'team', '组', '每组'):
        return GROUP
    raise BusinessError(f'{key} 只支持 person/group，收到 {value!r}')


def _factor(values: dict, unit_field: str, size_fields: tuple[str, ...], key: str) -> int:
    unit = _unit(values.get(unit_field), unit_field)
    if unit == PERSON:
        return 1
    raw_size = next((values[name] for name in size_fields if values.get(name) is not None), None)
    if raw_size is None:
        raise BusinessError(f'{key}: 按组报数时必须提供每组人数 group_size')
    if isinstance(raw_size, bool) or not isinstance(raw_size, (int, float)):
        raise BusinessError(f'{key}: group_size 必须是正整数')
    if int(raw_size) != raw_size or raw_size <= 0:
        raise BusinessError(f'{key}: group_size 必须是正整数')
    size = int(raw_size)
    if size > 100_000:
        raise BusinessError(f'{key}: group_size 超出允许范围')
    return size


def normalize_count_units(values: dict, key: str) -> dict:
    """Return person-equivalent request and seat counts plus conversion audit."""
    result = dict(values)
    request_factor = _factor(
        result, 'request_unit',
        ('request_group_size', 'group_size'), f'{key}.actual_requests',
    )
    seat_factor = _factor(
        result, 'seat_unit',
        ('seat_group_size', 'group_size'), f'{key}.scheduled_seats',
    )

    actual = result.get('actual_requests')
    seats = result.get('scheduled_seats')
    if actual is not None:
        result['actual_requests'] = int(actual) * request_factor
    if seats is not None:
        result['scheduled_seats'] = int(seats) * seat_factor

    # Keep ordinary person-seat snapshots byte-for-byte compatible with the
    # original import contract; attach conversion audit only for unit reports.
    if result.get('request_unit') is not None or result.get('seat_unit') is not None:
        result['unit_conversion'] = {
            'request_unit': _unit(result.get('request_unit'), 'request_unit'),
            'seat_unit': _unit(result.get('seat_unit'), 'seat_unit'),
            'request_factor': request_factor,
            'seat_factor': seat_factor,
            'person_equivalent': True,
        }
    return result
