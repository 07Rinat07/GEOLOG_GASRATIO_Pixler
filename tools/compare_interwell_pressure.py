"""Compare single-station pressure CSVs without modifying either well."""

from __future__ import annotations

import argparse
from dataclasses import asdict
import json

from geoworkbench.project.interwell_pressure import (
    compare_interwell_pressure,
    load_single_well_pressure as _single,
    load_well_pressures as _stations,
)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", nargs=2, metavar=("WELL", "CSV"), required=True)
    parser.add_argument("--control", nargs=2, metavar=("WELL", "CSV"), required=True)
    parser.add_argument("--density-kg-m3", type=float, required=True)
    parser.add_argument(
        "--monitor",
        nargs=2,
        metavar=("WELL", "CSV"),
        help="Independent pressures at the common depth on both dates",
    )
    args = parser.parse_args(argv)
    try:
        reference = _single(*args.reference)
        control = _single(*args.control)
        monitor = _stations(*args.monitor) if args.monitor else None
        result = compare_interwell_pressure(
            reference,
            control,
            fluid_density_kg_m3=args.density_kg_m3,
            monitor=monitor,
        )
    except ValueError as exc:
        parser.error(str(exc))
    print(
        json.dumps(
            {
                "reference": asdict(reference),
                "control": asdict(control),
                "monitor": [asdict(point) for point in monitor] if monitor else None,
                "density_kg_m3": args.density_kg_m3,
                **asdict(result),
                "control_minus_reference_mpa": result.difference_mpa,
                "residual_mpa": result.residual_mpa,
            },
            allow_nan=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
