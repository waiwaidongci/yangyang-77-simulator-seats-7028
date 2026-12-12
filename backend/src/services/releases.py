from sqlalchemy import select

from src.constants.enums import Decision
from src.domain.dispatch import normalize_team_code, shortage_of
from src.domain.spec import ACTIONS
from src.models.releases import Release
from src.models.reviews import Review
from src.models.runs import Run
from src.services import dispatch as dispatch_service
from src.services.audit import record
from src.services.errors import BusinessError


def publish(db, run_id, body, actor):
    run = db.get(Run, run_id, with_for_update=True)
    if run is None:
        raise BusinessError('计算单不存在', 404)
    if not db.scalar(select(Review.id).where(Review.run_id == run_id, Review.decision == Decision.APPROVED)):
        raise BusinessError('请先通过复核', 409)
    if set(body.actions) - set(ACTIONS):
        raise BusinessError('包含未声明的交接动作')
    actions = sorted(body.actions)
    if actions and not any(item['action'] in actions for item in run.result['items']):
        raise BusinessError('计算结果中没有选中的交接动作')
    existing = db.scalar(select(Release).where(Release.run_id == run_id))
    if existing:
        if (existing.recipient, existing.actions, existing.by) == (body.recipient, actions, actor):
            return existing
        raise BusinessError('计算单已有交接记录', 409)
    release = Release(run_id=run_id, recipient=body.recipient, by=actor, actions=actions)
    db.add(release)
    db.flush()
    record(db, actor, 'release.published', release.id)

    # A release addressed to one of the two named receiving teams also enters
    # the global coach-slot race.  The unique slot constraint is the final
    # guard so two simultaneous handovers can never dispatch one coach to two
    # stacks.
    selected = [
        item for item in run.result['items']
        if not actions or item['action'] in actions
    ]
    has_extra = any(item['action'] == 'extra_briefing' and shortage_of(item) > 0 for item in selected)
    team_code = None
    if has_extra:
        try:
            team_code = normalize_team_code(body.team_code or body.recipient)
        except BusinessError:
            team_code = None
    if team_code is not None:
        dispatch_service.claim_dispatch(
            db,
            run_id=run_id,
            team_code=team_code,
            idempotency_key=body.idempotency_key,
            training_center=body.target_center,
            context=body.dispatch_context,
            actor=actor,
            release_id=release.id,
        )
    return release


def lookup(db, run_id):
    item = db.scalar(select(Release).where(Release.run_id == run_id))
    if item is None:
        raise BusinessError('该计算单尚未交接', 404)
    return item
