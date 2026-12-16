"""Non-solving deterministic reconstruction of all local compact tables."""

from pathlib import Path
import subprocess
import sys

TABLES = {
    "geometry": "geometry_report",
    "economic": "audit_economic",
    "sensitivity": "sensitivity",
    "cold": "replay_cold",
    "stationarity": "stationarity",
    "timing": "replay_stress timing",
    "stress": "replay_stress stress",
    "guard": "replay_guard",
    "wide": "replay_wide",
}


def check():
    here = Path(__file__).parent
    for table, entry in TABLES.items():
        path = here / (table + ".csv")
        run = subprocess.run(
            [
                sys.executable,
                "-B",
                "-m",
                *("experiments.opf_splitting.trust." + entry).split(),
            ],
            capture_output=True,
        )
        if run.returncode:
            raise RuntimeError(run.stderr.decode()[-1500:])
        if path.read_bytes() != run.stdout:
            raise ValueError(
                f"Changed {table} / expected {path.stat().st_size} bytes got {len(run.stdout)}"
            )
        print(f"{table}: {len(run.stdout.splitlines()) - 1} rows match", flush=True)


if __name__ == "__main__":
    check()
