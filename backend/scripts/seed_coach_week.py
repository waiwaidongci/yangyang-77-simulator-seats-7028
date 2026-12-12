"""Load the canonical 2,380-day North/South coach-week dataset."""

import json

from src.domain.coach_scenario import coach_week_rows
from src.models.base import Session
from src.schemas.requests import DatasetInput
from src.services.datasets import save


def seed_coach_week():
    sample = DatasetInput(name='2026-12-14 北南栈2380天教练周', rows=coach_week_rows())
    with Session.begin() as db:
        dataset, inserted = save(db, sample, 'seed-coach-week')
        return {'id': dataset.id, 'name': dataset.name, 'sha256': dataset.digest,
                'row_count': len(dataset.rows), 'inserted': inserted}


if __name__ == '__main__':
    print(json.dumps(seed_coach_week(), ensure_ascii=False))
