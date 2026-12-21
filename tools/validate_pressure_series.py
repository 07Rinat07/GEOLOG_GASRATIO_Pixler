"""Score a held-out pressure series on the common datum supplied by the data provider."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path

from geoworkbench.project.pressure_series import evaluate_pressure_series


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--tolerance-kpa", type=float, required=True)
    args = parser.parse_args(argv)
    try:
        report = evaluate_pressure_series(args.csv, tolerance_kpa=args.tolerance_kpa)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(asdict(report), allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
