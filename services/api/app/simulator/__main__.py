"""CLI entrypoint for V1.4 Production Integration Simulator.

Usage:
    uv run python -m app.simulator list
    uv run python -m app.simulator run split_shipment_in_transit
    uv run python -m app.simulator run-all
"""

import json
import sys
from dataclasses import asdict

from app.infrastructure.database.session import SessionLocal
from app.simulator.runner import SCENARIO_CATALOG, run_all_scenarios, run_scenario


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python -m app.simulator [list | run <scenario_id> | run-all]")
        return 1

    cmd = sys.argv[1]
    if cmd == "list":
        for sid, desc in SCENARIO_CATALOG.items():
            print(f"{sid}: {desc}")
        return 0

    with SessionLocal() as db:
        if cmd == "run" and len(sys.argv) >= 3:
            report = run_scenario(db, sys.argv[2])
            print(json.dumps(asdict(report), indent=2))
            return 0 if report.passed else 1
        if cmd == "run-all":
            reports = run_all_scenarios(db)
            print(json.dumps([asdict(r) for r in reports], indent=2))
            return 0 if all(r.passed for r in reports) else 1

    print("Invalid command.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
