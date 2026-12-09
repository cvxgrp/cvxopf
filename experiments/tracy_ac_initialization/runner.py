"""Bind, supervise and report the two neutral-first Tracy batches."""

import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys

from experiments.ac_spatial_vectorization import binding, run, socp_start_study, study, study_binding
from experiments.case118_annual_hierarchy import pglib_case

from . import fixtures


HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
REVISION = socp_start_study.REVISION
MODULE = "experiments.tracy_ac_initialization.worker"
SCHEMA = "tracy-ac-initialization-v1"
UPGRADED = {"cvxpy": "1.9.4", "sparsediffpy": "0.10.0"}
BATCH_SECONDS = 4 * 3600


def settings():
    effective = study_binding.settings()
    return dict(effective, limits=dict(effective["limits"], batch_worker_seconds=BATCH_SECONDS))


def input_hashes():
    stage_a = fixtures.prepare.HERE / "stage_a"
    paths = [fixtures.prepare.SOURCE, fixtures.SELECTION, stage_a / "manifest.json",
             *(stage_a / f"{name}.csv" for name in ("buses", "generators", "renewables", "batteries")),
             pglib_case.SOURCE_CASE_PATH, pglib_case.SOURCE_LICENSE_PATH, pglib_case.MANIFEST_PATH]
    return {p.relative_to(run.ROOT).as_posix(): run.sha256_path(p) for p in paths}


def worker_command(root, python, *args):
    return ([python, "-B", "-m", MODULE, *map(str, args)],
            study.environment_for(root / "sources/combined/src"))


def worker_json(root, python, *args):
    command, env = worker_command(root, python, *args)
    return json.loads(subprocess.check_output(command, cwd=run.ROOT, env=env, timeout=600))


def bind(root, python):
    """Create only prospective receipts. No authority or native solver launch."""
    binding.require_no_ambient_options()
    root.mkdir(parents=True, exist_ok=False)
    sources = binding.source_snapshot(root, "combined", REVISION)
    admitted = worker_json(root, python, "admit", root)
    sampling = admitted["sampling"]
    run.atomic_immutable_json(root / "sampling.json", sampling)
    fixed = dict(schema=SCHEMA, revision=REVISION, settings=settings(), margins=study.MARGINS,
                 sampling_sha256=run.sha256_path(root / "sampling.json"), source_hashes=sources,
                 inputs=admitted["inputs"], environment=admitted["environment"], clarabel=admitted["clarabel"],
                 harness=admitted["harness"], harness_commit=binding.git("rev-parse", "HEAD").decode().strip())
    digests = {}
    for name in fixtures.BATCHES:
        pairs = sampling["batches"][name]
        path = root / name / "binding.json"
        run.atomic_immutable_json(path, dict(**fixed, batch=name, work=fixtures.work(pairs),
                                             fixtures=admitted["fixtures"][name]))
        digests[name] = run.sha256_path(path)
    run.atomic_immutable_json(root / "binding.json", dict(**fixed, batches=digests, utc=run.utc()))
    return dict(study=run.sha256_path(root / "binding.json"), **digests)


def read_batch(root):
    master = run.read(root.parent / "binding.json")
    path = root / "binding.json"
    bound = run.read(path)
    sampling_path = root.parent / "sampling.json"
    if (bound["schema"] != SCHEMA or bound["revision"] != REVISION or bound["batch"] != root.name
            or master["batches"][root.name] != run.sha256_path(path)
            or bound["sampling_sha256"] != run.sha256_path(sampling_path)
            or "predecessor" in bound or set(bound["settings"]["limits"]) != set(settings()["limits"])):
        raise ValueError("Batch binding or sampling manifest differs from the study binding")
    sampling = run.read(sampling_path)
    pairs = sampling["batches"][root.name]
    if bound["work"] != fixtures.work(pairs) or set(bound["fixtures"]) != {p["id"] for p in pairs}:
        raise ValueError("Batch work or fixture identities differ from the frozen sample")
    return bound, sampling, pairs


def verify_execution(root, bound):
    binding.require_no_ambient_options()
    binding.verify_harness(bound["harness"])
    study_binding.verify_source(root.parent, "combined", bound["source_hashes"])
    if (bound["settings"] != settings() or bound["margins"] != study.MARGINS
            or bound["inputs"] != input_hashes()):
        raise ValueError("Tracy input files or solver settings changed")
    recorded = worker_json(root.parent, bound["environment"]["executable"], "runtime", root.parent)
    if recorded != {key: bound[key] for key in ("environment", "clarabel")}:
        raise ValueError("Numerical runtime or CLARABEL settings changed")


