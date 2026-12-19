"""Plan a sparse numeric edit without mutating the active dataset."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from math import isfinite

import numpy as np
from numpy.typing import NDArray

from geoworkbench.domain.models import CurveData, Dataset, IndexRole, IndexType
from geoworkbench.services.curve_editing import editable_source


def axis_names(dataset: Dataset) -> set[str]:
    axis = dataset.active_index
    names = {axis.mnemonic.strip().casefold(), axis.index_type.value}
    if axis.role == IndexRole.DEPTH and axis.index_type == IndexType.MD:
        names.update(("dept", "depth", "глубина", "тереңдік"))
    return names


def number(text: str) -> float | None:
    try:
        value = float(text.strip().replace(",", "."))
    except ValueError:
        return None
    return value if isfinite(value) else None


@dataclass
class Preview:
    issues: dict[tuple[int, int], str] = field(default_factory=dict)
    rows: dict[int, int] = field(default_factory=dict)
    curves: dict[int, CurveData] = field(default_factory=dict)
    edits: dict[tuple[int, int], float] = field(default_factory=dict)

    def matrix(self) -> dict[str, tuple[NDArray[np.int64], NDArray[np.float64]]]:
        if self.issues or not self.edits:
            raise ValueError("Invalid or empty spreadsheet preview")
        groups: dict[str, list[tuple[int, float]]] = {}
        for (row, column), value in self.edits.items():
            curve_id = self.curves[column].metadata.curve_id
            groups.setdefault(curve_id, []).append((self.rows[row], value))
        return {
            key: (
                np.array([r for r, _ in items], dtype=np.int64),
                np.array([v for _, v in items], dtype=np.float64),
            )
            for key, items in groups.items()
        }


def preview_sheet(dataset: Dataset, cells: list[list[str]]) -> Preview:
    plan = Preview()
    if len(cells) < 2 or len(cells[0]) < 2:
        plan.issues[0, 0] = "header"
        return plan
    header = [value.strip().casefold() for value in cells[0]]
    if dataset.active_index.role != IndexRole.DEPTH or header[0] not in axis_names(dataset):
        plan.issues[0, 0] = "header"
    names = Counter(header[1:])
    sources: dict[str, list[CurveData]] = {}
    for curve in dataset.curves.values():
        sources.setdefault(curve.metadata.original_mnemonic.strip().casefold(), []).append(curve)
    for col, name in enumerate(header[1:], 1):
        matches = sources.get(name, [])
        if not name or len(matches) != 1 or names[name] != 1:
            plan.issues[0, col] = "channel"
        elif not editable_source(matches[0]):
            plan.issues[0, col] = "readonly"
        else:
            plan.curves[col] = matches[0]

    # Use the same precision for numeric Excel keys and LAS axes. Never guess
    # which row to change when several depths share the same key.
    keys = [number(row[0]) if row else None for row in cells[1:]]
    counts = Counter(keys)
    axis = np.asarray(dataset.depth, dtype=np.float64)
    valid = np.flatnonzero(np.isfinite(axis))
    if valid.size and np.all(np.diff(axis[valid]) >= 0):
        ordered = valid
    else:
        ordered = valid[np.argsort(axis[valid])]
    sorted_axis = axis[ordered]
    seen: set[int] = set()
    previous = None
    direction = 0
    for row, key in enumerate(keys, 1):
        values = cells[row]
        if len(values) != len(header):
            plan.issues[row, 0] = "width"
            continue
        if key is None:
            plan.issues[row, 0] = "number"
            continue
        start, stop = np.searchsorted(sorted_axis, [key - 1e-7, key + 1e-7])
        if counts[key] > 1 or stop - start > 1:
            plan.issues[row, 0] = "duplicate"
            continue
        if start == stop:
            plan.issues[row, 0] = "missing"
            continue
        index = int(ordered[start])
        if index in seen:
            plan.issues[row, 0] = "duplicate"
            continue
        seen.add(index)
        if previous is not None:
            step = 1 if index > previous else -1
            if direction and direction != step:
                plan.issues[row, 0] = "order"
                continue
            direction = step
        previous = index
        plan.rows[row] = index
        for col, curve in plan.curves.items():
            raw = values[col].strip()
            if not raw:
                continue
            value = number(raw)
            if value is None:
                plan.issues[row, col] = "number"
            elif value != curve.values[index]:
                plan.edits[row, col] = value
    return plan
