"""Run the frozen PR #33 four-case timing comparison serially."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import signal
import subprocess

from . import binding, run, socp_start_study, study, study_binding


PROTOCOL = run.RESULTS / "pr33_closeout_001"
PROTOCOL_SHA256 = "cb51a60bbaa2230103b2fc0dbbc8c73f2f757b2bfb914ec6e360322ab4e26db4"
PREFIX = "pr33_closeout_launch_"
SCHEMA = "cvxopf-pr33-closeout-launch-v2"
RETAINED_PROTOCOL = "protocol.json"
WORKER = f"{run.PACKAGE}.pr33_closeout_worker"


def protocol_bytes(path):
    data = path.read_bytes()
    if sha256(data).hexdigest() != PROTOCOL_SHA256:
        raise ValueError(f"The approved closeout protocol changed: {path}")
    return data


def protocol():
    return json.loads(protocol_bytes(PROTOCOL / "binding.json"))


def archived_protocol(root):
    return json.loads(protocol_bytes(root / RETAINED_PROTOCOL))


def work(design):
    return [dict(unit, phase="solve" if unit["initialization"] == "default" else "seeded")
            for unit in design["work"]]


def harness(design):
    names = ("pr33_closeout", "pr33_closeout_worker", "socp_start_study", "socp_start_worker",
             "study_report")
    return {**design["reference_harness"], **{
        f"{run.PACKAGE.replace('.', '/')}/{name}.py": run.sha256_path(run.HERE / f"{name}.py")
        for name in names
    }}


def worker_command(design, side, *args, module=WORKER):
    source = PROTOCOL / "sources" / side / "src"
    return (
        [design["environment"]["executable"], "-B", "-m", module, *map(str, args)],
        study.environment_for(source),
    )


def worker_json(design, side, *args, module=WORKER):
    command, env = worker_command(design, side, *args, module=module)
    return json.loads(subprocess.check_output(command, cwd=run.ROOT, env=env, timeout=600))


def verify_frozen_inputs(design):
    binding.require_no_ambient_options()
    binding.verify_harness(design["reference_harness"])
    if run.sha256_path(PROTOCOL / "case500.m") != design["case500_sha256"]:
        raise ValueError("The frozen PGLib input changed")
    for side, hashes in design["source_hashes"].items():
        study_binding.verify_source(PROTOCOL, side, hashes)


def check_binding(bound, design, *, schema=SCHEMA, protocol_sha256=None):
    digest = PROTOCOL_SHA256 if protocol_sha256 is None else protocol_sha256
    if (bound["schema"] != schema or bound["protocol_sha256"] != digest
            or bound["work"] != work(design) or bound["settings"] != design["settings"]
            or "predecessor" in bound):
        raise ValueError("Launch binding does not match the approved closeout protocol")
    admitted = design["eligibility_preflight"]
    if bound["layouts"].keys() != admitted.keys():
        raise ValueError("Missing source revision in entry receipts")
    for side, fixtures in admitted.items():
        if bound["layouts"][side].keys() != fixtures.keys():
            raise ValueError(f"Missing fixture in {side} entry receipts")
        for name, entry in bound["layouts"][side].items():
            approved = fixtures[name]["native"]
            if (set(entry) != set(approved) | {"layout_sha256"}
                    or any(entry[key] != value for key, value in approved.items())
                    or len(entry["layout_sha256"]) != 64):
                raise ValueError(f"Entry receipt differs from the approved preflight: {side}/{name}")


def bind(root):
    if root.exists():
        raise ValueError("Use a new empty closeout launch directory")
    source_bytes = protocol_bytes(PROTOCOL / "binding.json")
    design = json.loads(source_bytes)
    verify_frozen_inputs(design)
    frozen_harness = harness(design)
    layouts = {side: worker_json(design, side, "admit", side) for side in design["revisions"]}
    if harness(design) != frozen_harness:
        raise ValueError("Launcher changed during admission; bind again")
    bound = dict(schema=SCHEMA, protocol_sha256=PROTOCOL_SHA256, work=work(design),
                 settings=design["settings"], layouts=layouts, harness=frozen_harness, created_utc=run.utc())
    check_binding(bound, design)
    root.mkdir(exist_ok=False)
    # Publish the launch binding last. A partial archive cannot be authorized.
    with (root / RETAINED_PROTOCOL).open("xb") as stream:
        stream.write(source_bytes)
        stream.flush()
        os.fsync(stream.fileno())
    path = root / "binding.json"
    run.atomic_immutable_json(path, bound)
    return run.sha256_path(path)


def verify_execution(root, bound):
    design = archived_protocol(root)
    check_binding(bound, design)
    verify_frozen_inputs(design)
    if bound["harness"] != harness(design):
        raise ValueError("The bound launcher or reference helpers changed")
    worker_json(design, "combined", "verify-runtime", "combined")


def authorize(root, digest, approval, *, verify=verify_execution):
    if digest != run.sha256_path(root / "binding.json") or not approval or not approval.strip():
        raise ValueError("Provide the approved binding digest and owner approval reference")
    verify(root, run.read(root / "binding.json"))
    run.atomic_immutable_json(root / "authority.json", dict(
        binding_sha256=digest, owner_approval=approval.strip(), utc=run.utc(),
    ))


def verify_authority(root, digest):
    if (not (root / "authority.json").is_file()
            or (authority := run.read(root / "authority.json")).get("binding_sha256") != digest
            or not authority.get("owner_approval", "").strip()):
        raise ValueError("No matching closeout launch authority")


def command_for(root, directory, unit):
    return worker_command(archived_protocol(root), unit["revision"], "work", root, directory.name)


def execute(root, digest, *, resume, command=command_for, verify=verify_execution, **supervisor):
    def validate(bound):
        verify_authority(root, digest)
        verify(root, bound)
        if command is command_for and run.read_rss(os.getpid()) is None:
            raise ValueError("Required host RSS monitoring is unavailable")
        socp_start_study.recover_cleanup(root, resume=resume)

    return run.execute(root, digest, resume=resume, command_for=command, validate=validate,
                       journal_stop=True, **supervisor)


def status(root):
    return _status(root, archived_protocol(root))


def _status(root, design, *, check=check_binding, status_reader=run.status):
    check(run.read(root / "binding.json"), design)
    snapshot = status_reader(root)
    path = root / "outcome.json"
    if path.exists():
        snapshot["last_invocation_outcome"] = run.read(path)
    return snapshot


def report(root, *, read_design=archived_protocol, check=check_binding, status_reader=run.status):
    from . import study_report

    design = read_design(root)
    state = _status(root, design, check=check, status_reader=status_reader)
    comparisons = []
    for other in work(design):
        if other["revision"] != "combined":
            continue
        seeded = other["phase"] == "seeded"
        reference = f"{other['fixture']}:{other['repetition']}:{'combined' if seeded else 'baseline'}"
        ids = [reference, other["id"]]
        arms = [state["terminal"].get(key, {"disposition": "pending"}) for key in ids]
        dispositions = [arm["disposition"] for arm in arms]
        pair = dict(arms=ids, workflow="initialization" if seeded else "before_after",
                    dispositions=dispositions, comparable=False)
        if dispositions == ["accepted", "accepted"]:
            a, b = [run.check_publication(root / arm["path"], arm["phase"]) for arm in arms]
            metrics = [arm["metrics"] for arm in (a, b)]
            keys = ("native_options_sha256", "layout_sha256" if seeded else "start_sha256")
            if any(metrics[0][key] != metrics[1][key] for key in keys):
                raise ValueError(f"Published pair violates the matching contract: {ids}")
            pair.update(study_report.compare_physical_results(a, b, design["margins"]))
            pair["worker_seconds"] = [arm["worker_seconds"] for arm in arms]
            if pair["comparable"]:
                before, after = [m["build_to_extraction_seconds"] for m in metrics]
                pair["timing"] = study_report.timing(before, after, design["margins"])
                pair["before_over_after"] = before / after
        comparisons.append(pair)
    return {**state, "comparisons": comparisons}


def valid_root(path):
    root = path.resolve()
    if root.parent != run.RESULTS.resolve() or not root.name.startswith(PREFIX):
        raise ValueError(f"Use a {PREFIX}* directory under the ignored results folder")
    return root


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("bind", "authorize", "start", "resume", "stop", "status", "report"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--binding-sha256")
    parser.add_argument("--approval-reference")
    args = parser.parse_args()
    root = args.output.resolve() if args.action in {"status", "report"} else valid_root(args.output)
    if args.action == "bind":
        print(bind(root))
    elif args.action == "authorize":
        authorize(root, args.binding_sha256, args.approval_reference)
    elif args.action in {"start", "resume"}:
        verify_authority(root, args.binding_sha256)
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, run.supervise_signals)
        outcome = execute(root, args.binding_sha256, resume=args.action == "resume")
        print(outcome)
        if outcome not in {"complete", "operator_stop"}:
            raise SystemExit(1)
    elif args.action == "stop":
        check_binding(run.read(root / "binding.json"), archived_protocol(root))
        run.request_stop(root)
    else:
        print(json.dumps((report if args.action == "report" else status)(root), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
