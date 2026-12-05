"""Bind and supervise the two stacks without changing the historical study."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess

from . import binding, dependency_6047, dependency_study as design, preflight, run, study, study_binding


SCHEMA = "ac-dependency-cohort-v1"
PAIR_SCHEMA = "ac-dependency-comparison-v1"
PREFIX = "dependency_study_"
MODULE = f"{run.PACKAGE}.dependency_worker"


def worker_args(python, *args):
    return [str(python), "-B", "-m", MODULE, *map(str, args)]


def worker_json(python, source, *args):
    return json.loads(subprocess.check_output(
        worker_args(python, *args), cwd=run.ROOT, env=study.environment_for(source), timeout=600,
    ))


def inventory(python):
    return worker_json(python, run.ROOT / "src", "runtime")


def verify_runtimes(environments, historical):
    """The only allowed moving packages are the two named in the study."""
    move = set(design.STACKS["pinned"])
    pinned, upgraded = (environments[key] for key in design.STACKS)
    if pinned["executable"] == upgraded["executable"]:
        raise ValueError("The two dependency stacks must be separate environments")
    for side, versions in design.STACKS.items():
        env = environments[side]
        if any(env["packages"][key] != version for key, version in versions.items()):
            raise ValueError(f"{side} does not have the approved CVXPY/SparseDiffPy versions")
    for key in ("installed", "packages", "native_extensions"):
        def fixed(env):
            return {k: v for k, v in env[key].items() if k.split("/", 1)[0] not in move}
        if fixed(pinned) != fixed(upgraded):
            raise ValueError(f"Other dependency changes in {key}; review required before binding")
    for key in (
        "python", "platform", "machine", "ipopt", "native_links", "native_link_hashes",
        "study_threads", "worker_threads", "python_binary_sha256", "fixed_numpy_scipy_binaries",
    ):
        if pinned[key] != upgraded[key]:
            raise ValueError(f"Unmatched dependency-study runtime: {key}")
    for key in (
        "python", "platform", "machine", "packages", "ipopt", "native_extensions",
        "native_links", "native_link_hashes", "study_threads", "worker_threads", "lockfile_sha256",
    ):
        if pinned[key] != historical[key]:
            raise ValueError(f"Pinned runtime differs from the retained study: {key}")


def collect_starts(admitted):
    old_cases = {arm: {k: v for k, v in rows.items() if k != design.WINDOW}
                 for arm, rows in admitted.items()}
    fixtures, starts = study_binding.verify_admissions(old_cases)
    a, b = (admitted[side][design.WINDOW] for side in ("baseline", "combined"))
    dependency_6047.verify_admissions(a, b)
    fixtures[design.WINDOW] = a["inputs"]
    starts[design.WINDOW] = {"baseline": a["signature"], "combined": b["signature"]}
    return fixtures, starts


def harness_sources():
    from . import dependency_worker

    files = (Path(__file__), Path(dependency_worker.__file__), Path(dependency_6047.__file__),
             Path(design.__file__))
    return {**study_binding.harness_sources(),
            **{path.relative_to(run.ROOT).as_posix(): run.sha256_path(path) for path in files}}


def check_cohort(bound):
    if (bound["schema"] != SCHEMA or bound["stack"] not in design.STACKS
            or bound["work"] != design.work_matrix(bound["stack"])
            or bound["margins"] != study.MARGINS or bound["settings"] != study_binding.settings()
            or bound["revisions"] != design.REVISIONS or "predecessor" in bound):
        raise ValueError("Binding is not the approved dependency-study cohort")


def cohort_status(root):
    check_cohort(run.read(root / "binding.json"))
    return study.project(root, run.status(root))


def bind(root, *, pinned_python, upgraded_python, historical=design.HISTORICAL, case500=None):
    """Freeze both stacks via mock native handoffs; no timing authorization."""
    binding.require_no_ambient_options()
    historical = historical.resolve()
    reused = design.admit_retained(historical)
    old = run.read(historical / "binding.json")
    python = {"pinned": pinned_python.absolute(), "upgraded": upgraded_python.absolute()}
    environments = {side: inventory(path) for side, path in python.items()}
    verify_runtimes(environments, old["environment"])
    case500 = case500 or (historical / "case500.m")
    if run.sha256_path(case500) != preflight.CASE500_SHA256:
        raise ValueError("Wrong pinned PGLib source")
    root.mkdir(exist_ok=False)
    cohort_digests = {}
    previous = None
    for side in design.STACKS:
        cohort = root / side
        cohort.mkdir(exist_ok=False)
        shutil.copyfile(case500, cohort / "case500.m")
        hashes = design.snapshot_sources(cohort)
        admitted = {arm: worker_json(python[side], cohort / "sources" / arm / "src", "admit", cohort, arm)
                    for arm in design.REVISIONS}
        fixtures, starts = collect_starts(admitted)
        if {key: item for key, item in fixtures.items() if key != design.WINDOW} != old["fixtures"]:
            raise ValueError("New fixtures differ from the original eight-case binding")
        for unit in design.reused_groups():
            key, arm = unit["fixture"], unit["revision"]
            if hashes[arm] != old["source_hashes"][arm]:
                raise ValueError(f"Source snapshot for reused {arm} is not identical")
            if side == "pinned" and starts[key][arm] != old["starts"][key][arm]:
                raise ValueError(f"Reused start or options differ for {key}:{arm}")
        if previous is not None:
            keys = ("common_sha256", "physical_start_sha256", "native_options", "adapter_warm_start")
            if fixtures != previous["fixtures"] or any(
                starts[key][arm][k] != previous["starts"][key][arm][k]
                for key, arms in starts.items() for arm in arms for k in keys
            ):
                raise ValueError("The upgraded stack changed inputs, shared coordinates, starts or options")
            # Raw order may differ; record each layout rather than requiring it to match.
        run.atomic_immutable_json(cohort / "runtime-lock.json", environments[side])
        bound = dict(
            schema=SCHEMA, stack=side, work=design.work_matrix(side), revisions=design.REVISIONS,
            settings=study_binding.settings(), margins=study.MARGINS, source_hashes=hashes, fixtures=fixtures,
            starts=starts, environment=environments[side],
            runtime_lock_sha256=run.sha256_path(cohort / "runtime-lock.json"),
            harness=harness_sources(),
            harness_commit=binding.git("rev-parse", "HEAD").decode().strip(), created_utc=run.utc(),
        )
        check_cohort(bound)
        run.atomic_immutable_json(cohort / "binding.json", bound)
        cohort_digests[side] = run.sha256_path(cohort / "binding.json")
        previous = bound
    run.atomic_immutable_json(root / "comparison.json", dict(
        schema=PAIR_SCHEMA, created_utc=run.utc(), cohorts=cohort_digests,
        historical=dict(directory=str(historical), **reused),
    ))
    return run.sha256_path(root / "comparison.json")


def comparison_binding(root):
    master = run.read(root / "comparison.json")
    if master["schema"] != PAIR_SCHEMA or set(master["cohorts"]) != design.STACKS.keys():
        raise ValueError("Not a bound two-stack dependency comparison")
    for side, digest in master["cohorts"].items():
        path = root / side / "binding.json"
        if run.sha256_path(path) != digest or run.read(path)["stack"] != side:
            raise ValueError(f"Wrong or changed {side} cohort")
        check_cohort(run.read(path))
    return master


def verify_history(master):
    recorded = master["historical"]
    historical = Path(recorded["directory"])
    if design.admit_retained(historical) != {k: v for k, v in recorded.items() if k != "directory"}:
        raise ValueError("Reused sample evidence no longer matches the comparison binding")
    return historical


def verify_execution(root, bound):
    check_cohort(bound)
    binding.require_no_ambient_options()
    binding.verify_harness(bound["harness"])
    if (run.sha256_path(root / "runtime-lock.json") != bound["runtime_lock_sha256"]
            or inventory(Path(bound["environment"]["executable"])) != bound["environment"]):
        raise ValueError("Execution environment changed after binding")
    if run.sha256_path(root / "case500.m") != preflight.CASE500_SHA256:
        raise ValueError("Bound PGLib input changed")
    for arm, hashes in bound["source_hashes"].items():
        study_binding.verify_source(root, arm, hashes)
    for path, digest in bound["fixtures"][design.WINDOW]["files"].items():
        if run.sha256_path(Path(path)) != digest:
            raise ValueError(f"Bound hour-6047 evidence changed: {path}")


def authorize(root, digest, review):
    if not review or not review.strip() or digest != run.sha256_path(root / "comparison.json"):
        raise ValueError("Record the owner-approved comparison digest and independent review")
    master = comparison_binding(root)
    verify_history(master)
    for side in design.STACKS:
        verify_execution(root / side, run.read(root / side / "binding.json"))
    for side, cohort_digest in master["cohorts"].items():
        path = root / side / "authority.json"
        record = dict(binding_sha256=cohort_digest, independent_review=review.strip(), comparison_sha256=digest)
        if path.exists():
            if run.read(path) != record:
                raise ValueError("Existing cohort authority differs")
        else:
            run.atomic_immutable_json(path, record)
    run.atomic_immutable_json(root / "authority.json", dict(
        comparison_sha256=digest, independent_review=review.strip(), utc=run.utc(),
    ))


def command_for(root, directory, unit, repeats):
    python = run.read(root / "binding.json")["environment"]["executable"]
    source = root / "sources" / unit["revision"] / "src"
    return (worker_args(python, "work", root, directory.name, ",".join(map(str, repeats))),
            study.environment_for(source))


def verify_authorized_comparison(root, digest):
    master = comparison_binding(root)
    if digest != run.sha256_path(root / "comparison.json"):
        raise ValueError("Wrong comparison digest")
    authority = run.read(root / "authority.json")
    if authority.get("comparison_sha256") != digest or not authority.get("independent_review", "").strip():
        raise ValueError("Separate comparison authority is required")
    for side, sha in master["cohorts"].items():
        study.verify_authority(root / side, sha)
        recorded = run.read(root / side / "authority.json")
        if (recorded["comparison_sha256"] != digest
                or recorded["independent_review"] != authority["independent_review"]):
            raise ValueError("Cohort authority does not belong to this comparison")
    return master


def execute(root, stack, digest, *, resume, worker_command=command_for,
            verify=verify_execution, audit_history=verify_history, **supervisor):
    if stack not in design.STACKS:
        raise ValueError("Choose a bound dependency stack")
    prior_stops = set(run.stop_requests(root / stack)) if resume else None
    master = verify_authorized_comparison(root, digest)
    with (root / "comparison.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if stack == "upgraded":
            # A worker may outlive its supervisor after interruption. Its
            # inherited cohort lock must also have been released.
            with (root / "pinned/supervisor.lock").open("a") as peer:
                fcntl.flock(peer, fcntl.LOCK_EX | fcntl.LOCK_NB)
                pinned = cohort_status(root / "pinned")
                if pinned["pending"]:
                    raise ValueError("Finish or resume the pinned cohort before starting the upgraded one")
                if any(a.get("cleanup_failed") or a.get("cleanup_pending") for a in pinned["attempts"]):
                    raise ValueError("Resume the pinned cohort to reconcile worker cleanup before upgrading")
        else:
            # A completed pinned cohort is a no-op; an upgraded invocation
            # (including a surviving worker) must never overlap pinned work.
            with (root / "upgraded/supervisor.lock").open("a") as peer:
                fcntl.flock(peer, fcntl.LOCK_EX | fcntl.LOCK_NB)
        audit_history(master)
        if worker_command is command_for and run.read_rss(os.getpid()) is None:
            raise ValueError("Required host RSS monitoring is unavailable")
        return study.execute(
            root / stack, master["cohorts"][stack], resume=resume, verify=verify,
            worker_command=worker_command, read_status=cohort_status, preexisting_stops=prior_stops,
            **supervisor,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("bind", "authorize", "start", "resume", "stop", "status", "report"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--stack", choices=design.STACKS)
    parser.add_argument("--pinned-python", type=Path)
    parser.add_argument("--upgraded-python", type=Path)
    parser.add_argument("--historical", type=Path, default=design.HISTORICAL)
    parser.add_argument("--case500", type=Path)
    parser.add_argument("--binding-sha256")
    parser.add_argument("--review-reference")
    args = parser.parse_args()
    root = args.output.resolve()
    if root.parent != run.RESULTS.resolve() or not root.name.startswith(PREFIX):
        parser.error(f"use a {PREFIX}* directory directly under this experiment's ignored results/")
    if args.action == "bind":
        if args.pinned_python is None or args.upgraded_python is None:
            parser.error("bind requires explicit --pinned-python and --upgraded-python")
        print(bind(root, pinned_python=args.pinned_python, upgraded_python=args.upgraded_python,
                   historical=args.historical, case500=args.case500))
        return
    if args.action in {"authorize", "start", "resume"} and not args.binding_sha256:
        parser.error("authorization/execution requires the comparison digest")
    if args.action == "authorize":
        authorize(root, args.binding_sha256, args.review_reference)
    elif args.action in {"start", "resume"}:
        if args.stack is None:
            parser.error("choose --stack pinned or upgraded")
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, run.supervise_signals)
        outcome = execute(root, args.stack, args.binding_sha256, resume=args.action == "resume")
        print(outcome)
        if outcome not in {"complete", "operator_stop"}:
            raise SystemExit(1)
    elif args.action == "stop":
        comparison_binding(root)
        if args.stack is None:
            parser.error("stop requires --stack pinned or upgraded")
        run.request_stop(root / args.stack)
    elif args.action == "status":
        comparison_binding(root)
        stacks = (args.stack,) if args.stack else design.STACKS
        print(json.dumps({side: cohort_status(root / side) for side in stacks}, indent=2))
    else:
        from .dependency_report import report

        print(json.dumps(report(root), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
