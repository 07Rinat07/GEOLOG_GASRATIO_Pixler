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
    parser.add_argument(
        "--holdout-from", metavar="YYYY-MM-DD",
        help="Score controls from this date inclusive, keeping the original reference.",
    )
    args = parser.parse_args(argv)
    try:
        report = evaluate_pressure_series(
            args.csv, tolerance_kpa=args.tolerance_kpa, holdout_from=args.holdout_from
        )
    except ValueError as exc:
        parser.error(str(exc))
    payload = asdict(report)
    if report.holdout_from is None:
        # Keep the original JSON schema for callers scoring the full series.
        del payload["holdout_from"], payload["excluded_dates"]
    print(json.dumps(payload, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
