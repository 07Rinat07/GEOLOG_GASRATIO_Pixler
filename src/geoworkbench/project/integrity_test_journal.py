from __future__ import annotations

from dataclasses import dataclass, fields
from pathlib import Path

from geoworkbench.domain.integrity_tests import IntegrityTestObservation
from geoworkbench.domain.models import Well
from geoworkbench.project.integrity_tests import (
    IntegrityTestError,
    INTEGRITY_CONTEXT_FIELDS,
    load_numbered_integrity_tests,
    validate_integrity_tests,
)
from geoworkbench.project.session import ProjectSession


class IntegrityImportConflict(IntegrityTestError):
    """A CSV record disagrees with a previously recorded stage of this well."""

    def __init__(
        self, line: int, saved: IntegrityTestObservation, incoming: IntegrityTestObservation
    ) -> None:
        self.line = line
        self.test_id = incoming.test_id
        self.stage = incoming.stage
        self.saved_stage = saved.stage
        names = (
            tuple(field.name for field in fields(saved))
            if saved.stage == incoming.stage else INTEGRITY_CONTEXT_FIELDS
        )
        self.details = ", ".join(
            f"{name} ({getattr(saved, name)} → {getattr(incoming, name)})"
            for name in names if getattr(saved, name) != getattr(incoming, name)
        )
        super().__init__(
            f"Строка {line}, {self.test_id}, {self.stage}. "
            f"Расхождение с журналом ({self.saved_stage}) — {self.details}"
        )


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
        incoming = load_numbered_integrity_tests(path)
        self._require_current_well()
        saved = self.observations
        existing = {(row.test_id, row.stage): row for row in saved}
        contexts = {row.test_id: row for row in saved}
        additions: list[IntegrityTestObservation] = []
        repeated = 0
        for line, observation in incoming:
            key = (observation.test_id, observation.stage)
            if key not in existing:
                reference = contexts.get(observation.test_id)
                if reference is not None and any(
                    getattr(reference, name) != getattr(observation, name)
                    for name in INTEGRITY_CONTEXT_FIELDS
                ):
                    raise IntegrityImportConflict(line, reference, observation)
                additions.append(observation)
            elif existing[key] == observation:
                repeated += 1
            else:
                raise IntegrityImportConflict(line, existing[key], observation)
        if additions:
            validate_integrity_tests(saved + tuple(additions))
            self.well.integrity_test_observations.extend(additions)
            self.session.dirty = True
        return IntegrityImportResult(added=len(additions), repeated=repeated)

    def _require_current_well(self) -> None:
        if self.session.current_well is not self.well:
            raise IntegrityTestError("Активная скважина изменилась. Откройте её журнал испытаний")
