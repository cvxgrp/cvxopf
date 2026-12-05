"""Serial eight-case study: bind, authorize, supervise, and read durable results."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import signal
import sys

from . import run


SCHEMA = "ac-spatial-eight-case-v1"
PREFIX = "production_study_"
PROBE = "nominal-case118"
ARMS = ("baseline", "maps-only", "limits-only", "combined")
CASES = ("large-surplus", "large-deficit", "deficit-depletion", "surplus-to-deficit",
         "deficit-to-surplus", "forced-shedding", "pglib-500-goc")
LIMITS = dict(wall_seconds=3600, rss_mib=16384, poll_seconds=1.)
THREADS = {**run.THREADS, "BLIS_NUM_THREADS": "1"}
MARGINS = dict(cost_abs=.01, cost_rel=.0001, ens_abs=.01, ens_rel=.00001,
               wall_abs=.10, wall_rel=.10)


def work_matrix():
    pairs = [(PROBE, arm) for arm in ARMS]
    for index, case in enumerate(CASES):
        sides = (ARMS[0], ARMS[-1])
        pairs.extend((case, arm) for arm in (sides if index % 2 == 0 else sides[::-1]))
    # `phase` is not "solve": one supervised reservation may contain four solves.
    return [dict(id=f"{case}:{arm}", fixture=case, revision=arm, phase="group",
                 repetitions=[1, 2, 3] if case == PROBE else [1]) for case, arm in pairs]


def check_binding(bound):
    if (bound["schema"] != SCHEMA or bound["work"] != work_matrix()
            or bound["settings"]["limits"] != LIMITS or bound["margins"] != MARGINS
            or "predecessor" in bound):
        raise ValueError("Binding is not the approved eight-case protocol")


def authorize(root, digest, review):
    from .study_binding import verify_context

    if digest != run.sha256_path(root / "binding.json") or not review or not review.strip():
        raise ValueError("Authority requires the owner-approved binding digest and clean review reference")
    verify_context(root, run.read(root / "binding.json"))
    run.atomic_immutable_json(root / "authority.json", dict(
        binding_sha256=digest, independent_review=review.strip(), utc=run.utc()))


def verify_authority(root, digest):
    path = root / "authority.json"
    if not path.is_file() or digest != run.sha256_path(root / "binding.json"):
        raise ValueError("Start/resume requires separate approval of this binding")
    recorded = run.read(path)
    if recorded["binding_sha256"] != digest or not recorded["independent_review"].strip():
        raise ValueError("Recorded authority does not match this binding")


def sample_request(attempt_dir, worker_request, repeat):
    return dict(iteration=repeat, ordinal=worker_request["ordinal"], repetition=repeat,
                id=worker_request["id"], worker_request_sha256=run.sha256_path(attempt_dir / "request.json"))


def sample_dir(directory, repeat):
    return directory / f"sample-{repeat:02d}"


def schedule_record(directory, worker_request, repeats):
    return dict(worker_request_sha256=run.sha256_path(directory / "request.json"),
                repetitions=([0] if worker_request["fixture"] == PROBE else []) + list(repeats))


def monitored(directory, supervision):
    if supervision["samples"] > 0:
        return True
    # A dead supervisor cannot finalize its samples. Its retained flushed prefix can.
    samples = directory / "resources.jsonl"
    if supervision["disposition"] == "interrupted_supervisor" and samples.exists():
        with samples.open() as stream:
            first = stream.readline()
        return first.endswith("\n") and json.loads(first)["rss_mib"] > 0
    return False


def clean_exit(supervision):
    return (supervision and supervision["disposition"] == "exited"
            and supervision["returncode"] == 0 and supervision.get("child_reaped") is True)


def read_samples(directory, req, expected, attempt, supervision):
    plan = directory / "schedule.json"
    if not plan.exists():
        if clean_exit(supervision):
            raise ValueError(f"Clean worker exit without a schedule: {directory}")
        return []
    schedule = schedule_record(directory, req, expected)
    if run.read(plan) != schedule:
        raise ValueError(f"Worker schedule differs from the still-pending repetitions: {directory}")
    rows = []
    for repeat in schedule["repetitions"]:
        path = sample_dir(directory, repeat)
        reservation = path / "request.json"
        if not reservation.exists():
            continue
        if run.read(reservation) != sample_request(directory, req, repeat):
            raise ValueError(f"Sample reservation differs from its worker: {path}")
        row = dict(repetition=repeat, ordinal=req["ordinal"], path=str(path.relative_to(directory.parents[1])),
                   disposition="partial" if supervision else "running")
        manifest = path / "completion.json"
        if manifest.exists():
            published = run.read(manifest)
            result = run.check_publication(path, "solve")
            row.update(published_disposition=result["outcome"], publication_utc=published["utc"])
            cutoff = attempt.get("stop_trigger", {}).get("utc")
            settled = supervision and (supervision.get("child_reaped") is True
                                       or "cleanup_recovery" in supervision
                                       or supervision["disposition"] == "interrupted_supervisor")
            if (settled and monitored(directory, supervision) and (clean_exit(supervision) or req["fixture"] == PROBE)
                    and (cutoff is None or published["utc"] < cutoff)):
                row.update(disposition=result["outcome"], metrics=result["metrics"],
                           audit_passed=result.get("audit", {}).get("passed"))
        rows.append(row)
    if [r["repetition"] for r in rows] != schedule["repetitions"][:len(rows)]:
        raise ValueError(f"Worker skipped a sample reservation: {directory}")
    if req["fixture"] == PROBE and len(rows) > 1 and rows[0].get("published_disposition") != "accepted":
        raise ValueError(f"Timed repetitions started without an accepted warmup: {directory}")
    if any("published_disposition" not in row for row in rows[:-1]):
        raise ValueError(f"Worker advanced past an unpublished sample: {directory}")
    return rows


def project(root, state, *, just_ended=None):
    """Use shared worker supervision; project separately published observations within it."""
    work = run.read(root / "binding.json")["work"]
    groups = {u["id"]: dict(repetitions={}, warmups=[], unit=u) for u in work}
    terminal = {}
    for attempt in state["attempts"]:
        key = attempt["id"]
        group = groups[key]
        if key in terminal:
            raise ValueError(f"Worker retried a terminal group: {key}")
        directory = root / attempt["path"]
        request = run.read(directory / "request.json")
        expected = [i for i in request["repetitions"] if i not in group["repetitions"]]
        if not expected:
            # All samples were finalized before infrastructure interruption; no re-entry is needed.
            raise ValueError(f"Worker repeated a complete sample series: {key}")
        path = directory / "supervision.json"
        supervision = run.read(path) if path.exists() else None
        recovery_file = directory / "cleanup-recovery.json"
        if recovery_file.exists():
            recovery = run.read(recovery_file)
            if (not attempt.get("cleanup_failed") or recovery["supervision_sha256"] != run.sha256_path(path)
                    or recovery["evidence"] != "inherited_lifetime_lock_reacquired"):
                raise ValueError(f"Cleanup recovery differs from the unresolved supervision: {directory}")
            supervision["cleanup_recovery"] = recovery
            attempt.update(cleanup_failed=False, cleanup_recovery=recovery, disposition=supervision["disposition"])
        rows = read_samples(directory, request, expected, attempt, supervision)
        attempt["observations"] = rows
        warm = rows[0] if rows and rows[0]["repetition"] == 0 else None
        if warm:
            group["warmups"].append(warm)
        for row in rows:
            if row["repetition"] and row["disposition"] in run.WORKER_REPORTS:
                group["repetitions"][row["repetition"]] = row
        disposition = attempt["disposition"]
        clean = clean_exit(supervision)
        rejected_warmup = warm and warm["disposition"] in {"native_rejection", "audit_rejection"}
        if (rejected_warmup and disposition not in run.RESOURCE_LIMITS
                and (clean or attempt["ordinal"] != just_ended)):
            # In the returning supervisor keep an operator/infrastructure stop
            # as the invocation outcome (Ctrl-C leaves no stop-request file).
            # Status and the next explicit resume still close the rejected arm.
            disposition = "warmup_failed"
        elif clean and monitored(directory, supervision):
            if all(i in group["repetitions"] for i in expected):
                disposition = "finished"
            else:
                raise ValueError(f"Clean worker exit with an incomplete sample series: {directory}")
        if disposition in run.RESOURCE_LIMITS | {"finished", "warmup_failed"}:
            active = next((r for r in rows if r["disposition"] == "partial"), None)
            if disposition in run.RESOURCE_LIMITS and active:
                active["disposition"] = disposition
                if active["repetition"]:
                    group["repetitions"][active["repetition"]] = active
            for i in expected:
                group["repetitions"].setdefault(i, dict(repetition=i, disposition="not_run", reason=disposition))
            terminal[key] = attempt
        elif (supervision and attempt["ordinal"] != just_ended
              and all(i in group["repetitions"] for i in expected)):
            # Scientific samples survived; honor the infrastructure stop this invocation,
            # but the next resume must not launch this now-complete group.
            terminal[key] = attempt
        attempt["disposition"] = disposition
    state.update(groups=groups, terminal=terminal, pending=[u for u in work if u["id"] not in terminal],
                 accepted_solves=sum(r["disposition"] == "accepted"
                                     for g in groups.values() for r in g["repetitions"].values()))
    return state


def status(root):
    check_binding(run.read(root / "binding.json"))
    return project(root, run.status(root))


def environment_for(source):
    env = {key: value for key, value in os.environ.items() if key not in {"PYTHONPATH", "PYTHONHOME"}}
    return dict(env, **THREADS, PYTHONPATH=str(source), PYTHONDONTWRITEBYTECODE="1")


def command_for(root, directory, unit, repeats):
    source = root / "sources" / unit["revision"] / "src"
    return ([sys.executable, "-B", "-m", f"{run.PACKAGE}.study_worker", "work", str(root),
             directory.name, ",".join(map(str, repeats))], environment_for(source))


def execute(root, digest, *, resume, worker_command=command_for, verify=None, after=None,
            read_status=status, **supervisor):
    if verify is None:
        from .study_binding import verify_context

        verify = verify_context
    verify_authority(root, digest)

    def validate(bound):
        verify_authority(root, digest)
        verify(root, bound)
        for attempt in read_status(root)["attempts"]:
            if not attempt.get("cleanup_failed"):
                continue
            if not resume:
                raise ValueError("Prior worker cleanup was not verified")
            # run.execute calls validate with the exclusive lifetime lock; the
            # original process inherited that lock and can no longer be alive.
            # Do not invent an exit code or rewrite the original stop receipt.
            directory = root / attempt["path"]
            run.atomic_immutable_json(directory / "cleanup-recovery.json", dict(
                utc=run.utc(), evidence="inherited_lifetime_lock_reacquired",
                supervision_sha256=run.sha256_path(directory / "supervision.json"),
            ))

    def command(root, directory, unit):
        if worker_command is command_for and run.read_rss(os.getpid()) is None:
            raise ValueError("Required host RSS monitoring is unavailable")
        completed = read_status(root)["groups"][unit["id"]]["repetitions"]
        return worker_command(root, directory, unit, [i for i in unit["repetitions"] if i not in completed])

    just_ended = None

    def finalized(directory):
        nonlocal just_ended
        just_ended = run.read(directory / "request.json")["ordinal"]
        if after is not None:
            after(directory)

    return run.execute(root, digest, resume=resume, command_for=command, validate=validate,
                       journal_stop=True, after=finalized,
                       project=lambda root, state: project(root, state, just_ended=just_ended), **supervisor)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("bind", "authorize", "start", "resume", "status", "report", "stop"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--binding-sha256")
    parser.add_argument("--review-reference")
    parser.add_argument("--case500", type=Path)
    args = parser.parse_args()
    root = args.output.resolve()
    if root.parent != run.RESULTS.resolve() or not root.name.startswith(PREFIX):
        parser.error(f"use a {PREFIX}* directory under this experiment's results/")
    if args.action == "bind":
        from .study_binding import bind

        print(bind(root, args.case500))
    elif args.action == "authorize":
        authorize(root, args.binding_sha256, args.review_reference)
    elif args.action in {"start", "resume"}:
        signal.signal(signal.SIGTERM, run.supervise_signals)
        outcome = execute(root, args.binding_sha256, resume=args.action == "resume")
        print(outcome)
        if outcome not in {"complete", "operator_stop"}:
            raise SystemExit(1)
    elif args.action == "stop":
        check_binding(run.read(root / "binding.json"))
        run.request_stop(root)
    else:
        state = status(root)
        if args.action == "report":
            from .study_report import incorporate

            incorporate(root, state)
        print(json.dumps(state, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