def require_pilot(root):
    if root.name == "confirmation":
        pilot = root.parent / "pilot"
        current, _ = invocation_receipts(pilot)
        outcome = current["finish"] if current else None
        if not outcome or outcome["outcome"] not in {"complete", "budget_exhausted"}:
            raise ValueError("Finish the pilot before authorizing or starting confirmation")


def authorize(root, digest, review):
    bound, _, _ = read_batch(root)
    if digest != run.sha256_path(root / "binding.json") or not review or not review.strip():
        raise ValueError("Provide the approved batch digest and review reference")
    require_pilot(root)
    verify_execution(root, bound)
    run.atomic_immutable_json(root / "authority.json", dict(
        binding_sha256=digest, independent_review=review, utc=run.utc()))


def project(root, state):
    state = socp_start_study.project(root, state)
    remaining = max(0., state["limits"]["batch_worker_seconds"] - state["worker_seconds"])
    state.update(batch=root.name, remaining_worker_seconds=remaining,
                 estimated_worker_seconds=sum(a.get("worker_seconds", 0.) for a in state["attempts"]
                                              if a.get("unknown_effort")),
                 unfinalized_reservations=[a for a in state["attempts"] if "worker_seconds" not in a])
    return state


def invocation_receipts(root):
    """Read the newest invocation, and the last finalized outcome before it."""
    starts = sorted((root / "invocations").glob("*/start.json"), key=lambda path: int(path.parent.name), reverse=True)
    if not starts:
        return None, None
    latest, *older = starts
    finish_path = latest.with_name("finish.json")
    current = dict(id=latest.parent.name, start=run.read(latest),
                   finish=run.read(finish_path) if finish_path.exists() else None)
    for path in older:
        if (previous := path.with_name("finish.json")).exists():
            return current, dict(invocation_id=path.parent.name, **run.read(previous))
    return current, None


def status(root):
    read_batch(root)
    current, previous = invocation_receipts(root)
    state = project(root, run.status(root))
    return dict(state, invocation=current, outcome=current["finish"] if current else None,
                previous_invocation_outcome=previous)


def command_for(root, directory, _unit):
    bound = run.read(root / "binding.json")
    return worker_command(root.parent, bound["environment"]["executable"], "work", root, directory.name)


def execute(root, digest, *, resume, command=command_for, verify=verify_execution, **supervisor):
    def validate(bound):
        read_batch(root)
        require_pilot(root)
        study.verify_authority(root, digest)
        verify(root, bound)
        if command is command_for and run.read_rss(os.getpid()) is None:
            raise ValueError("Required process/RSS monitoring is unavailable")
        socp_start_study.recover_cleanup(root, resume=resume)

    return run.execute(root, digest, resume=resume, command_for=command, validate=validate,
                       journal_stop=True, project=project, **supervisor)


def print_execution_result(outcome):
    print(json.dumps(outcome))
    return 0 if outcome in {"complete", "operator_stop", "budget_exhausted"} else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("bind", "authorize", "start", "resume", "stop", "status", "report"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--batch", choices=fixtures.BATCHES, default="pilot")
    parser.add_argument("--python", type=Path, default=Path(sys.executable), help="upgraded interpreter for binding")
    parser.add_argument("--binding-sha256")
    parser.add_argument("--review-reference")
    parser.add_argument("--endpoint-plot", action="store_true", help="save the report's endpoint scatter plot")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.parent != RESULTS.resolve():
        parser.error("use a fresh run directory under experiments/tracy_ac_initialization/results")
    root = output / args.batch
    if args.action == "bind":
        result = bind(output, str(args.python.absolute()))
    elif args.action == "authorize":
        authorize(root, args.binding_sha256, args.review_reference)
        return
    elif args.action == "stop":
        read_batch(root)
        run.request_stop(root)
        return
    elif args.action in {"start", "resume"}:
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, run.supervise_signals)
        return print_execution_result(execute(root, args.binding_sha256, resume=args.action == "resume"))
    elif args.action == "report":
        from . import reporting

        result = reporting.report(root)
        if args.endpoint_plot:
            reporting.plot_endpoints(result, root / "endpoint-timing.png")
    else:
        result = status(root)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    sys.exit(main())
