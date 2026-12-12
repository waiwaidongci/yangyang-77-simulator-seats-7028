"""Regression tests for the 2380-day coach-week scenario and handoff race."""

import csv
import io
import os
import time
from datetime import date, timedelta

os.environ.setdefault('JWT_SECRET', 'pytest-secret')
os.environ.setdefault('DATABASE_URL', 'sqlite:////tmp/pytest-coach-week.db')
os.environ.setdefault('REDIS_URL', 'redis://127.0.0.1:6379/0')
os.environ.setdefault('SEED_DEMO', 'false')
try:
    os.remove('/tmp/pytest-coach-week.db')
except FileNotFoundError:
    pass

import pytest
from fastapi.testclient import TestClient

from src.constants.enums import Role
from src.domain.analysis import compute
from src.domain.dispatch import build_weekly_plan, canonical_coach_context
from src.main import app
from src.models.base import Session
from src.schemas.requests import Observation
from src.services.auth import current_user
from src.services.runs import execute_next
from src.services.validation import checked_rows

WEEKLY = [20, 25, 26, 26, 31, 19, 17]
NEXT_MONDAY = date(2026, 12, 14)
HISTORY_START = NEXT_MONDAY - timedelta(days=2380)

TEST_USER = {'sub': 'analyst@demo.local', 'role': Role.ANALYST}


def override_current_user():
    return dict(TEST_USER)


def coach_rows():
    rows = []
    for center, monday_seats in (('JETTY-N', 18), ('JETTY-S', 19)):
        for i in range(2380):
            day = HISTORY_START + timedelta(days=i)
            demand = WEEKLY[day.weekday()]
            rows.append({
                'key': f'{center}-H-{i:04d}',
                'group': 'reference',
                'values': {
                    'day': day.isoformat(),
                    'training_center': center,
                    'scheduled_seats': demand,
                    'actual_requests': demand,
                },
            })
        seats = [monday_seats] + WEEKLY[1:]
        for j, seats_j in enumerate(seats):
            day = NEXT_MONDAY + timedelta(days=j)
            rows.append({
                'key': f'{center}-C-{j}',
                'group': 'candidate',
                'values': {
                    'day': day.isoformat(),
                    'training_center': center,
                    'scheduled_seats': seats_j,
                },
            })
    return rows


def parse_csv(text):
    return list(csv.DictReader(io.StringIO(text)))


def test_2380_day_exact_week_has_only_monday_shortages_and_no_sunday_phantom():
    started = time.perf_counter()
    result = compute(coach_rows(), {})
    elapsed = time.perf_counter() - started
    assert elapsed < 2.0

    items = {item['key']: item for item in result['items']}
    n_monday = items['JETTY-N-C-0']
    s_monday = items['JETTY-S-C-0']
    n_sunday = items['JETTY-N-C-6']
    s_sunday = items['JETTY-S-C-6']

    assert n_monday['action'] == 'extra_briefing'
    assert n_monday['expected_requests'] == 20.0
    assert n_monday['shortage_seats'] == 2
    assert n_monday['actual_shortage_seats'] == 2
    assert s_monday['action'] == 'extra_briefing'
    assert s_monday['expected_requests'] == 20.0
    assert s_monday['shortage_seats'] == 1

    for sunday in (n_sunday, s_sunday):
        assert sunday['day'] == '2026-12-20'
        assert sunday['expected_requests'] == 17.0
        assert sunday['scheduled_seats'] == 17
        assert sunday['action'] == 'standby_instructor'
        assert sunday['shortage_seats'] == 0
        assert sunday['suggested_extra_seats'] == 0

    assert result['metrics']['action_counts'] == {'extra_briefing': 2, 'standby_instructor': 12}
    assert result['metrics']['centers']['JETTY-N']['mae'] == 0.0
    assert result['metrics']['centers']['JETTY-S']['mae'] == 0.0


