"""Complete unstarted arms after the observed pre-solve target guard, without retries."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from .run import CASES, METHODS, ROOT, evaluate, setup


def target_stop(row):
    return row["outcome"] == "stopped" and row["exception"].splitlines()[-1] == (
        "ValueError: Invalid penalty or non-Hermitian target"
    )


def finish(path):
    config = json.loads((path / "setup.json").read_text())
    if config != setup():
        raise ValueError("Changed execution settings")
    supplement = path / "continuation.json"
    source = sha256(Path(__file__).read_bytes()).hexdigest()
    if not supplement.exists():
        old = {p.name: sha256(p.read_bytes()).hexdigest() for p in path.glob("*.json")}
        if not any(
            target_stop(json.loads((path / name).read_text()))
            for name in old
            if name != "setup.json"
        ):
            raise ValueError("No recorded target stop")
        with supplement.open("x") as stream:
            json.dump(dict(before=old, source=source), stream, indent=2)
    meta = json.loads(supplement.read_text())
    if source != meta["source"] or any(
        sha256((path / k).read_bytes()).hexdigest() != v
        for k, v in meta["before"].items()
    ):
        raise ValueError("Changed pre-stop records or continuation source")
    for idx, case in enumerate(CASES):
        seed = None
        for method in METHODS if idx % 2 == 0 else METHODS[::-1]:
            dest = path / f"{case}_{method}.json"
            if dest.exists():
                row = json.loads(dest.read_text())
            else:
                pending = dest.with_suffix(".started")
                pending.touch(exist_ok=False)
                print("Starting", case, method, flush=True)
                row = evaluate(case, method, config["limit"])
                pending.write_text(json.dumps(row, allow_nan=False) + "\n")
                pending.rename(dest)
                print(
                    case,
                    method,
                    "target_guard" if target_stop(row) else row["outcome"],
                    row["calls"],
                    (row["best"] or {}).get("gap"),
                    "any AC",
                    row["physical"] is not None,
                    "switch",
                    (row["handoff"] or {}).get("after"),
                    f"{row['wall_seconds']:.2f}s",
                    flush=True,
                )
            if row["outcome"] == "stopped" and not target_stop(row):
                raise RuntimeError(row["exception"])
            if (row["case"], row["method"]) != (case, method):
                raise ValueError("Mismatched record")
            if "seed" in row:
                start = row["seed"]["start_sha256"]
                if (seed and seed != start) or row["seed"]["input_sha256"] != config[
                    "inputs"
                ][case]:
                    raise ValueError("Mismatched fixture or seed")
                seed = start


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    args = parser.parse_args()
    if not args.run_id.isidentifier():
        parser.error("Choose a simple run ID")
    finish(ROOT / "results" / args.run_id)
