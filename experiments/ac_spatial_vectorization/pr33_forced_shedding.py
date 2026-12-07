"""Two ordinary-start AC arms for the PR #33 forced-shedding addendum."""

import argparse
from hashlib import sha256
import json
from math import isclose
import os
from pathlib import Path
import signal
import sys

from . import pr33_closeout as closeout, run


FIXTURE = "forced-shedding"
SIDES = ("baseline", "combined")
PREFIX = "pr33_forced_shedding_"
SCHEMA = "cvxopf-pr33-forced-shedding-v1"
MODULE = f"{run.PACKAGE}.pr33_forced_shedding"
PARENT = run.RESULTS / "pr33_closeout_launch_002"
PARENT_SHA = "362f50295e78a765e5b1a358115ded4b7ef87ef9f6faf4bf6e798e45cc370a62"
INPUT_SHA = "ff8764eedcf13b337445d407f472241a7337040b6428f6a6353eafdcff4c8e65"
FIXTURE_SHA = "4d4ec1cb451207f4d0b0a17047258f902110c886bc73513ec3a1a152248b2d1f"
FIXTURE_BINDING = "experiments/objective_assembly_qualification/results/qualification_002/binding.json"
MULTIPLIER = 7.5416905141946184
PARENT_FIELDS = ("settings", "margins", "environment", "revisions", "source_hashes", "clarabel",
                 "case500_sha256", "reference_harness", "ipopt_options_for_all_workflows", "clocks", "scheduling")


def work():
    return [dict(id=f"{FIXTURE}:1:{side}", fixture=FIXTURE, repetition=1,
                 revision=side, initialization="default") for side in SIDES]


def parent_design():
    if run.sha256_path(PARENT / "binding.json") != PARENT_SHA:
        raise ValueError("Unexpected four-case closeout binding")
    return closeout.archived_protocol(PARENT)


def harness(design):
    return {**closeout.harness(design),
            Path(__file__).relative_to(run.ROOT).as_posix(): run.sha256_path(Path(__file__))}


def matched_layouts(design):
    if (design["work"] != work() or design["parent_launch_sha256"] != PARENT_SHA
            or design["historical_fixture_sha256"] != FIXTURE_SHA or design["demand_multiplier"] != MULTIPLIER):
        raise ValueError("The addendum must use exactly the two frozen forced-shedding arms")
    entries = design["eligibility_preflight"]
    if set(entries) != set(SIDES) or any(set(entries[side]) != {FIXTURE} for side in SIDES):
        raise ValueError("Unexpected fixture or revision in the addendum")
    before, after = (entries[side][FIXTURE] for side in SIDES)
    inputs = before["inputs"]
    if (inputs != after["inputs"] or inputs["input_sha256"] != INPUT_SHA
            or (inputs["fixture"], inputs["start"], inputs["stop"], inputs["T"]) != (FIXTURE, 1165, 1189, 24)):
        raise ValueError("Forced-shedding inputs do not match the retained fixture")
    a, b = before["native"], after["native"]
    keys = ("physical_start_sha256", "common_sha256", "native_options", "adapter_warm_start")
    if any(a[key] != b[key] for key in keys) or a["adapter_warm_start"]:
        raise ValueError("Forced-shedding physical starts, common IPOPT coordinates or options differ")
    removed = a["rating_coordinates"]
    if (removed <= 0 or b["rating_coordinates"]
            or any(a[key] - b[key] != removed for key in ("variables", "rows"))):
        raise ValueError("The native dimension difference is not explained by fixed ratings")
    return {side: {FIXTURE: entries[side][FIXTURE]["native"]} for side in SIDES}


def read_design(root):
    data = (root / closeout.RETAINED_PROTOCOL).read_bytes()
    if sha256(data).hexdigest() != run.read(root / "binding.json")["protocol_sha256"]:
        raise ValueError("The retained forced-shedding protocol changed")
    return json.loads(data)


def check_binding(bound, design):
    closeout.check_binding(bound, design, schema=SCHEMA, protocol_sha256=bound["protocol_sha256"])
    if bound["layouts"] != matched_layouts(design):
        raise ValueError("The bound native handoffs differ from the matched admission receipts")