def test_group_reports_convert_both_registrations_and_seats():
    rows = checked_rows([Observation(key='group-class', group='reference', values={
        'day': '2026-12-14',
        'training_center': 'JETTY-N',
        'scheduled_seats': 1,
        'seat_unit': 'group',
        'group_size': 4,
        'actual_requests': 1,
        'request_unit': 'group',
    })])
    values = rows[0]['values']
    assert values['actual_requests'] == 4
    assert values['scheduled_seats'] == 4
    assert values['unit_conversion']['request_factor'] == 4
    assert values['unit_conversion']['seat_factor'] == 4

    mixed = checked_rows([Observation(key='mixed-class', group='reference', values={
        'day': '2026-12-15',
        'training_center': 'JETTY-S',
        'scheduled_seats': 2,
        'seat_unit': '组',
        'seat_group_size': 3,
        'actual_requests': 5,
    })])[0]['values']
    assert mixed['scheduled_seats'] == 6
    assert mixed['actual_requests'] == 5

    ordinary = checked_rows([Observation(key='ordinary-class', group='reference', values={
        'day': '2026-12-15',
        'training_center': 'JETTY-S',
        'scheduled_seats': 17,
        'actual_requests': 17,
    })])[0]['values']
    assert ordinary['scheduled_seats'] == 17
    assert ordinary['actual_requests'] == 17
    assert 'unit_conversion' not in ordinary


def test_planner_selects_urgent_south_despite_larger_north_queue():
    items = [
        {'day': '2026-12-14', 'training_center': 'JETTY-N', 'expected_requests': 20.0,
         'scheduled_seats': 18, 'shortage_seats': 2, 'action': 'extra_briefing'},
        {'day': '2026-12-14', 'training_center': 'JETTY-S', 'expected_requests': 20.0,
         'scheduled_seats': 19, 'shortage_seats': 1, 'action': 'extra_briefing'},
        {'day': '2026-12-20', 'training_center': 'JETTY-N', 'expected_requests': 17.0,
         'scheduled_seats': 17, 'shortage_seats': 0, 'action': 'standby_instructor'},
    ]
    plan = build_weekly_plan(items, canonical_coach_context())
    assert plan['selected_center'] == 'JETTY-S'
    assert plan['selected_candidate']['urgent_learners'] == 1
    assert plan['selected_candidate']['estimated_served_learners'] == 1
    assert '船' in plan['rationale']


@pytest.fixture(scope='module')
def client():
    app.dependency_overrides[current_user] = override_current_user
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def as_user(email, role):
    TEST_USER['sub'] = email
    TEST_USER['role'] = role


def process_one_queued_run():
    with Session.begin() as db:
        return execute_next(db)


def test_batch_endpoint_creates_eight_sheets_and_worker_reuses_identical_result(client):
    as_user('analyst@demo.local', Role.ANALYST)
    dataset = client.post('/api/datasets',
                          json={'name': 'pytest 2380 coach week', 'rows': coach_rows()})
    assert dataset.status_code in (200, 201), dataset.text
    dataset_id = dataset.json()['id']

    batch = client.post('/api/runs/batch',
                        json={'dataset_id': dataset_id, 'settings': {}, 'count': 8})
    assert batch.status_code == 202, batch.text
    assert batch.json()['count'] == 8
    run_ids = [item['id'] for item in batch.json()['runs']]

    for _ in range(12):
        if not process_one_queued_run():
            break
    for run_id in run_ids:
        response = client.get(f'/api/runs/{run_id}')
        assert response.status_code == 200
        assert response.json()['status'] == 'succeeded', response.json().get('error')
        assert len(response.json()['result']['items']) == 14


