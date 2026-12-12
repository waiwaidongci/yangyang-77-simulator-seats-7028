from fastapi import APIRouter, Depends, Header, Response

from src.constants.enums import Role, RunStatus
from src.domain.dispatch import (
    build_weekly_plan,
    canonical_coach_context,
    extra_handoff_items,
    normalize_team_code,
)
from src.models.base import Session
from src.schemas.requests import DispatchClaimInput
from src.services import dispatch, runs
from src.services.auth import TEAM_EMAILS, current_user, roles
from src.services.errors import BusinessError
from src.utils.content import csv_rows

router = APIRouter(prefix='/api', tags=['机动教练派班'])


def _resolve_team(body: DispatchClaimInput, user: dict) -> str:
    code = normalize_team_code(body.team_code or body.team)
    if user['role'] == Role.TEAM:
        email_code = TEAM_EMAILS.get(user['sub'])
        if email_code is None:
            raise BusinessError('当前接班组账号未配置', 403)
        if code is not None and code != email_code:
            raise BusinessError('接班组只能领取本组派班', 403)
        return email_code
    if code is None:
        raise BusinessError('请在 team_code 中指定甲/乙接班组（A/B）', 422)
    return code


def _handoff_csv(run, plan, order) -> str:
    rows = extra_handoff_items(run.result['items'])
    selected_day = plan.get('day')
    selected_center = plan.get('selected_center')
    enriched = []
    for item in rows:
        row = dict(item)
        is_selected = item.get('day') == selected_day and item.get('training_center') == selected_center
        row['coach_dispatch_day'] = selected_day or ''
        row['coach_dispatch_target'] = selected_center or ''
        row['dispatch_status'] = 'assigned' if is_selected else 'shortage_recorded_only'
        row['dispatch_order_no'] = order.order_no if order is not None else ''
        row['dispatch_owner_team'] = order.team_name if order is not None else ''
        row['coach_extra_capacity'] = plan.get('extra_capacity', '')
        row['dispatch_rationale'] = plan.get('rationale', '') if is_selected else ''
        enriched.append(row)
    return csv_rows(enriched)


@router.post('/dispatch/claims', status_code=201)
def claim_dispatch(
    body: DispatchClaimInput,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias='Idempotency-Key'),
    user=Depends(roles(Role.ANALYST, Role.SUPERVISOR, Role.TEAM)),
):
    team_code = _resolve_team(body, user)
    key = body.idempotency_key or idempotency_key
    with Session.begin() as db:
        order, created = dispatch.claim_dispatch(
            db,
            run_id=body.run_id,
            team_code=team_code,
            idempotency_key=key,
            day=body.day,
            training_center=body.training_center,
            coach_id=body.coach_id,
            extra_capacity=body.extra_capacity,
            context=body.context,
            actor=user['sub'],
        )
        view = dispatch.order_view(order)
    response.status_code = 201 if created else 200
    return view


@router.get('/dispatch/orders')
def list_orders(day: str | None = None, run_id: int | None = None,
                 team_code: str | None = None, _user=Depends(current_user)):
    with Session() as db:
        return [dispatch.order_view(item) for item in dispatch.list_orders(
            db, day=day, run_id=run_id, team_code=team_code)]


@router.get('/dispatch/orders/{order_no}')
def get_order(order_no: str, _user=Depends(current_user)):
    with Session() as db:
        return dispatch.order_view(dispatch.get_order(db, order_no))


@router.get('/dispatch/claims/{idempotency_key}')
def get_idempotent_claim(idempotency_key: str, team_code: str, _user=Depends(current_user)):
    with Session() as db:
        order = dispatch.get_idempotent_order(db, team_code, idempotency_key)
        if order is None:
            raise BusinessError('未找到该幂等键对应的派班单', 404)
        return dispatch.order_view(order)


@router.get('/runs/{run_id}/dispatch')
def run_dispatch(run_id: int, user=Depends(current_user)):
    with Session() as db:
        runs.get_visible(db, run_id, user['role'])
        order = dispatch.get_for_run(db, run_id)
        return None if order is None else dispatch.order_view(order)


@router.get('/runs/{run_id}/weekly-plan')
def weekly_plan(run_id: int, canonical: bool = False, user=Depends(current_user)):
    with Session() as db:
        run, _review = runs.get_visible(db, run_id, user['role'])
        if run.status != RunStatus.SUCCEEDED:
            raise BusinessError('预测单尚未计算完成', 409)
        order = dispatch.get_for_run(db, run_id)
        if order is not None and order.plan:
            return order.plan
        context = canonical_coach_context() if canonical else None
        return build_weekly_plan(run.result['items'], context)


@router.get('/runs/{run_id}/coach-handoff.csv')
def coach_handoff_csv(run_id: int, canonical: bool = False, user=Depends(current_user)):
    with Session() as db:
        run, _review = runs.get_visible(db, run_id, user['role'])
        if run.status != RunStatus.SUCCEEDED:
            raise BusinessError('预测单尚无可下载交接内容', 409)
        order = dispatch.get_for_run(db, run_id)
        if order is not None and order.plan:
            plan = order.plan
        else:
            context = canonical_coach_context() if canonical else None
            plan = build_weekly_plan(run.result['items'], context)
        content = _handoff_csv(run, plan, order)
        return Response(
            content,
            media_type='text/csv',
            headers={'Content-Disposition': f'attachment; filename="coach-handoff-run-{run_id}.csv"'},
        )