def bind(root):
    if root.exists():
        raise ValueError("Use a new addendum results directory")
    parent = parent_design()
    design = {key: parent[key] for key in PARENT_FIELDS}
    closeout.verify_frozen_inputs(design)
    frozen = harness(design)
    design.update(work=work(), parent_launch_sha256=PARENT_SHA, historical_fixture_sha256=FIXTURE_SHA,
                  demand_multiplier=MULTIPLIER,
                  eligibility_preflight={side: {FIXTURE: closeout.worker_json(
                      parent, side, "_admit", side, module=MODULE,
                  )} for side in SIDES})
    layouts = matched_layouts(design)
    if harness(design) != frozen:
        raise ValueError("Launcher changed during admission")
    root.mkdir(exist_ok=False)
    protocol = root / closeout.RETAINED_PROTOCOL
    run.atomic_immutable_json(protocol, design)
    bound = dict(schema=SCHEMA, protocol_sha256=run.sha256_path(protocol), work=closeout.work(design),
                 settings=design["settings"], layouts=layouts, harness=frozen, created_utc=run.utc())
    check_binding(bound, design)
    run.atomic_immutable_json(root / "binding.json", bound)
    return run.sha256_path(root / "binding.json")


def verify_execution(root, bound):
    design = read_design(root)
    check_binding(bound, design)
    parent = parent_design()
    if any(design[key] != parent[key] for key in PARENT_FIELDS):
        raise ValueError("Addendum does not use the original closeout settings and sources")
    closeout.verify_frozen_inputs(design)
    if bound["harness"] != harness(design) or run.sha256_path(run.ROOT / FIXTURE_BINDING) != FIXTURE_SHA:
        raise ValueError("Bound code or historical forced-shedding fixture changed")
    closeout.worker_json(design, "combined", "verify-runtime", "combined")


def no_repeat_receipt(directory, attempt):
    if attempt["disposition"] == "pending" or attempt.get("cleanup_failed"):
        raise ValueError("Cannot dispose of an attempt before its cleanup is verified")
    return dict(supervision_sha256=run.sha256_path(directory / "supervision.json"),
                disposition=attempt["disposition"])


def project(root, state):
    """Reconstruct dispositions acknowledged by an explicit resume."""
    terminal = dict(state["terminal"])
    for attempt in state["attempts"]:
        directory = root / attempt["path"]
        receipt = directory / "no-repeat.json"
        if receipt.exists():
            if (attempt["id"] in terminal or run.read(receipt) != no_repeat_receipt(directory, attempt)):
                raise ValueError(f"No-repeat receipt disagrees with supervision: {directory}")
            terminal[attempt["id"]] = attempt
    return {**state, "terminal": terminal, "pending": [
        unit for unit in state["pending"] if unit["id"] not in terminal
    ]}


def projected_status(root):
    return project(root, run.status(root))


def command_for(root, directory, unit):
    # Even explicit resume must not retry a reserved arm in this two-solve study.
    if any(a["id"] == unit["id"] for a in run.status(root)["attempts"]):
        raise ValueError("This addendum cannot repeat a reserved arm")
    return closeout.worker_command(read_design(root), unit["revision"], "_work", root,
                                   directory.name, module=MODULE)


def execute(root, digest, *, resume=False, command=command_for, verify=verify_execution, **supervisor):
    acknowledge_on_resume = resume

    def validate(directory, bound):
        verify(directory, bound)
        if command is command_for and run.read_rss(os.getpid()) is None:
            raise ValueError("Required host RSS monitoring is unavailable")

    def project_invocation(directory, state):
        nonlocal acknowledge_on_resume
        if acknowledge_on_resume:
            # The supervisor holds the lifetime lock, has verified cleanup,
            # and has reconciled orphan reservations before its first snapshot.
            retained = project(directory, state)
            for attempt in retained["attempts"]:
                if attempt["id"] not in retained["terminal"]:
                    path = directory / attempt["path"]
                    run.atomic_immutable_json(path / "no-repeat.json", no_repeat_receipt(path, attempt))
            acknowledge_on_resume = False
        return project(directory, state)

    return closeout.execute(root, digest, resume=resume, command=command, verify=validate,
                            project=project_invocation, **supervisor)


