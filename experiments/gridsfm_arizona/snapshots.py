"""Two independent AC snapshots. See LAB_NOTES.md for the comparison design."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from time import monotonic
from urllib.request import urlopen

from . import inputs
from .morning import prepare_morning
from .shunts import reconstruct_reactors

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results" / "snapshots"
MORNING = "arizona_04h_model.json"
SHA04 = "054d32e6b257989e17388e93e9d92c1f5527819692778d4f0d6ee1d11503ab5b"
URL04 = inputs.BASE_URL.rsplit("/", 1)[0] + "/04h/" + inputs.MODEL
HOURS = ("16h", "04h")
SETTINGS = dict(max_iter=3000, max_wall_time=120.0)
TIMEOUT = 180


def _verified(raw, expected):
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("model SHA-256 mismatch")
    return raw


def fetch_morning():
    inputs.INPUT_DIR.mkdir(parents=True, exist_ok=True)
    path = inputs.INPUT_DIR / MORNING
    if not path.exists():
        with urlopen(URL04, timeout=60) as response:
            raw = _verified(response.read(), SHA04)
        with path.open("xb") as stream:
            stream.write(raw)
    load_model("04h")


def load_model(hour):
    name, digest = {
        "16h": (inputs.MODEL, inputs.SHA256[inputs.MODEL]),
        "04h": (MORNING, SHA04),
    }[hour]
    return json.loads(_verified((inputs.INPUT_DIR / name).read_bytes(), digest))


def prepare(hour):
    """Never read the published AC point here, including to initialize IPOPT."""
    from .adapter import build_case

    afternoon = load_model("16h")
    reactors = reconstruct_reactors(afternoon)
    model = afternoon if hour == "16h" else prepare_morning(afternoon, load_model(hour))
    return model, reactors, build_case(model, reactors)


def profile(model):
    base = model["baseMVA"]
    loads = [d for d in model["load"].values() if d["status"]]
    return dict(
        demand_mw=base * sum(d["pd"] for d in loads),
        demand_mvar=base * sum(d["qd"] for d in loads),
        solar_mw=base
        * sum(
            g["pmax"]
            for g in model["gen"].values()
            if g["fuel_type"] == "solar" and g["gen_status"]
        ),
    )


def worker(hour, directory):
    from experiments.ac_spatial_vectorization import binding, worker as ac
    from experiments.ac_spatial_vectorization.run import (
        atomic_immutable_json,
        atomic_json,
        sha256_path,
    )
    from experiments.numerical_preparation.audit import serializable
    from .snapshot_audit import LIMITS, audit

    if {p.name for p in directory.iterdir()} != {"request.json", "worker.log"}:
        raise ValueError("expected a fresh attempt from run_one")
    binding.require_no_ambient_options()
    model, reactors, build = prepare(hour)
    hashes = {inputs.MODEL: inputs.SHA256[inputs.MODEL]}
    if hour == "04h":
        hashes[MORNING] = SHA04
    # The experiment can be reviewed before commit. Bind the actual local sources.
    files = {Path(__file__).resolve()}
    for mod in tuple(sys.modules.values()):
        path = getattr(mod, "__file__", None)
        if (
            path
            and path.endswith(".py")
            and Path(path).resolve().is_relative_to(binding.ROOT)
        ):
            path = Path(path).resolve()
            if path.relative_to(binding.ROOT).parts[0] in {"experiments", "src"}:
                files.add(path)
    atomic_json(
        directory / "model.json",
        dict(
            base_commit=binding.git("rev-parse", "HEAD").decode().strip(),
            sources={str(p.relative_to(binding.ROOT)): sha256_path(p) for p in files},
            profile=profile(model),
            additional_bs_pu=reactors,
            environment=binding.environment(),
            settings=SETTINGS,
            limits=LIMITS,
            revision=inputs.REVISION,
            inputs=hashes,
            hour=hour,
        ),
    )

    def capture(*args):
        receipt = ac.start_receipt(*args)
        atomic_immutable_json(directory / "start.json", serializable(receipt))

    began = monotonic()
    native = ac.solve(build, SETTINGS, capture)
    record = dict(**native, solve_seconds=monotonic() - began, status=build.prob.status)
    atomic_json(directory / "solver.json", record)
    record["outcome"] = "solver_rejected"
    if native["native_status"] == 0 and build.prob.status == "optimal":
        primal = {v.name(): v.value for v in build.prob.variables()}
        cost = float(build.prob.value)
        atomic_immutable_json(
            directory / "point.json", serializable(dict(primal=primal, cost=cost))
        )
        check = audit(model, reactors, build, primal, cost)
        record.update(
            audit=check, outcome="audit_rejected" if check["failed"] else "accepted"
        )
    atomic_json(directory / "result.json", serializable(record))


def attempt_path(label, hour):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", label) or hour not in HOURS:
        raise ValueError("invalid attempt label or hour")
    return RESULTS / label / hour


def run_one(hour, label):
    from experiments.ac_spatial_vectorization.run import (
        THREADS,
        atomic_json,
        native_log,
        read,
        sha256_path,
        utc,
    )

    directory = attempt_path(label, hour)
    directory.mkdir(parents=True, exist_ok=False)
    cmd = [
        sys.executable,
        "-u",
        "-m",
        "experiments.gridsfm_arizona.snapshots",
        "_worker",
        hour,
        label,
    ]
    atomic_json(
        directory / "request.json",
        dict(hour=hour, command=cmd, started=utc(), timeout=TIMEOUT, threads=THREADS),
    )
    log = directory / "worker.log"
    status = dict(outcome="interrupted")
    started = monotonic()
    try:
        with log.open("xb") as out:
            proc = subprocess.run(
                cmd,
                stdout=out,
                stderr=subprocess.STDOUT,
                timeout=TIMEOUT,
                env={**os.environ, **THREADS},
            )
        status.update(outcome="worker_error", returncode=proc.returncode)
        if proc.returncode == 0:
            result = read(directory / "result.json")
            status.update(outcome=result["outcome"])
    except subprocess.TimeoutExpired:
        status.update(outcome="timeout")
    except Exception:
        status.update(outcome="worker_error")
        raise
    finally:
        status.update(
            finished=utc(),
            wall_seconds=monotonic() - started,
            **native_log(log),
            sha256={p.name: sha256_path(p) for p in directory.iterdir() if p.is_file()},
        )
        atomic_json(directory / "status.json", status)
        print(directory, status["outcome"], status.get("exit"))
    if status["outcome"] != "accepted":
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("fetch-04h")
    sub.add_parser("check")
    for action in ("run", "_worker"):
        unit = sub.add_parser(action)
        unit.add_argument("hour", choices=HOURS)
        unit.add_argument("label")
    args = parser.parse_args()
    if args.action == "fetch-04h":
        fetch_morning()
    elif args.action == "check":
        for hour in HOURS:
            model, reactors, build = prepare(hour)
            print(
                hour,
                profile(model),
                len(reactors),
                "extra shunts",
                build.prob.size_metrics.num_scalar_variables,
                "variables",
            )
    elif args.action == "run":
        run_one(args.hour, args.label)
    else:
        worker(args.hour, attempt_path(args.label, args.hour))


if __name__ == "__main__":
    main()
