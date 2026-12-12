from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.constants.enums import Decision


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Credentials(Input):
    email: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=1, max_length=128)


class Observation(Input):
    key: str = Field(min_length=1, max_length=100)
    group: str = Field(min_length=1, max_length=40)
    values: dict


class DatasetInput(Input):
    name: str = Field(min_length=1, max_length=100)
    rows: list[Observation] = Field(min_length=1, max_length=5000)


class RunInput(Input):
    dataset_id: int = Field(gt=0)
    settings: dict = Field(default_factory=dict)


class BatchRunInput(Input):
    dataset_id: int = Field(gt=0)
    settings: dict = Field(default_factory=dict)
    count: int = Field(default=8, ge=1, le=16)


class ReviewInput(Input):
    decision: Decision
    note: str = Field(min_length=2, max_length=1000)


class ReleaseInput(Input):
    recipient: str = Field(min_length=2, max_length=100)
    actions: list[str] = Field(default_factory=list, max_length=20)
    team_code: str | None = Field(default=None, max_length=40)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=160)
    target_center: str | None = Field(default=None, max_length=40)
    dispatch_context: dict | None = Field(default=None)

    @field_validator('actions')
    @classmethod
    def unique_actions(cls, values):
        if len(set(values)) != len(values):
            raise ValueError('交接动作有重复')
        return values


class DispatchCenterContext(Input):
    training_center: str = Field(min_length=1, max_length=40)
    waiting_learners: int = Field(default=0, ge=0, le=100_000)
    urgent_learners: int = Field(default=0, ge=0, le=100_000)
    hard_deadline: bool = False
    deadline: str | None = Field(default=None, max_length=200)
    priority: int = Field(default=0, ge=0, le=10_000)


class DispatchContextInput(Input):
    day: str | None = Field(default=None, min_length=10, max_length=10)
    coach_id: str | None = Field(default=None, min_length=1, max_length=60)
    extra_capacity: int | None = Field(default=None, ge=1, le=100)
    centers: list[DispatchCenterContext] = Field(default_factory=list, max_length=20)


class DispatchClaimInput(Input):
    run_id: int = Field(gt=0)
    team_code: str | None = Field(default=None, max_length=40)
    team: str | None = Field(default=None, max_length=100)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=160)
    day: str | None = Field(default=None, min_length=10, max_length=10)
    training_center: str | None = Field(default=None, max_length=40)
    coach_id: str = Field(default='MOBILE-COACH-01', min_length=1, max_length=60)
    extra_capacity: int | None = Field(default=None, ge=1, le=100)
    context: DispatchContextInput | None = None