def report(root):
    state = closeout.report(root, read_design=read_design, check=check_binding, status_reader=projected_status)
    [pair] = state["comparisons"]
    rows = {}
    for side, key in zip(SIDES, pair["arms"], strict=True):
        item = state["terminal"].get(key)
        if item is None:
            rows[side] = {"disposition": "pending"}
            continue
        row = rows[side] = {key: item.get(key) for key in ("disposition", "peak_rss_mib", "worker_seconds")}
        if item["disposition"] in run.SOLVE_REPORTS:
            note = run.check_publication(root / item["path"], "solve")
            row.update({key: note["metrics"].get(key) for key in (
                "native_status", "native_exit", "ens_mwh", "operating_cost", "build_to_extraction_seconds",
            )})
            row["audit_passed"] = note.get("audit", {}).get("passed")
    pair["per_arm"] = rows
    return state


def output_root(path):
    root = path.resolve()
    if root.parent != run.RESULTS.resolve() or not root.name.startswith(PREFIX):
        raise ValueError(f"Use a fresh {PREFIX}* directory under the ignored results folder")
    return root


def admit(side):
    from . import pr33_closeout_worker as worker
    from . import study_worker as sw
    from experiments.case118_tracy_2021 import e3_plus

    design = parent_design()
    worker.verify_runtime(design, side)
    name, meta, kwargs = sw.fixture_inputs(FIXTURE, closeout.PROTOCOL / "case500.m")
    if e3_plus.fixture_reference()["ac"]["stress"]["demand_multiplier"] != MULTIPLIER:
        raise ValueError("Unexpected historical demand multiplier")
    if not kwargs["storage"] or any(
        # The retained selection and rebuilt capacity can differ at the last bit.
        not isclose(unit.initial_soc, .5 * unit.capacity, rel_tol=1e-15) or unit.terminal_soc != unit.initial_soc
        or unit.terminal_constraint != "equality" for unit in kwargs["storage"]
    ):
        raise ValueError("Expected identical 50%-to-50% hard battery endpoints")
    evidence = sw.experience(name, meta, kwargs)
    if evidence["input_sha256"] != INPUT_SHA:
        raise ValueError("Historical forced-shedding input hash differs")
    return dict(inputs=evidence, native=worker.admit_fixture(
        kwargs, side, design["ipopt_options_for_all_workflows"],
    ))


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "_admit" and sys.argv[2] in SIDES:
        print(json.dumps(admit(sys.argv[2]), allow_nan=False))
        return
    if len(sys.argv) == 5 and sys.argv[1] == "_work":
        from . import pr33_closeout_worker as worker

        output, name, fd = sys.argv[2:]
        if Path(name).name != name or not name.startswith("attempt-"):
            raise ValueError("Expected a supervised addendum attempt")
        root = output_root(Path(output))
        worker.serve(root, root / "attempts" / name, int(fd), read_design=read_design, check=check_binding,
                     status_reader=projected_status)
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("bind", "authorize", "start", "resume", "stop", "status", "report"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--binding-sha256")
    parser.add_argument("--approval-reference")
    args = parser.parse_args()
    root = args.output.resolve() if args.action in {"status", "report"} else output_root(args.output)
    digest = args.binding_sha256
    if args.action == "bind":
        print(bind(root))
    elif args.action == "authorize":
        closeout.authorize(root, digest, args.approval_reference, verify=verify_execution)
    elif args.action in {"start", "resume"}:
        closeout.verify_authority(root, digest)
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, run.supervise_signals)
        result = execute(root, digest, resume=args.action == "resume")
        print(result)
        if result not in {"complete", "operator_stop"}:
            raise SystemExit(1)
    elif args.action == "stop":
        check_binding(run.read(root / "binding.json"), read_design(root))
        run.request_stop(root)
    else:
        status = (report(root) if args.action == "report" else closeout._status(
            root, read_design(root), check=check_binding, status_reader=projected_status,
        ))
        print(json.dumps(status, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
