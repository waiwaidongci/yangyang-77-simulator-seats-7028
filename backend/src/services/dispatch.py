import copy
import secrets

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.domain.dispatch import (
    build_weekly_plan,
    canonical_slot_key,
    normalize_team_code,
    team_view,
)
from src.models.base import Session as DbSession
from src.models.dispatch import DispatchOrder
from src.models.releases import Release
from src.models.reviews import Review
from src.models.runs import Run
from src.services.audit import record
from src.services.errors import BusinessError
from src.utils.content import canonical_json, digest


def order_view(order: DispatchOrder) -> dict:
    return {
        'id': order.id,
        'order_no': order.order_no,
        'slot_key': order.slot_key,
        'coach_id': order.coach_id,
        'day': order.day,
        'training_center': order.training_center,
        'team': team_view(order.team_code),
        'team_code': order.team_code,
        'team_name': order.team_name,
        'run_id': order.run_id,
        'release_id': order.release_id,
        'item_key': order.item_key,
        'idempotency_key': order.idempotency_key,
        'request_hash': order.request_hash,
        'status': order.status,
        'shortage_seats': order.shortage_seats,
        'extra_capacity': order.extra_capacity,
        'plan': order.plan,
        'context': order.context,
        'created_at': order.created_at,
    }


def _approved_run(db, run_id: int) -> Run:
    run = db.get(Run, run_id)
    if run is None:
        raise BusinessError('计算单不存在', 404)
    if run.status != 'succeeded' or not run.result or not run.result.get('items'):
        raise BusinessError('预测单尚未计算完成，不能办理派班', 409)
    approved = db.scalar(
        select(Review.id).where(Review.run_id == run_id, Review.decision == 'approved')
    )
    if approved is None:
        raise BusinessError('预测单尚未通过主管复核', 409)
    return run


def _context_dict(context) -> dict:
    if context is None:
        return {}
    if hasattr(context, 'model_dump'):
        return context.model_dump(exclude_none=True)
    return dict(context)


def _resolve_choice(plan: dict, requested_center: str | None) -> dict:
    candidates = plan.get('candidates') or []
    if not candidates:
        raise BusinessError(plan.get('rationale') or '当天没有需要加开的席位', 409)
    if requested_center is None:
        return plan['selected_candidate']
    for candidate in candidates:
        if candidate['training_center'] == requested_center:
            return candidate
    available = ', '.join(c['training_center'] for c in candidates)
    raise BusinessError(f'{requested_center} 在 {plan["day"]} 没有可派的加开缺口；可选：{available}', 422)


def _find_idempotent(db, team_code: str, key: str) -> DispatchOrder | None:
    return db.scalar(
        select(DispatchOrder).where(
            DispatchOrder.team_code == team_code,
            DispatchOrder.idempotency_key == key,
        )
    )


def _find_slot(db, slot_key: str) -> DispatchOrder | None:
    return db.scalar(select(DispatchOrder).where(DispatchOrder.slot_key == slot_key))


