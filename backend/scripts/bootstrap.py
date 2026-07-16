"""End-to-end bootstrap: generate data, train models, seed SQLite."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(cmd: list[str]) -> None:
    print("+", " ".join(cmd))
    subprocess.check_call(cmd, cwd=ROOT)


def main() -> None:
    py = sys.executable
    run([py, "scripts/generate_synthetic_data.py", "--n-smes", "250", "--n-transactions", "5000"])
    run([py, "ml/train.py"])

    # Seed DB after training artifacts exist.
    sys.path.insert(0, str(ROOT))
    from app.services.bootstrap_db import seed_database

    counts = seed_database()
    print(
        f"Seeded database with {counts['smes']} SMEs and "
        f"{counts['transactions']} transactions."
    )
    demos = counts.get("demo_users") or {}
    if demos:
        print(
            "Demo logins ready — "
            f"SME: {demos.get('sme')} / Lender: {demos.get('lender')} "
            f"(password: {counts.get('demo_password')})"
        )


if __name__ == "__main__":
    main()