def test_review_team_claim_idempotency_conflict_and_handoff_csv(client):
    as_user('analyst@demo.local', Role.ANALYST)
    dataset = client.post('/api/datasets',
                          json={'name': 'pytest claim workflow', 'rows': coach_rows()})
    dataset_id = dataset.json()['id']

    run_ids = []
    for _ in range(2):
        created = client.post('/api/runs', json={'dataset_id': dataset_id, 'settings': {}})
        assert created.status_code == 202, created.text
        run_ids.append(created.json()['id'])
        assert process_one_queued_run() is True

    as_user('supervisor@demo.local', Role.SUPERVISOR)
    for run_id in run_ids:
        review = client.put(f'/api/runs/{run_id}/review',
                             json={'decision': 'approved', 'note': '主管复核两周周期、缺口和交接口径'})
        assert review.status_code == 200, review.text

    context = canonical_coach_context()
    as_user('team-a@demo.local', Role.TEAM)
    first = client.post('/api/dispatch/claims', json={
        'run_id': run_ids[0],
        'idempotency_key': 'pytest-claim-A-key',
        'context': context,
    })
    assert first.status_code == 201, first.text
    winner = first.json()
    assert winner['training_center'] == 'JETTY-S'
    assert winner['team_code'] == 'A'
    order_no = winner['order_no']

    retry = client.post('/api/dispatch/claims', json={
        'run_id': run_ids[0],
        'idempotency_key': 'pytest-claim-A-key',
        'context': context,
    })
    assert retry.status_code == 200, retry.text
    assert retry.json()['order_no'] == order_no

    lookup = client.get('/api/dispatch/claims/pytest-claim-A-key', params={'team_code': 'A'})
    assert lookup.status_code == 200 and lookup.json()['order_no'] == order_no

    as_user('team-b@demo.local', Role.TEAM)
    second = client.post('/api/dispatch/claims', json={
        'run_id': run_ids[1],
        'idempotency_key': 'pytest-claim-B-key',
        'context': context,
    })
    assert second.status_code == 409, second.text
    assert second.json()['existing_order']['order_no'] == order_no
    assert second.json()['existing_order']['team_code'] == 'A'

    as_user('team-a@demo.local', Role.TEAM)
    handoff = client.get(f'/api/runs/{run_ids[0]}/coach-handoff.csv')
    assert handoff.status_code == 200, handoff.text
    rows = parse_csv(handoff.text)
    assert len(rows) == 2
    assert {row['day'] for row in rows} == {'2026-12-14'}
    south = next(row for row in rows if row['training_center'] == 'JETTY-S')
    north = next(row for row in rows if row['training_center'] == 'JETTY-N')
    assert south['coach_dispatch_target'] == 'JETTY-S'
    assert south['dispatch_status'] == 'assigned'
    assert south['dispatch_order_no'] == order_no
    assert north['dispatch_status'] == 'shortage_recorded_only'
    assert north['shortage_seats'] == '2'

    as_user('analyst@demo.local', Role.ANALYST)
    results = client.get(f'/api/runs/{run_ids[0]}/results.csv')
    assert results.status_code == 200
    result_rows = parse_csv(results.text)
    sunday = [row for row in result_rows if row['day'] == '2026-12-20']
    assert len(sunday) == 2
    assert all(row['action'] == 'standby_instructor' and row['shortage_seats'] == '0' for row in sunday)

    as_user('supervisor@demo.local', Role.SUPERVISOR)
    release = client.put(f'/api/runs/{run_ids[1]}/release', json={
        'recipient': '乙接班组',
        'actions': ['extra_briefing'],
        'team_code': 'B',
        'idempotency_key': 'pytest-release-B-key',
        'dispatch_context': {**context, 'coach_id': 'MOBILE-COACH-PYTEST-RELEASE'},
    })
    assert release.status_code == 200, release.text
    release_order = release.json()['dispatch']
    assert release_order['training_center'] == 'JETTY-S'

    release_retry = client.put(f'/api/runs/{run_ids[1]}/release', json={
        'recipient': '乙接班组',
        'actions': ['extra_briefing'],
        'team_code': 'B',
        'idempotency_key': 'pytest-release-B-key',
        'dispatch_context': {**context, 'coach_id': 'MOBILE-COACH-PYTEST-RELEASE'},
    })
    assert release_retry.status_code == 200, release_retry.text
    assert release_retry.json()['dispatch']['order_no'] == release_order['order_no']

    release_csv = client.get(f'/api/runs/{run_ids[1]}/release.csv')
    assert release_csv.status_code == 200
    assert '2026-12-20' not in release_csv.text
    assert release_order['order_no'] in release_csv.text
    assert 'JETTY-S' in release_csv.text
