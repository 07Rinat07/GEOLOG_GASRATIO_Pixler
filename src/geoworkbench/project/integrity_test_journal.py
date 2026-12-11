from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from geoworkbench.domain.integrity_tests import IntegrityTestObservation
from geoworkbench.domain.models import Well
from geoworkbench.project.integrity_tests import (
    IntegrityTestError,
    load_integrity_tests,
    validate_integrity_tests,
)
from geoworkbench.project.session import ProjectSession


@dataclass(frozen=True, slots=True)
class IntegrityImportResult:
    added: int
    repeated: int


@dataclass(slots=True)
class IntegrityTestJournal:
    session: ProjectSession
    well: Well

    @property
    def observations(self) -> tuple[IntegrityTestObservation, ...]:
        return tuple(self.well.integrity_test_observations)

    def import_csv(self, path: Path) -> IntegrityImportResult:
        self._require_current_well()
        incoming = load_integrity_tests(path)
        self._require_current_well()
        saved = self.observations
        existing = {(row.test_id, row.stage): row for row in saved}
        additions: list[IntegrityTestObservation] = []
        repeated = 0
        for observation in incoming:
            key = (observation.test_id, observation.stage)
            if key not in existing:
                additions.append(observation)
            elif existing[key] == observation:
                repeated += 1
            else:
                raise IntegrityTestError("В журнале уже есть эта стадия испытания с другими данными")
        if additions:
            validate_integrity_tests(saved + tuple(additions))
            self.well.integrity_test_observations.extend(additions)
            self.session.dirty = True
        return IntegrityImportResult(added=len(additions), repeated=repeated)

    def _require_current_well(self) -> None:
        if self.session.current_well is not self.well:
            raise IntegrityTestError("Активная скважина изменилась. Откройте её журнал испытаний")
