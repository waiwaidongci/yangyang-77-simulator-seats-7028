from datetime import datetime

from sqlalchemy import JSON, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, UTC_DATETIME, utc_now


class DispatchOrder(Base):
    """One valid Monday coach assignment; a slot has at most one active order."""

    __tablename__ = 'dispatch_orders'
    __table_args__ = (
        UniqueConstraint('team_code', 'idempotency_key', name='uq_dispatch_team_idem'),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_no: Mapped[str] = mapped_column(String(48), unique=True, index=True)
    slot_key: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    coach_id: Mapped[str] = mapped_column(String(60), index=True)
    day: Mapped[str] = mapped_column(String(10), index=True)
    training_center: Mapped[str] = mapped_column(String(40), index=True)
    run_id: Mapped[int] = mapped_column(ForeignKey('runs.id'), index=True)
    release_id: Mapped[int | None] = mapped_column(ForeignKey('releases.id'), nullable=True, index=True)
    item_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    team_code: Mapped[str] = mapped_column(String(20), index=True)
    team_name: Mapped[str] = mapped_column(String(100))
    idempotency_key: Mapped[str] = mapped_column(String(160))
    request_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default='dispatched', index=True)
    shortage_seats: Mapped[int] = mapped_column(default=0)
    extra_capacity: Mapped[int] = mapped_column(default=2)
    plan: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    context: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTC_DATETIME, default=utc_now)
