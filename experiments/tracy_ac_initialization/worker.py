"""Prospective admission or one authorized supervised Tracy worker."""

import json
import os
from pathlib import Path
import sys
from time import monotonic, sleep

import numpy as np

from experiments.ac_spatial_vectorization import binding, dependency_worker, run, socp_start_study, study
from experiments.ac_spatial_vectorization import socp_start_worker as ops, study_binding, study_worker as sw

from . import fixtures, runner


def runtime(root):
    study_binding.check_imports(root, "combined")
    env = dependency_worker.runtime()
    if any(env["packages"][key] != value for key, value in runner.UPGRADED.items()):
        raise ValueError(f"Expected the upgraded numerical stack: {runner.UPGRADED}")
    return dict(environment=env, clarabel=ops.clarabel_runtime())


def verify_build(build, kwargs, prepared, pair, ids):
    """Compare the built data to the original Stage A slice and ordered targets."""
    data = build.data
    window = slice(pair["start"], pair["stop"])
    for key, expected in {
        "load_p_source_mw": prepared.load_p_mw[window],
        "load_q_source_mvar": prepared.load_q_mvar[window],
        "nd_available": prepared.nd_available_mw[window],
        "storage_device_ids": ids,
        "storage_initial_soc": pair["initial_soc_mwh"],
        "storage_terminal_soc": pair["terminal_soc_mwh"],
        "storage_terminal_constraint": ["equality"] * len(ids),
        "load_device_ids": kwargs["df_load_p"].columns,
    }.items():
        np.testing.assert_array_equal(data[key], expected, err_msg=f"{pair['id']}: {key}")
    if (data["T"] != 24 or build.formulation != kwargs["formulation"]
            or build.numerical_preparation != kwargs["options"].numerical_preparation):
        raise ValueError("Wrong day length, formulation or preparation")


def admit_pair(prepared, pair, ids, settings):
    kwargs = fixtures.kwargs_for(prepared, pair, ids)
    donor = ops.donor_kwargs(kwargs)
    evidence = fixtures.physical_record(kwargs)
    if evidence != fixtures.physical_record(donor):
        raise ValueError("AC and SOCP do not share the exact same physical inputs")
    _, _, _, receipt = sw.measure(
        kwargs, "combined", settings["pair_options"], admission=True,
        check_handoff=lambda _: None,
        validate_build=lambda build: verify_build(build, kwargs, prepared, pair, ids),
    )
    verify_build(sw.build_model(donor), donor, prepared, pair, ids)
    return dict(inputs=evidence, signature=receipt["signature"])


def admit(root):
    build_runtime = runtime(root)
    hashes = runner.input_hashes()
    prepared = fixtures.e3_prepared.verified_inputs()
    sampling = fixtures.sample(prepared.batteries)
    ids = sampling["storage_device_ids"]
    records = {}
    settings = runner.settings()
    for name, pairs in sampling["batches"].items():
        case_records = {}
        for pair in pairs:
            key = pair["id"]
            case_records[key] = (case_records[pair["repeat_of"]] if "repeat_of" in pair else
                                 admit_pair(prepared, pair, ids, settings))
        records[name] = case_records
    if hashes != runner.input_hashes():
        raise ValueError("Tracy input files changed during admission")
    paths = (Path(__file__), runner.HERE / "PLAN.md", run.HERE / "settings.example.json")
    harness = dict(binding.harness_sources())
    harness.update({p.relative_to(run.ROOT).as_posix(): run.sha256_path(p) for p in paths})
    return dict(**build_runtime, sampling=sampling, fixtures=records, inputs=hashes, harness=harness)


def live_request(root, directory, bound, digest):
    req = run.read(directory / "request.json")
    # The supervisor just reconstructed this prefix under the lifetime lock.
    # Use it only for this launch handoff; recheck the chosen donor publication.
    state = run.read(root / "progress.json")
    unit = state["pending"][0]
    ordinal = len(state["attempts"]) + 1
    limits = bound["settings"]["limits"]
    allowance = run.reservation_limit(limits, state["worker_seconds"])
    deadline = monotonic() + 5
    while not (directory / "launch.json").exists() and monotonic() < deadline:
        sleep(.01)
    if (state["binding_sha256"] != digest or allowance <= 0
            or req != dict(**unit, ordinal=ordinal, binding_sha256=digest, reserved_wall_seconds=allowance)
            or directory != root / "attempts" / f"attempt-{ordinal:06d}"
            or (directory / "supervision.json").exists()
            or run.read(directory / "launch.json")["pid"] != os.getpid()):
        raise ValueError("Worker has no matching live reservation")
    return req, state


def serve(root, directory, fd):
    os.fstat(fd)
    sw.watch_supervisor(fd)
    bound, sampling, pairs = runner.read_batch(root)
    digest = run.sha256_path(root / "binding.json")
    study.verify_authority(root, digest)
    runner.require_pilot(root)
    if Path(sys.executable) != Path(bound["environment"]["executable"]):
        raise ValueError("Worker is not using the bound upgraded interpreter")
    study_binding.check_imports(root.parent, "combined")
    if any(os.environ.get(k) != v for k, v in study.THREADS.items()):
        raise ValueError("Worker is not using the bound one-thread environment")
    req, state = live_request(root, directory, bound, digest)

    def phase(name):
        run.atomic_json(directory / "phase.json", dict(phase=name, utc=run.utc()))

    phase("validate_day_and_endpoints")
    pair = next(pair for pair in pairs if pair["id"] == req["fixture"])
    prepared = fixtures.e3_prepared.verified_inputs()
    kwargs = fixtures.kwargs_for(prepared, pair, sampling["storage_device_ids"])
    if fixtures.physical_record(kwargs) != bound["fixtures"][pair["id"]]["inputs"]:
        raise ValueError("Worker did not reconstruct the admitted day and endpoints")
    if req["phase"] == "donor":
        if ops.clarabel_runtime() != bound["clarabel"]:
            raise ValueError("Actual donor CLARABEL binary or solver settings changed")
        ops.measure_donor(directory, req, kwargs, phase)
    else:
        donor = ref = None
        if req["phase"] == "seeded":
            donor_id = socp_start_study.unit_id(req["fixture"], "donor")
            donor_dir = root / state["terminal"][donor_id]["path"]
            donor = run.check_publication(donor_dir, "donor")
            ref = socp_start_study.donor_reference(root, donor_dir)
        ops.measure_ac(directory, req, bound, kwargs, None, phase, donor=donor, donor_ref=ref)


def main():
    action, root, *args = sys.argv[1:]
    root = Path(root).resolve()
    if action in {"admit", "runtime"} and not args:
        print(json.dumps((admit if action == "admit" else runtime)(root), allow_nan=False))
    elif action == "work" and len(args) == 2:
        attempt, fd = args
        if Path(attempt).name != attempt:
            raise ValueError("Invalid attempt directory")
        serve(root, root / "attempts" / attempt, int(fd))
    else:
        raise ValueError("Expected admission, runtime inventory, or supervised work")


if __name__ == "__main__":
    main()
