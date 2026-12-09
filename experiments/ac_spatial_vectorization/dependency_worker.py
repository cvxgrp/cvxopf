"""Bound dependency-study subprocess: inventory, solver-free admission, and worker."""

from functools import partial
from importlib.metadata import distribution, distributions
import json
import os
from pathlib import Path
import sys

from . import dependency_6047, dependency_cohorts as cohorts, dependency_study as design
from . import run, study_binding, study_worker


def runtime():
    env = study_binding.native_environment()
    binary_suffixes = {".so", ".dylib", ".dll", ".pyd"}
    fixed_files = {}
    for name in ("numpy", "scipy"):
        dist = distribution(name)
        for entry in dist.files or ():
            if entry.suffix in binary_suffixes:
                fixed_files[f"{name}/{entry}"] = run.sha256_path(dist.locate_file(entry))
    return dict(
        **env, installed={d.metadata["Name"].lower(): d.version for d in distributions()},
        python_binary_sha256=run.sha256_path(Path(sys.executable).resolve()),
        fixed_numpy_scipy_binaries=fixed_files,
    )


def admit(root, side):
    records = study_worker.admissions(root, side)
    if side in {"combined", "baseline"}:
        records[design.WINDOW] = dependency_6047.admit(dependency_6047.load_fixture(), side)
    return records


def prepare(root, bound, req):
    wanted = bound["environment"]
    observed = {d.metadata["Name"].lower(): d.version for d in distributions()}
    if observed != wanted["installed"] or Path(sys.executable) != Path(wanted["executable"]):
        raise ValueError("Actual worker is not using the bound dependency environment")
    if req["fixture"] != design.WINDOW:
        return study_worker.prepare_sample(root, bound, req)

    fixture = dependency_6047.load_fixture()
    if fixture.provenance != bound["fixtures"][design.WINDOW]:
        raise ValueError("Actual hour-6047 input or causal start differs from the binding")

    def audit(build, result, native_status):
        named = {k: e.value for k, e in build.expressions.items()
                 if k in {"generator_cost", "storage_cost"} and e.is_scalar()}
        return dependency_6047.audit_result(fixture, result, native_status, named_costs=named)

    return partial(
        study_worker.publish_sample, kwargs={}, fixture=design.WINDOW, settings=bound["settings"],
        expected=bound["starts"][design.WINDOW][req["revision"]], build_factory=fixture.build,
        validate_build=fixture.verify_hourly_inputs, audit_result=audit,
    )


def main():
    action, *args = sys.argv[1:]
    if action == "runtime" and not args:
        print(json.dumps(runtime(), sort_keys=True))
    elif action == "admit" and len(args) == 2:
        print(json.dumps(admit(Path(args[0]), args[1]), allow_nan=False))
    elif action == "work" and len(args) == 4:
        root, directory, repetitions, fd = args
        root = Path(root).resolve()
        if Path(directory).name != directory or root.name not in design.STACKS:
            raise ValueError("Expected a supervised dependency-study attempt")
        # Only the bound worker process gets the supervisor's lifetime pipe.
        os.fstat(int(fd))
        cohorts.verify_authorized_comparison(root.parent, run.sha256_path(root.parent / "comparison.json"))
        study_worker.serve(
            root, root / "attempts" / directory, [int(i) for i in repetitions.split(",")],
            int(fd), check=cohorts.check_cohort, read_status=cohorts.cohort_status, prepare=prepare,
        )
    else:
        raise ValueError("Expected runtime, admit or a supervised work request")


if __name__ == "__main__":
    main()
