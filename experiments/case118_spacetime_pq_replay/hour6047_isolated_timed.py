"""Run the two isolated hour-6047 arms serially after separate approval."""

from __future__ import annotations

import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import signal
import subprocess

from . import hour6047_timed as legacy


prep, run = legacy.prep, legacy.run
HISTORICAL_BINDING = legacy.HISTORICAL_BINDING
HISTORICAL_RECEIPTS = legacy.HISTORICAL_RECEIPTS
THREAD_KEYS = legacy.THREAD_KEYS
reference, verify_authority = legacy.reference, legacy.verify_authority
WORK = [{**legacy.WORK[0], "id": side, "revision": side} for side in ("maps-only", "limits-only")]
KIND = "hour6047_isolated_timed_v1"
PREFIX = "timed-isolated-hour6047-"
PREFLIGHT = prep.BASE / "isolated-preflight-003"
PREFLIGHT_SHA = "a2ea855a838eaad5c2773d5e2008d2431d48c4496e9fe7a37880adf8ec01840e"
START = PREFLIGHT / "control/start.json"
CONTROL = prep.BASE / "timed-hour6047-001"
CONTROL_BINDING_SHA = "771d26d409bd142379089cf1b487d84f8fe27a54c884f9e95961f7ebe48db2a9"


def control_evidence():
    """Read only the accepted control attempt in the pinned historical run."""
    legacy.verify_authority(CONTROL, CONTROL_BINDING_SHA)
    # The pinned comparator was the first reservation. The rejected combined
    # arm is not an input to this study and need not be readable.
    relative = "attempts/attempt-000001"
    directory = CONTROL / relative
    unit = legacy.WORK[0]
    if run.read(directory / "request.json") != dict(**unit, ordinal=1, binding_sha256=CONTROL_BINDING_SHA):
        raise ValueError("The historical control reservation differs from its binding")
    supervision = run.read(directory / "supervision.json")
    if (supervision["disposition"] != "exited" or supervision["returncode"] != 0
            or supervision["child_reaped"] is not True or supervision["samples"] <= 0
            or "stop_trigger_sha256" in supervision or run.stop_trigger(directory) is not None):
        raise ValueError("The historical dense control lacks a clean supervised exit")
    result = run.check_publication(directory, unit["phase"])
    if result["outcome"] != "accepted":
        raise ValueError("The historical dense control lacks a supervised accepted result")
    files = [CONTROL / name for name in ("binding.json", "authority.json")]
    files.extend(directory / name for name in (
        "request.json", "supervision.json", "completion.json", "result.json.gz", "worker.log",
        "start.json.gz", "verified-start.json.gz", *HISTORICAL_RECEIPTS,
    ))
    digests = {str(p): prep.digest(p) for p in files}
    if result["historical_receipts"] != {name: digests[str(directory / name)] for name in HISTORICAL_RECEIPTS}:
        raise ValueError("The historical dense control audit or native evidence changed")
    arm = dict(unit, **supervision)
    arm.update(ordinal=1, path=relative, disposition="accepted", metrics=result["metrics"],
               native_log=run.native_log(directory / "worker.log"))
    if log_check := result["audit"].get("native_log"):
        arm["native_log_check"] = log_check
    return arm, digests


def inputs():
    """Bind both the reviewed isolated preflight and the historical control evidence."""
    comparison = PREFLIGHT / "comparison.json"
    if prep.digest(comparison) != PREFLIGHT_SHA:
        raise ValueError("The retained isolated preflight receipt changed")
    receipt = prep.read(comparison)
    if (receipt["native_optimization_run"] is not False
            or receipt["historical_binding_sha256"] != prep.digest(HISTORICAL_BINDING)
            or receipt["dense_control_start_sha256"] != prep.digest(START)
            or set(receipt["arms"]) != {u["id"] for u in WORK}):
        raise ValueError("The isolated preflight does not identify these arms and historical start")
    paths = {str(prep.EXPERIMENT / name): sha for name, sha in receipt["source_sha256"].items()}
    control, control_files = control_evidence()
    control_dir = CONTROL / control["path"]
    archived_start, selected_start = prep.read(control_dir / "start.json"), prep.read(START)
    if any(archived_start[key] != selected_start[key]
           for key in ("request_sha256", "raw_start", "assigned_start", "complete_x0")):
        raise ValueError("The accepted historical control did not use the isolated preflight's start")
    frozen = settings()
    effective = {**frozen["native_defaults"], **frozen["native_options"], **frozen["logging_override"]}
    if run.read(control_dir / "start.json.gz")["effective_native_options"] != effective:
        raise ValueError("The accepted historical control used different effective IPOPT options")
    files = {**legacy.inputs(), **control_files, **paths, str(comparison): PREFLIGHT_SHA,
             str(START): receipt["dense_control_start_sha256"], str(Path(__file__)): prep.digest(Path(__file__))}
    legacy.verify_files(files)
    return files


def settings():
    frozen = prep.read(CONTROL / "binding.json")["settings"]
    if frozen != legacy.settings(3600., 16384.):
        raise ValueError("The historical control does not have the agreed options and limits")
    return frozen


def verify_protocol(bound):
    if (bound["kind"] != KIND or bound["work"] != WORK or bound["settings"] != settings()
            or bound["sources"] != inputs()):
        raise ValueError("Execution settings, sources, or frozen evidence differ from the isolated binding")


