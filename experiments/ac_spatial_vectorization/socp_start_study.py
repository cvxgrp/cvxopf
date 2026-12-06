"""Bind, supervise and report the eight-case SOCP initialization comparison."""

import argparse
import json
import os
from pathlib import Path
import signal
import subprocess

from . import binding, dependency_cohorts, dependency_study, run, study, study_binding, study_report


SCHEMA = "ac-socp-start-v1"
PREFIX = "socp_start_study_"
SOURCE = run.RESULTS / "dependency_study_001"
SOURCE_SHA256 = "6306e7869752fb2d7ebdea29436b541161fe2eb0f6e0b03cce4f4b1c4bc7d538"
WINDOW = dependency_study.WINDOW
REVISION = dependency_study.REVISIONS["combined"]
CASES = (study.PROBE, *(name for name in study.CASES if name != "pglib-500-goc"), WINDOW)
PHASES = ("solve", "donor", "seeded")
MODULE = f"{run.PACKAGE}.socp_start_worker"


def unit_id(case, phase):
    return f"{case}:{phase}"


def work():
    return [dict(id=unit_id(case, phase), fixture=case, phase=phase, revision="combined")
            for case in CASES for phase in PHASES]


def check_binding(bound):
    if (bound["schema"] != SCHEMA or bound["work"] != work() or bound["revision"] != REVISION
            or bound["settings"] != study_binding.settings() or bound["margins"] != study.MARGINS
            or bound["source_binding_sha256"] != SOURCE_SHA256 or "predecessor" in bound
            or set(bound["fixtures"]) != set(CASES)):
        raise ValueError("Binding is not the approved SOCP-start protocol")


def worker_command(root, bound, *args):
    source = root / "sources/combined/src"
    return (
        [bound["environment"]["executable"], "-B", "-m", MODULE, *map(str, args)],
        study.environment_for(source),
    )


def worker_json(root, bound, *args):
    command, env = worker_command(root, bound, *args)
    return json.loads(subprocess.check_output(command, cwd=run.ROOT, env=env, timeout=600))


def bind(root, source=SOURCE):
    """Read only the previous binding and fixture/start metadata, not results."""
    binding.require_no_ambient_options()
    source = source.resolve()
    if run.sha256_path(source / "comparison.json") != SOURCE_SHA256:
        raise ValueError("Wrong dependency-study binding")
    dependency_cohorts.comparison_binding(source)
    old_path = source / "upgraded/binding.json"
    previous = run.read(old_path)
    environment = previous["environment"]
    if dependency_cohorts.inventory(Path(environment["executable"])) != environment:
        raise ValueError("The upgraded environment no longer matches step 5")
    root.mkdir(exist_ok=False)
    hashes = binding.source_snapshot(root, "combined", REVISION)
    if hashes != previous["source_hashes"]["combined"]:
        raise ValueError("Combined source does not reproduce the step 5 builder")
    observed = worker_json(root, previous, "admit", old_path)
    fixtures = observed["fixtures"]
    for case, item in fixtures.items():
        old_start = previous["starts"][case]["combined"]
        if item["inputs"] != previous["fixtures"][case] or any(
            item["signature"][key] != value for key, value in old_start.items()
        ):
            raise ValueError(f"Ordinary model or start changed: {case}")
    harness = dependency_cohorts.harness_sources()
    for path in (Path(__file__), run.HERE / "socp_start_worker.py"):
        harness[path.relative_to(run.ROOT).as_posix()] = run.sha256_path(path)
    bound = dict(schema=SCHEMA, revision=REVISION, work=work(), environment=environment, fixtures=fixtures,
                 settings=previous["settings"], margins=study.MARGINS, source_hashes={"combined": hashes},
                 source_binding_sha256=SOURCE_SHA256, upgraded_binding_sha256=run.sha256_path(old_path),
                 clarabel=observed["clarabel"], harness=harness, created_utc=run.utc(),
                 harness_commit=binding.git("rev-parse", "HEAD").decode().strip())
    check_binding(bound)
    path = root / "binding.json"
    run.atomic_immutable_json(path, bound)
    return run.sha256_path(path)


def verify_execution(root, bound):
    check_binding(bound)
    binding.require_no_ambient_options()
    binding.verify_harness(bound["harness"])
    study_binding.verify_source(root, "combined", bound["source_hashes"]["combined"])
    if (dependency_cohorts.inventory(Path(bound["environment"]["executable"])) != bound["environment"]
            or worker_json(root, bound, "clarabel") != bound["clarabel"]):
        raise ValueError("Bound numerical environment or CLARABEL settings changed")
    for name, digest in bound["fixtures"][WINDOW]["inputs"]["files"].items():
        if run.sha256_path(Path(name)) != digest:
            raise ValueError(f"Hour-6047 input changed: {name}")


def authorize(root, digest, review):
    if digest != run.sha256_path(root / "binding.json") or not review or not review.strip():
        raise ValueError("Authorization needs the approved digest and review reference")
    verify_execution(root, run.read(root / "binding.json"))
    run.atomic_immutable_json(root / "authority.json", dict(
        binding_sha256=digest, independent_review=review.strip(), utc=run.utc(),
    ))


def donor_reference(root, directory):
    return dict(path=str(directory.relative_to(root)), completion_sha256=run.sha256_path(directory / "completion.json"))