def claim_dispatch(
    db,
    *,
    run_id: int,
    team_code: str,
    idempotency_key: str | None = None,
    day: str | None = None,
    training_center: str | None = None,
    coach_id: str | None = None,
    extra_capacity: int | None = None,
    context=None,
    actor: str = 'team',
    release_id: int | None = None,
) -> tuple[DispatchOrder, bool]:
    team_code = normalize_team_code(team_code)
    if team_code is None:
        raise BusinessError('必须提供接班组 team_code（A=甲，B=乙）', 422)
    team = team_view(team_code)

    run = _approved_run(db, run_id)
    context_dict = _context_dict(context)
    if day:
        context_dict['day'] = day
    if coach_id:
        context_dict['coach_id'] = coach_id
    if extra_capacity is not None:
        context_dict['extra_capacity'] = extra_capacity

    plan = build_weekly_plan(run.result['items'], context_dict)
    chosen = _resolve_choice(plan, training_center)
    dispatch_day = chosen['day']
    center = chosen['training_center']
    coach_id = plan['coach_id']
    capacity = int(chosen.get('coach_extra_capacity') or plan.get('extra_capacity') or 2)
    slot_key = canonical_slot_key(coach_id, dispatch_day)

    if release_id is None:
        release = db.scalar(select(Release).where(Release.run_id == run_id))
        release_id = release.id if release is not None else None

    request_material = canonical_json({
        'run_id': run_id,
        'team_code': team_code,
        'slot_key': slot_key,
        'training_center': center,
        'capacity': capacity,
        'context': context_dict,
    })
    request_hash = digest(request_material)
    key = idempotency_key or f'auto-{request_hash[:32]}'

    existing = _find_idempotent(db, team_code, key)
    if existing is not None:
        if existing.request_hash != request_hash:
            raise BusinessError('同一幂等键对应的派班请求内容不一致', 409)
        record(db, actor, 'dispatch.idempotent_replay', existing.id)
        return existing, False

    slot_owner = _find_slot(db, slot_key)
    if slot_owner is not None:
        raise BusinessError(
            f'{dispatch_day} 的机动教练派班已由 {slot_owner.team_name} 领走，派往 {slot_owner.training_center}',
            409,
            {'existing_order': order_view(slot_owner)},
        )

    order_no = f'DP-{dispatch_day.replace("-", "")}-{center.split("-")[-1]}-{secrets.token_hex(4).upper()}'
    order = DispatchOrder(
        order_no=order_no,
        slot_key=slot_key,
        coach_id=coach_id,
        day=dispatch_day,
        training_center=center,
        run_id=run_id,
        release_id=release_id,
        item_key=next(
            (item['key'] for item in run.result['items']
             if item.get('day') == dispatch_day and item.get('training_center') == center),
            None,
        ),
        team_code=team_code,
        team_name=team['name'],
        idempotency_key=key,
        request_hash=request_hash,
        status='dispatched',
        shortage_seats=int(chosen['shortage_seats']),
        extra_capacity=capacity,
        plan=copy.deepcopy(plan),
        context=copy.deepcopy(context_dict or None),
    )
    db.add(order)
    try:
        db.flush()
    except IntegrityError as exc:
        # Concurrent A/B claims race to the unique coach/day slot or the
        # team-scoped idempotency key.  The failed request transaction is
        # discarded; resolve the committed winner through a fresh session so
        # the caller receives the original order owner instead of a 500.
        db.rollback()
        with DbSession() as query_db:
            idem_owner = _find_idempotent(query_db, team_code, key)
            if idem_owner is not None:
                record(query_db, actor, 'dispatch.idempotent_replay', idem_owner.id)
                query_db.commit()
                return idem_owner, False
            slot_owner = _find_slot(query_db, slot_key)
            if slot_owner is not None:
                existing_view = order_view(slot_owner)
                raise BusinessError(
                    f'{dispatch_day} 的机动教练派班已由 {slot_owner.team_name} 领走，派往 {slot_owner.training_center}',
                    409,
                    {'existing_order': existing_view},
                ) from exc
        raise BusinessError('派班并发冲突，请重试', 409) from exc

    record(db, actor, 'dispatch.claimed', order.id)
    return order, True


def list_orders(db, *, day: str | None = None, run_id: int | None = None,
                team_code: str | None = None) -> list[DispatchOrder]:
    query = select(DispatchOrder).order_by(DispatchOrder.id.desc())
    if day:
        query = query.where(DispatchOrder.day == day)
    if run_id:
        query = query.where(DispatchOrder.run_id == run_id)
    if team_code:
        normalized = normalize_team_code(team_code)
        query = query.where(DispatchOrder.team_code == normalized)
    return list(db.scalars(query.limit(200)))


def get_order(db, order_no: str) -> DispatchOrder:
    order = db.scalar(select(DispatchOrder).where(DispatchOrder.order_no == order_no))
    if order is None:
        raise BusinessError('派班单不存在', 404)
    return order


def get_for_run(db, run_id: int) -> DispatchOrder | None:
    return db.scalar(
        select(DispatchOrder).where(DispatchOrder.run_id == run_id).order_by(DispatchOrder.id.desc())
    )


def get_idempotent_order(db, team_code: str, key: str) -> DispatchOrder | None:
    return _find_idempotent(db, normalize_team_code(team_code), key)


def get_for_release(db, release_id: int) -> DispatchOrder | None:
    return db.scalar(
        select(DispatchOrder).where(DispatchOrder.release_id == release_id).order_by(DispatchOrder.id.desc())
    )