def bind(root):
    binding = dict(kind=KIND, work=WORK, sources=inputs(), settings=settings(),
                   revision=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=prep.ROOT, text=True).strip())
    root.mkdir(exist_ok=False)
    run.atomic_immutable_json(root / "binding.json", binding)
    return run.sha256_path(root / "binding.json")


def authorize(root, digest, review):
    if not review or not review.strip() or run.sha256_path(root / "binding.json") != digest:
        raise ValueError("Record explicit owner approval of the digest and the isolated-runner clean review")
    verify_protocol(run.read(root / "binding.json"))
    run.atomic_immutable_json(root / "authority.json", dict(
        binding_sha256=digest, independent_timed_runner_review=review.strip(), utc=run.utc()))


def validate_arm(prepared, thermal, archived_start, archive, retained, side, *, check_control):
    """Verify the actual selected graph before handing it to the historical worker."""
    # The historical worker is a direct script; the isolated overlays use the same local imports.
    import hour6047_isolated as isolated

    arms = isolated.build_arms(prepared.build, thermal)
    _, _, rows, ratings, base = thermal
    selected = {int(row): float(ratings[row]) / base for row in rows}
    stock = isolated.replay.canonical(*arms["control"], selected)
    check_control(prepared, stock, archived_start, archive)
    candidate, labels = arms[side]
    native = isolated.replay.canonical(candidate, labels, selected)
    if side == "maps-only":
        measured = isolated.compare_maps(stock, native)
    elif side == "limits-only":
        measured = isolated.replay.compare(stock, native, archived_start, archive)
        measured["production"] = isolated.THERMAL_REVISION
    else:
        raise ValueError(f"Unknown isolated arm: {side}")
    if measured != retained["arms"][side]:
        raise ValueError(f"{side} native-coordinate verification differs from the reviewed preflight")
    return replace(prepared, build=replace(prepared.build, prob=candidate)), native[0]


def execute(root, digest, *, resume, worker_command=legacy.command_for, verify=verify_protocol, **supervisor):
    """Reuse supervision and the publication check, with no first-arm acceptance gate."""
    verify_authority(root, digest)

    def validate(bound):
        verify_authority(root, digest)
        verify(bound)
        if any(a.get("cleanup_failed") for a in run.status(root)["attempts"]):
            raise ValueError("Prior cleanup was not verified; review required before another worker")

    def command(root, directory, unit):
        if worker_command is legacy.command_for and run.read_rss(os.getpid()) is None:
            raise ValueError("Required host RSS monitoring is unavailable")
        return worker_command(root, directory, unit)

    return run.execute(root, digest, resume=resume, command_for=command, validate=validate,
                       journal_stop=True, project=legacy.project, **supervisor)


def compare(arm, control):
    """Compare two accepted returns on common original-unit result channels."""
    import numpy as np

    a, b = control["metrics"], arm["metrics"]
    if any(a[key] != b[key] for key in ("start_sha256", "native_options_sha256")):
        raise ValueError("Accepted arms have different named starts or effective options")
    if control["result"].keys() != arm["result"].keys():
        raise ValueError("Accepted arms have different result channels")
    trajectory = {}
    for key, value in control["result"].items():
        if not isinstance(value, list):
            continue
        x, y = np.asarray(value), np.asarray(arm["result"][key])
        if x.shape != y.shape:
            raise ValueError(f"Result shape changed for {key}")
        if x.dtype.kind in "biuf" and y.dtype.kind in "biuf":
            trajectory[key] = float(np.max(np.abs(x.astype(float) - y.astype(float)), initial=0.))
    return dict(objective_difference=b["physical_objective"] - a["physical_objective"],
                trajectory_max_abs_differences=trajectory)


def report(root):
    binding = run.read(root / "binding.json")
    if binding["kind"] != KIND or binding["work"] != WORK:
        raise ValueError("Not an isolated hour-6047 timing run")
    progress = legacy.project(root, run.status(root))
    control, files = control_evidence()
    if any(binding["sources"].get(path) != sha for path, sha in files.items()):
        raise ValueError("The archived control evidence differs from the binding")
    baseline = run.check_publication(CONTROL / control["path"], "solve")
    progress["archived_control"] = dict(control, run_directory=str(CONTROL), counted_as_new_effort=False)
    progress["against_archived_control"] = {
        side: compare(run.check_publication(root / arm["path"], "solve"), baseline)
        for side, arm in progress["terminal"].items() if arm["disposition"] == "accepted"
    }
    return progress


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("bind", "authorize", "start", "resume", "stop", "status"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--binding-sha256")
    parser.add_argument("--review-reference")
    args = parser.parse_args()
    root = args.output.resolve()
    if root.parent != prep.BASE or not root.name.startswith(PREFIX):
        parser.error(f"use a {PREFIX}* directory directly under the historical results root")
    if args.action == "bind":
        print(bind(root))
    elif args.action == "authorize":
        authorize(root, args.binding_sha256, args.review_reference)
    elif args.action in {"start", "resume"}:
        signal.signal(signal.SIGTERM, run.supervise_signals)
        outcome = execute(root, args.binding_sha256, resume=args.action == "resume")
        print(outcome)
        if outcome not in {"complete", "operator_stop"}:
            raise SystemExit(1)
    elif args.action == "stop":
        if not (root / "binding.json").is_file():
            parser.error("cannot request a stop for an unbound directory")
        run.request_stop(root)
    else:
        print(json.dumps(report(root), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