def project(root, state):
    """Skip seeded AC only when its donor is durably disposed without a seed."""
    terminal = state["terminal"]
    for unit in state["pending"]:
        if unit["phase"] != "seeded":
            continue
        donor = terminal.get(unit_id(unit["fixture"], "donor"))
        if donor and donor["disposition"] != "recovered_candidate":
            terminal[unit["id"]] = dict(**unit, disposition="not_run", reason=donor["disposition"])
    state["pending"] = [unit for unit in state["pending"] if unit["id"] not in terminal]
    return state


def status(root):
    check_binding(run.read(root / "binding.json"))
    return project(root, run.status(root))


def command_for(root, directory, unit):
    return worker_command(root, run.read(root / "binding.json"), "work", root, directory.name)


def recover_cleanup(root, *, resume):
    for attempt in run.status(root)["attempts"]:
        if attempt.get("cleanup_failed"):
            if not resume:
                raise ValueError("Prior worker cleanup was not verified")
            # run.execute holds the exclusive lock the worker inherited.
            directory = root / attempt["path"]
            run.atomic_immutable_json(directory / "cleanup-recovery.json", dict(
                utc=run.utc(), evidence="inherited_lifetime_lock_reacquired",
                supervision_sha256=run.sha256_path(directory / "supervision.json"),
            ))


def execute(root, digest, *, resume, command=command_for, verify=verify_execution, **supervisor):
    def validate(bound):
        study.verify_authority(root, digest)
        verify(root, bound)
        if command is command_for and run.read_rss(os.getpid()) is None:
            raise ValueError("Required host RSS monitoring is unavailable")
        recover_cleanup(root, resume=resume)

    return run.execute(root, digest, resume=resume, command_for=command, validate=validate,
                       journal_stop=True, project=project, **supervisor)


def comparison_rows(root, state, cases):
    rows = []
    for case in cases:
        row = dict(fixture=case, control_start="causal" if case == WINDOW else "input_only")
        receipts = {}
        for phase, key in zip(PHASES, ("ordinary", "donor", "seeded"), strict=True):
            arm = state["terminal"].get(unit_id(case, phase), dict(disposition="pending"))
            shown = {k: arm[k] for k in ("disposition", "path", "peak_rss_mib", "worker_seconds", "metrics", "reason")
                     if k in arm}
            if arm["disposition"] in run.PUBLICATION_OUTCOMES[phase] and "path" in arm:
                note = run.check_publication(root / arm["path"], phase)
                receipts[key] = note
                shown.update({k: note[k] for k in ("audit", "diagnostics", "error", "reason") if k in note})
            row[key] = shown
        if "seeded" in receipts:
            seeded = receipts["seeded"]
            donor_dir = root / row["donor"]["path"]
            if row["donor"]["disposition"] != "recovered_candidate" or seeded["donor"] != donor_reference(root, donor_dir):
                raise ValueError("Seeded AC receipt does not reference its finalized donor")
        if row["seeded"]["disposition"] == "not_run":
            row["seed_availability"] = "no_usable_seed"
        elif row["seeded"]["disposition"] in run.SOLVE_REPORTS:
            row["seed_availability"] = "verified_handoff"
        else:
            row["seed_availability"] = "not_verified"
        if row["ordinary"]["disposition"] == row["seeded"]["disposition"] == "accepted":
            a, b = (receipts[key]["metrics"] for key in ("ordinary", "seeded"))
            if any(a[k] != b[k] for k in ("layout_sha256", "native_options_sha256")):
                raise ValueError("Published AC pair does not match the initialization comparison")
            pair = study_report.compare_physical_results(receipts["ordinary"], receipts["seeded"], study.MARGINS)
            ordinary = a["build_to_extraction_seconds"]
            seeded_total = receipts["donor"]["metrics"]["workflow_seconds"] + b["build_to_extraction_seconds"]
            pair["timing"] = study_report.timing(ordinary, seeded_total, study.MARGINS)
            pair["same_native_start"] = a["ordered_start_sha256"] == b["ordered_start_sha256"]
            if pair["comparable"]:
                pair["ordinary_over_seeded"] = ordinary / seeded_total
            row["pair"] = pair
        rows.append(row)
    return rows


def report(root):
    state = status(root)
    return {**state, "comparison": comparison_rows(root, state, CASES)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("bind", "authorize", "start", "resume", "stop", "status", "report"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--dependency-study", type=Path, default=SOURCE)
    parser.add_argument("--binding-sha256")
    parser.add_argument("--review-reference")
    args = parser.parse_args()
    root = args.output.resolve()
    if root.parent != run.RESULTS.resolve() or not root.name.startswith(PREFIX):
        parser.error(f"use a {PREFIX}* directory under the ignored results folder")
    if args.action == "bind":
        print(bind(root, args.dependency_study))
    elif args.action == "authorize":
        authorize(root, args.binding_sha256, args.review_reference)
    elif args.action in {"start", "resume"}:
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, run.supervise_signals)
        outcome = execute(root, args.binding_sha256, resume=args.action == "resume")
        print(outcome)
        if outcome not in {"complete", "operator_stop"}:
            raise SystemExit(1)
    elif args.action == "stop":
        check_binding(run.read(root / "binding.json"))
        run.request_stop(root)
    else:
        print(json.dumps((report if args.action == "report" else status)(root), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
