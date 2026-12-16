"""Bounded Arizona pilot. Each arm is one immutable, separately supervised attempt."""

import argparse
from dataclasses import dataclass, replace
import fcntl
from hashlib import sha256
import os
from pathlib import Path
import signal
import sys
from time import monotonic

import numpy as np

from experiments.ac_spatial_vectorization import binding, run, worker
from experiments.numerical_preparation.audit import serializable
from . import inputs, snapshots

HERE = Path(__file__).resolve().parent
ROOT = HERE / "results" / "day001"
ARMS = ("generator", "short", "long")
SETTINGS = dict(
    max_iter=3000,
    max_wall_time=480.0,
    tol=1e-7,
    bound_relax_factor=0.0,
    mu_strategy="adaptive",
)
LIMITS = dict(wall_seconds=600, rss_mib=16384, poll_seconds=0.5)
THREADS = {**run.THREADS, "NUMEXPR_NUM_THREADS": "1"}


@dataclass(frozen=True)
class Study:
    root: Path
    arms: tuple[str, ...]
    settings: dict
    limits: dict
    weekly: bool = False
    eia: bool = False
    throughput: bool = False
    lossy: bool = False
    cyclic: bool = False
    summer: bool = False


DAY = Study(ROOT, ARMS, SETTINGS, LIMITS)
WEEK = Study(
    HERE / "results" / "week001",
    ("short",),
    dict(SETTINGS, max_wall_time=900.0),
    dict(LIMITS, wall_seconds=1050, rss_mib=20480),
    weekly=True,
)
WEEK_LONG = replace(WEEK, arms=("long",))
EIA_WEEK = replace(
    WEEK, root=HERE / "results" / "week002", arms=("short", "long"), eia=True
)
PRICING_WEEK = replace(
    WEEK, root=HERE / "results" / "week003", eia=True, throughput=True
)
LOSSY_WEEK = replace(PRICING_WEEK, root=HERE / "results" / "week004", lossy=True)
CYCLIC_WEEK = replace(LOSSY_WEEK, root=HERE / "results" / "week005", cyclic=True)
SUMMER_WEEK = replace(CYCLIC_WEEK, root=HERE / "results" / "week006", summer=True)
TIGHT_WEEK = replace(
    SUMMER_WEEK,
    root=HERE / "results" / "week007",
    settings=dict(SUMMER_WEEK.settings, constr_viol_tol=1e-7),
)
COUNTY_WEEK = replace(TIGHT_WEEK, root=HERE / "results" / "week008")
SOLAR_WEEK = replace(COUNTY_WEEK, root=HERE / "results" / "week009")


def revised_fleet(model, *, throughput=False):
    """Record the two site-based overrides and #75's duration sensitivity."""
    from .day_model import BATTERY_IDS, battery_capacity_mwh

    ratings = {}
    for key in BATTERY_IDS:
        unit = model["gen"][str(key)]
        ratings[str(key)] = 30 if key == 51 else unit["pmax"] * model["baseMVA"]
    if sum(ratings.values()) != 866:
        raise ValueError("unexpected revised fleet power")
    fleet = dict(
        site_assumptions={"51": "64426/WILBA", "60": "141/AFSB1"},
        sensitivity_id=75,
        symmetric_mw=ratings,
        capacity_mwh={
            arm: dict(
                zip(
                    map(str, BATTERY_IDS),
                    battery_capacity_mwh(arm, eia=True).tolist(),
                    strict=True,
                )
            )
            for arm in EIA_WEEK.arms
        },
        reactive_bounds_and_discharge_bids="unchanged GridSFM",
    )
    if throughput:
        del fleet["reactive_bounds_and_discharge_bids"]
        fleet.update(reactive_bounds="unchanged GridSFM", throughput_usd_per_mwh=0.01)
    return fleet


def pricing_reference(current):
    """Only the bid, study roster, local implementation and venv path can differ."""
    folder = EIA_WEEK.root / "short"
    artifacts = accepted(folder)["artifacts"]
    request = run.read(folder / "request.json")
    old = request["identity"]
    expected = dict(current, arms=["short", "long"])
    expected.pop("pricing_reference", None)
    fleet = current["fleet"].copy()
    if (
        fleet.pop("throughput_usd_per_mwh") != 0.01
        or fleet.pop("reactive_bounds") != "unchanged GridSFM"
    ):
        raise ValueError("wrong pricing convention")
    expected["fleet"] = dict(
        fleet, reactive_bounds_and_discharge_bids="unchanged GridSFM"
    )
    # Recreating a venv can change the executable path. Keep all versions,
    # platform, loaded IPOPT library and native extension hashes binding.
    expected["environment"] = dict(
        current["environment"], executable=old["environment"]["executable"]
    )
    if (
        artifacts["request.json"]
        == "78813878ab7eea8a7b073005f0cda1e0b934790e23b81ea185fa26c10d762149"
    ):
        if (
            artifacts["point.json.gz"]
            != "939a52eff44eed9482ca00bd177be52b25a10c91a1920933224cc8992072ccd2"
        ):
            raise ValueError("changed historical pricing control")
        expected["files"] = current["files"].copy()
        for name in ("day_run.py", "day_model.py", "day_audit.py"):
            path = str((HERE / name).relative_to(run.ROOT))
            expected["files"][path] = old["files"][path]
    if request["arm"] != "short" or old != expected:
        raise ValueError(
            "pricing control inputs, settings, environment or source differ"
        )
    return artifacts


def ideal_reference(current):
    """Require the identical throughput-priced week before adding losses."""
    from .day_model import LOSS_PARAMETERS

    expected = current.copy()
    expected.pop("ideal_reference", None)
    if expected.pop("battery_losses") != LOSS_PARAMETERS:
        raise ValueError("unexpected battery loss parameters")
    return _matched_reference(
        PRICING_WEEK,
        expected,
        "03772b07df95edff86c0c9c6dbbb4eb124b1f7ebf7d6f98666adbe3a77ef1a6d",
        "f194bd5f9ddf64c5ed96a6bb7c2a6a4aeb17f8b99edbe86b22ece5ddc7031092",
    )


def fixed_reference(current):
    """Match the fixed-half lossy week apart from the boundary condition."""
    expected = current.copy()
    expected.pop("fixed_reference", None)
    if expected.pop("energy_boundary") != "free_cyclic_per_battery":
        raise ValueError("unexpected energy boundary")
    return _matched_reference(
        LOSSY_WEEK,
        expected,
        "343ff5c9b6308e99b83892239986ee3d12993c56080b9820de18f280c89ec943",
        "1b385e7d47a92ce39d98606c23942c1257ee82bad043e62df5ed5b39e8dc822c",
    )


def _matched_reference(study, expected, request_hash, point_hash):
    folder = study.root / "short"
    artifacts = accepted(folder)["artifacts"]
    request = run.read(folder / "request.json")
    old = request["identity"]
    # Only the known historical pair predates this experiment-local option.
    # A freshly built pair uses identical sources on both sides.
    if artifacts["request.json"] == request_hash:
        if artifacts["point.json.gz"] != point_hash:
            raise ValueError("changed historical control")
        expected["files"] = expected["files"].copy()
        for name in ("day_run.py", "day_model.py", "day_audit.py"):
            path = str((HERE / name).relative_to(run.ROOT))
            expected["files"][path] = old["files"][path]
    if request["arm"] != "short" or expected["arms"] != ["short"] or old != expected:
        raise ValueError(
            "weekly reference inputs, settings, environment or source differ"
        )
    return artifacts


def week_reference(root, current):
    """Bind the accepted control and require a matched weekly comparison."""
    folder = root / "short"
    if not (folder / "supervision.json").is_file():
        raise ValueError("the sensitivity requires an accepted short week")
    artifacts = accepted(folder)["artifacts"]
    original = run.read(folder / "request.json")["identity"]
    expected = dict(current, arms=["short"])
    # Only the original pilot, verified before adding the long arm, predates
    # these three experiment-local edits. Fresh pairs use identical sources.
    if artifacts["request.json"] == (
        "6831d63bb8253dd82ed50004b81c41d1db1e57d5f6faaae7add775e9adc370e2"
    ):
        if artifacts["point.json.gz"] != (
            "ea2175d343a2605e4e367fc14bcd305046780cc1fa649d61105a4f0d05b64a2b"
        ):
            raise ValueError("changed historical weekly solution")
        expected["files"] = current["files"].copy()
        for name in ("day_run.py", "day_model.py", "day_audit.py"):
            path = str((HERE / name).relative_to(run.ROOT))
            expected["files"][path] = original["files"][path]
    if original != expected:
        raise ValueError("short week inputs, settings, environment or source differ")
    return artifacts


def summer_reference(current):
    """Match the archived cyclic control before applying summer limits."""
    expected = current.copy()
    expected.pop("cyclic_reference", None)
    expected.pop("combined_cycle_mw", None)
    expected["files"] = current["files"].copy()
    for name in ("summer.py", "BLOCKS.json"):
        expected["files"].pop(
            str((HERE / "generator_sources" / name).relative_to(run.ROOT)), None
        )
    return _matched_reference(
        CYCLIC_WEEK,
        expected,
        "0a2681bbbed5d1b4e581cce6d44cc76adbbf9d942e1625d722caa170fc81ba07",
        "3738289fc6d6eb42033c213ed30f5f14400f984e19b5d7095a04f390b9bc5881",
    )


def case_data(study=DAY):
    from .day_inputs import load_day

    model = snapshots.load_model("16h")
    if study == SOLAR_WEEK:
        from .solar_inputs import load_solar_week

        profiles = load_solar_week()
    elif study == COUNTY_WEEK:
        from .county_inputs import load_county_week

        profiles = load_county_week()
    elif study.weekly:
        from .week_inputs import load_week

        profiles = load_week()
    else:
        profiles = load_day()
    reactors = snapshots.reconstruct_reactors(model)
    if study.summer:
        from .generator_sources import summer

        model = summer.apply(model)
    return model, reactors, profiles


def tight_identity():
    """Bind the exact rejected week006 as a diagnostic reference, not a pass."""
    folder = SUMMER_WEEK.root / "short"
    result_hash = run.sha256_path(folder / "result.json")
    if (
        result_hash
        != "b685b1d591da98aa71c9aac14f60e398f6c42073745cd1ad0e43da97af7878d2"
    ):
        raise ValueError("expected the original week006 audit rejection")
    rejected = run.read(folder / "result.json")
    for filename, digest in rejected["artifacts"].items():
        if run.sha256_path(folder / filename) != digest:
            raise ValueError(f"changed week006 artifact: {filename}")
    prior = run.read(folder / "request.json")["identity"]
    current = identity(SUMMER_WEEK)
    # The only source change is the new mode in this runner.
    runner = str(Path(__file__).resolve().relative_to(run.ROOT))
    files = {**prior["files"], runner: current["files"][runner]}
    if current != dict(prior, files=files):
        raise ValueError("summer model, environment or execution settings differ")
    if TIGHT_WEEK.settings != dict(prior["ipopt"], constr_viol_tol=1e-7):
        raise ValueError("only constr_viol_tol may change")
    return dict(current, ipopt=TIGHT_WEEK.settings, week006_result_sha256=result_hash)


def tight_control():
    """Bind the accepted week007 point; only this runner gained a county option."""
    folder = TIGHT_WEEK.root / "short"
    result = accepted(folder)
    if run.sha256_path(folder / "result.json") != (
        "1aba8ab1fa78d49e80ff10027c58574962156ac08bedda168c9d5c0ed37759ff"
    ):
        raise ValueError("expected the original accepted week007")
    current = tight_identity()
    old = run.read(folder / "request.json")["identity"]
    runner = str(Path(__file__).resolve().relative_to(run.ROOT))
    if current != dict(old, files={**old["files"], runner: current["files"][runner]}):
        raise ValueError("week007 model, environment or settings changed")
    return current, result["artifacts"]


def county_identity():
    from . import county_inputs

    current, reference = tight_control()
    if COUNTY_WEEK != replace(TIGHT_WEEK, root=COUNTY_WEEK.root):
        raise ValueError("county comparison changed study settings")
    profiles = case_data(COUNTY_WEEK)[2]
    arrays = profiles["array_sha256"]
    if arrays["solar_pu"] != current["arrays"]["solar_pu"] or any(
        arrays[k] == current["arrays"][k] for k in ("pd_mw", "qd_mvar")
    ):
        raise ValueError("expected changed P/Q loads only")
    for path in (Path(county_inputs.__file__), county_inputs.FROZEN, county_inputs.MAP):
        current["files"][str(path.relative_to(run.ROOT))] = run.sha256_path(path)
    return dict(current, arrays=arrays, week007_reference=reference)


def county_control():
    """Accept the original week008 runner only for its exact archived result."""
    folder = COUNTY_WEEK.root / "short"
    result = accepted(folder)
    request = run.read(folder / "request.json")
    current = county_identity()
    expected = current
    if run.sha256_path(folder / "result.json") == (
        "ca270534a71147c0b426e5199dfb537b937f48115f196637cae3d6fb662d8f46"
    ):
        files = current["files"].copy()
        files[str(Path(__file__).resolve().relative_to(run.ROOT))] = (
            "6b3471d179fe5068bab920656d93323416f931c296876eb987e41ec0ce1c12dc"
        )
        expected = dict(current, files=files)
    if request["arm"] != "short" or request["identity"] != expected:
        raise ValueError("changed county comparison")
    return current, result["artifacts"]


def solar_identity():
    """Change only the solar caps, with the same county loads and device order."""
    from .county_inputs import digest

    current, reference = county_control()
    if SOLAR_WEEK != replace(COUNTY_WEEK, root=SOLAR_WEEK.root):
        raise ValueError("solar comparison changed study settings")
    control = case_data(COUNTY_WEEK)[2]
    profiles = case_data(SOLAR_WEEK)[2]
    if profiles.keys() != control.keys() or any(
        not np.array_equal(profiles[k], control[k])
        for k in control.keys() - {"solar_pu", "array_sha256"}
    ):
        raise ValueError("solar comparison changed county loads, IDs or hours")
    arrays = {k: digest(profiles[k]) for k in current["arrays"]}
    if (
        arrays != profiles["array_sha256"]
        or arrays["solar_pu"] == current["arrays"]["solar_pu"]
        or arrays != dict(current["arrays"], solar_pu=arrays["solar_pu"])
    ):
        raise ValueError("expected changed solar availability only")
    files = current["files"].copy()
    for path in (HERE / "solar_inputs.py", HERE / "SOLAR_INPUTS.json"):
        files[str(path.relative_to(run.ROOT))] = run.sha256_path(path)
    return dict(current, files=files, arrays=arrays, week008_reference=reference)


def identity(study=DAY):
    """Hash code actually in scope, not unrelated worktree state."""
    if study == SOLAR_WEEK:
        return solar_identity()
    if study == COUNTY_WEEK:
        return county_identity()
    if study == TIGHT_WEEK:
        return tight_identity()
    binding.require_no_ambient_options()
    if (
        Path(worker.ac_problem.__file__).resolve()
        != run.ROOT / "src/cvxopf/ac_problem.py"
    ):
        raise ValueError("CVXOPF is not imported from this checkout")
    model, reactors, day = case_data(study)
    files = [
        HERE / name
        for name in (
            "inputs.py",
            "adapter.py",
            "morning.py",
            "shunts.py",
            "replay.py",
            "snapshots.py",
            "snapshot_audit.py",
            "DAY_INPUTS.json",
            "day_inputs.py",
            "day_model.py",
            "day_run.py",
            "day_audit.py",
        )
    ]
    if study.weekly:
        files.extend([HERE / "week_inputs.py", HERE / "WEEK_INPUTS.json"])
    files.extend((run.ROOT / "src/cvxopf").rglob("*.py"))
    files.extend(Path(module.__file__) for module in (binding, run, worker))
    files.extend(
        run.ROOT / n
        for n in (
            "experiments/case118_annual_hierarchy/streaming_schema.py",
            "experiments/case118_annual_hierarchy/run_s4.py",
            "experiments/numerical_preparation/audit.py",
        )
    )
    record = dict(
        arms=list(study.arms),
        ipopt=study.settings,
        resources=study.limits,
        threads=THREADS,
        environment=binding.environment(),
        grid_revision=inputs.REVISION,
        models={"16h": inputs.SHA256[inputs.MODEL], "04h": snapshots.SHA04},
        ids={k: sorted(model[k], key=int) for k in ("gen", "bus", "branch")},
        reactors={str(k): v for k, v in reactors.items()},
        hours=list(day["utc_start"]),
        arrays={
            k: sha256(np.asarray(day[k], dtype="<f8").tobytes()).hexdigest()
            for k in ("pd_mw", "qd_mvar", "solar_pu")
        },
        files={str(p.relative_to(run.ROOT)): run.sha256_path(p) for p in files},
    )
    if study == WEEK_LONG:
        record["short_reference"] = week_reference(study.root, record)
    if study.eia:
        record["fleet"] = revised_fleet(model, throughput=study.throughput)
    if study.throughput:
        record["pricing_reference"] = pricing_reference(record)
    if study.lossy:
        from .day_model import LOSS_PARAMETERS

        record["battery_losses"] = LOSS_PARAMETERS.copy()
        record["ideal_reference"] = ideal_reference(record)
    if study.cyclic:
        record["energy_boundary"] = "free_cyclic_per_battery"
        record["fixed_reference"] = fixed_reference(record)
    if study.summer:
        from .generator_sources import summer

        record["cyclic_reference"] = summer_reference(record)
        for path in (Path(summer.__file__), summer.BLOCKS):
            record["files"][str(path.relative_to(run.ROOT))] = run.sha256_path(path)
        record["combined_cycle_mw"] = summer.summer_limits(snapshots.load_model("16h"))
    return record


def fresh_build(arm, data, study=DAY):
    from .day_model import build_day, build_week

    build = (
        build_week(
            arm,
            *data,
            eia=study.eia,
            throughput=study.throughput,
            lossy=study.lossy,
            cyclic=study.cyclic,
        )
        if study.weekly
        else build_day(arm, *data)
    )
    if not build.prob.is_dnlp() or build.temporal_assembly != "vectorized":
        raise ValueError("unexpected AC representation")
    leaves = build.prob.variables()
    if len({v.name() for v in leaves}) != len(leaves):
        raise ValueError("ambiguous primal names")
    return build


def verify_week_starts(root):
    compare_starts(root / "short", root / "long")


def compare_starts(first, second, *, tight=False):
    """Compare coordinates in solver order, not process-local CVXPY IDs."""
    a, b = (run.read(folder / "start.json.gz") for folder in (first, second))
    for key in ("native_add_options", "explicit_adapter_options", "fixed"):
        expected = a[key]
        if tight and key != "fixed":
            if "constr_viol_tol" in expected:
                raise ValueError("unexpected explicit constraint tolerance in week006")
            expected = dict(expected, constr_viol_tol=1e-7)
        if expected != b[key]:
            raise ValueError(f"weekly IPOPT settings differ: {key}")

    def layout(receipt):
        return [
            (v["name"], v["shape"], v["start"], v["stop"])
            for v in receipt["full_canonical_layout"]
        ]

    if layout(a) != layout(b) or not np.array_equal(a["x0"], b["x0"]):
        raise ValueError("weekly IPOPT starting coordinates differ")


def do_work(root, arm, fd, study=DAY):
    """Run inside the existing supervisor's thread-controlled child."""
    worker.watch_supervisor(fd)
    folder = root / arm
    request = run.read(folder / "request.json")
    if (
        arm not in study.arms
        or request["arm"] != arm
        or request["identity"] != identity(study)
        or any(os.environ.get(k) != v for k, v in THREADS.items())
    ):
        raise ValueError("worker mismatch")
    if {p.name for p in folder.iterdir()} - {
        "request.json",
        "launch.json",
        "worker.log",
        "resources.jsonl",
    }:
        raise ValueError("used attempt")
    data = case_data(study)
    started = monotonic()

    def phase(name):
        run.atomic_json(folder / "phase.json", dict(utc=run.utc(), phase=name))

    phase("build")
    build = fresh_build(arm, data, study)
    metrics = dict(build_seconds=monotonic() - started)
    index = study.arms.index(arm)

    def capture(*args):
        receipt = worker.start_receipt(*args)
        run.atomic_gzip_json(
            folder / "start.json.gz", serializable(dict(iteration=index, **receipt))
        )
        if study.weekly and arm == "long":
            verify_week_starts(root)
        if study == SOLAR_WEEK:
            compare_starts(COUNTY_WEEK.root / "short", folder)
        elif study == COUNTY_WEEK:
            compare_starts(TIGHT_WEEK.root / "short", folder)
        elif study == TIGHT_WEEK:
            compare_starts(SUMMER_WEEK.root / "short", folder, tight=True)
        elif study.summer:
            compare_starts(CYCLIC_WEEK.root / "short", folder)
        elif study.cyclic:
            compare_starts(LOSSY_WEEK.root / "short", folder)
        elif study.lossy:
            compare_starts(PRICING_WEEK.root / "short", folder)
        elif study.throughput:
            compare_starts(EIA_WEEK.root / "short", folder)
        phase("ipopt")

    began = monotonic()
    phase("compile")
    metrics.update(worker.solve(build, study.settings, capture))
    metrics.update(solve_seconds=monotonic() - began, status=build.prob.status)
    run.atomic_immutable_json(folder / "solver.json", metrics)
    outcome = "native_rejection"
    audit = None
    if metrics["native_status"] == 0 and metrics["status"] == "optimal":
        from .day_audit import audit_day

        phase("archive")
        began = monotonic()
        primal = {v.name(): v.value for v in build.prob.variables()}
        cost = float(build.prob.value)
        run.atomic_gzip_json(
            folder / "point.json.gz",
            serializable(dict(iteration=index, primal=primal, cost=cost)),
        )
        metrics["archive_seconds"] = monotonic() - began
        phase("audit")
        began = monotonic()
        audit = audit_day(
            arm,
            *data,
            build,
            primal,
            cost,
            eia=study.eia,
            throughput=study.throughput,
            lossy=study.lossy,
            cyclic=study.cyclic,
        )
        metrics["audit_seconds"] = monotonic() - began
        outcome = "audit_rejection" if audit["failed"] else "accepted"
    phase(outcome)
    artifacts = {
        p.name: run.sha256_path(p)
        for p in (
            folder / k
            for k in ("request.json", "start.json.gz", "solver.json", "point.json.gz")
        )
        if p.exists()
    }
    run.atomic_immutable_json(
        folder / "result.json",
        serializable(
            dict(
                arm=arm,
                outcome=outcome,
                metrics=metrics,
                audit=audit,
                artifacts=artifacts,
            )
        ),
    )


def accepted(folder):
    """A result alone is not evidence of normal worker completion."""
    sup = run.read(folder / "supervision.json")
    if (
        sup["disposition"] != "exited"
        or sup["returncode"] != 0
        or not sup["child_reaped"]
        or not sup["samples"]
    ):
        raise ValueError(
            f"{folder.name}: worker did not finish cleanly: {sup['disposition']}"
        )
    result = run.read(folder / "result.json")
    if (
        result["outcome"] != "accepted"
        or result["arm"] != folder.name
        or result["metrics"]["native_status"] != 0
        or result["metrics"]["status"] != "optimal"
        or result["audit"]["failed"]
    ):
        raise ValueError(f"{folder.name}: {result['outcome']}")
    for name in ("request.json", "start.json.gz", "solver.json", "point.json.gz"):
        if result["artifacts"][name] != run.sha256_path(folder / name):
            raise ValueError(f"changed artifact {name}")
    return result


def read_point(folder):
    raw = run.read(folder / "point.json.gz")
    return {k: np.asarray(v, dtype=float) for k, v in raw["primal"].items()}, raw[
        "cost"
    ]


def embed_short(primal, *, eia=False):
    """Translate every stored-energy boundary, leaving every injection untouched."""
    from .day_model import BATTERY_IDS

    change = {75: 150.0} if eia else {51: 150.0, 60: 37.5, 75: 150.0}
    shift = np.array([change.get(k, 0) for k in BATTERY_IDS])
    if np.sum(shift) != (150.0 if eia else 337.5):
        raise ValueError("unexpected anonymous unit IDs")
    return {**primal, "E_mwh": primal["E_mwh"] + shift[:, None]}


def check_point(folder, *, mapped=False, study=DAY):
    from .day_audit import audit_day

    result = accepted(folder)
    primal, cost = read_point(folder)
    arm = folder.name
    if mapped:
        if arm != "short":
            raise ValueError("only the short arm may be embedded")
        primal, arm = embed_short(primal, eia=study.eia), "long"
    data = case_data(study)
    if study.eia and run.read(folder / "request.json")["identity"][
        "fleet"
    ] != revised_fleet(data[0], throughput=study.throughput):
        raise ValueError("incorrect revised fleet")
    check = audit_day(
        arm,
        *data,
        fresh_build(arm, data, study),
        primal,
        cost,
        eia=study.eia,
        throughput=study.throughput,
        lossy=study.lossy,
        cyclic=study.cyclic,
    )
    if check["failed"] or abs(check["cost"] - result["audit"]["cost"]) > max(
        0.01, abs(cost) * 1e-7
    ):
        raise ValueError(
            f"offline check failed: {arm}, mapped={mapped}: {check['failed']}"
        )
    return check


def launch(root, arm, lock_fd, study):
    flag = "--week-long" if study == WEEK_LONG else "--week"
    if study.eia:
        flag = "--week-eia"
    if study.throughput:
        flag = "--week-pricing"
    if study.lossy:
        flag = "--week-lossy"
    if study.cyclic:
        flag = "--week-cyclic"
    if study.summer:
        flag = "--week-summer"
    if study == TIGHT_WEEK:
        flag = "--week-summer-tight"
    if study == COUNTY_WEEK:
        flag = "--week-county"
    if study == SOLAR_WEEK:
        flag = "--week-solar"
    cmd = [
        sys.executable,
        "-u",
        "-m",
        "experiments.gridsfm_arizona.day_run",
        *([flag] if study.weekly else []),
        "_worker",
        arm,
    ]
    return run.supervise(
        cmd,
        root / arm,
        root,
        study.limits,
        {**os.environ, **THREADS},
        lock_fd,
        journal_stop=True,
    )


def advance(root, current, lock_fd, study=DAY):
    """One invocation advances one arm. Recover status from the accepted prefix."""
    for i, arm in enumerate(study.arms):
        folder = root / arm
        if folder.exists():
            if not (folder / "supervision.json").is_file():
                raise ValueError(
                    f"{arm}: incomplete attempt, retained without credit; stop"
                )
            accepted(folder)
            if run.read(folder / "request.json")["identity"] != current:
                raise ValueError("execution identity changed; stop")
            continue
        if any((root / name).exists() for name in study.arms[i + 1 :]):
            raise ValueError("out-of-order history")
        if study == SOLAR_WEEK:
            check_point(COUNTY_WEEK.root / "short", study=COUNTY_WEEK)
        elif study == COUNTY_WEEK:
            check_point(TIGHT_WEEK.root / "short", study=TIGHT_WEEK)
        elif study.summer:
            check_point(CYCLIC_WEEK.root / "short", study=CYCLIC_WEEK)
        elif study.cyclic:
            fixed, mapped = cyclic_control()
            run.atomic_json(
                root / "embedded.json",
                serializable(
                    dict(
                        reference=current["fixed_reference"],
                        original_cost=fixed["cost"],
                        audit=mapped,
                    )
                ),
            )
        elif study.lossy:
            check_point(PRICING_WEEK.root / "short", study=PRICING_WEEK)
        elif study.throughput:
            control, repriced = pricing_control()
            run.atomic_json(
                root / "repriced.json",
                serializable(
                    dict(
                        reference=current["pricing_reference"],
                        original_cost=control["cost"],
                        audit=repriced,
                    )
                ),
            )
        if arm == "long":
            if study.weekly:
                check_point(root / "short", study=study if study.eia else WEEK)
            check = check_point(root / "short", mapped=True, study=study)
            run.atomic_json(
                root / "embedded.json",
                serializable(
                    dict(
                        source_sha256=run.sha256_path(root / "short" / "point.json.gz"),
                        audit=check,
                    )
                ),
            )
            print(
                "Short mapped into long and verified at cost", check["cost"], flush=True
            )
        folder.mkdir()
        run.atomic_immutable_json(
            folder / "request.json",
            dict(
                identity=current,
                arm=arm,
                utc=run.utc(),
                head=binding.git("rev-parse", "HEAD").decode().strip(),
                local_status=binding.git(
                    "status",
                    "--short",
                    "--",
                    "src/cvxopf",
                    "experiments/gridsfm_arizona",
                ).decode(),
            ),
        )
        print("Launching", arm, flush=True)
        launch(root, arm, lock_fd, study)
        result = accepted(folder)
        print(arm, "accepted", result["audit"]["cost"], flush=True)
        return arm
    print("All arms already accepted; nothing to launch.")
    return None


def status(root, study=DAY):
    for arm in study.arms:
        path = root / arm
        if not path.exists():
            print(arm, "unstarted")
        elif (path / "supervision.json").exists():
            sup = run.read(path / "supervision.json")
            try:
                accepted(path)
            except (ValueError, OSError, KeyError, TypeError) as exc:
                print(arm, "not accepted:", exc)
            else:
                print(arm, "accepted", run.read(path / "result.json")["audit"]["cost"])
            print(
                "  wall s:",
                sup["worker_seconds"],
                "sampled peak MiB:",
                sup["peak_rss_mib"],
            )
        else:
            print(
                arm,
                "no recorded exit",
                run.read(path / "phase.json") if (path / "phase.json").exists() else "",
            )


def verify_revised_pair(root):
    """Reconstruct both weeks and the unchanged short dispatch in the larger box."""
    short = accepted(root / "short")
    accepted(root / "long")
    requests = [
        run.read(root / arm / "request.json")["identity"] for arm in EIA_WEEK.arms
    ]
    if requests[0] != requests[1]:
        raise ValueError("revised weekly inputs, sources or settings differ")
    if (
        run.read(root / "embedded.json")["source_sha256"]
        != short["artifacts"]["point.json.gz"]
    ):
        raise ValueError("revised weekly reference mismatch")
    verify_week_starts(root)
    control = check_point(root / "short", study=EIA_WEEK)
    mapped = check_point(root / "short", mapped=True, study=EIA_WEEK)
    long = check_point(root / "long", study=EIA_WEEK)
    return control, mapped, long


def pricing_control():
    """Hold the complete accepted point fixed and change only its price."""
    from .day_audit import audit_day
    from .day_model import BATTERY_IDS

    folder = EIA_WEEK.root / "short"
    control = check_point(folder, study=EIA_WEEK)
    primal, _ = read_point(folder)
    discharge_bids = sum(control["cost_by_generator"][str(k)] for k in BATTERY_IDS)
    fee = 0.01 * (control["battery_charge_mwh"] + control["battery_discharge_mwh"])
    cost = control["cost"] - discharge_bids + fee
    data = case_data(PRICING_WEEK)
    graph = fresh_build("short", data, PRICING_WEEK)
    check = audit_day("short", *data, graph, primal, cost, eia=True, throughput=True)
    if check["failed"] or abs(check["cost"] - cost) > 0.01:
        raise ValueError(f"fixed schedule repricing failed: {check['failed']}")
    return control, check


def verify_pricing_pair():
    """Replay archived inputs and checked starts without requiring a live solver."""
    folder = PRICING_WEEK.root / "short"
    accepted(folder)
    request = run.read(folder / "request.json")
    current = request["identity"]
    if (
        request["arm"] != "short"
        or current["arms"] != ["short"]
        or (current["pricing_reference"] != pricing_reference(current))
    ):
        raise ValueError("pricing reference mismatch")
    compare_starts(EIA_WEEK.root / "short", folder)
    control, repriced = pricing_control()
    saved = run.read(PRICING_WEEK.root / "repriced.json")
    if (
        saved["reference"] != current["pricing_reference"]
        or saved["audit"]["failed"]
        or not abs(saved["audit"]["cost"] - repriced["cost"]) <= 0.01
    ):
        raise ValueError("changed pricing baseline")
    return control, check_point(folder, study=PRICING_WEEK)


def verify_loss_pair():
    """Rebuild each AC model and audit its own complete archived solution."""
    folder = LOSSY_WEEK.root / "short"
    accepted(folder)
    request = run.read(folder / "request.json")
    current = request["identity"]
    if request["arm"] != "short" or current["ideal_reference"] != ideal_reference(
        current
    ):
        raise ValueError("ideal control mismatch")
    ideal = PRICING_WEEK.root / "short"
    compare_starts(ideal, folder)
    return check_point(ideal, study=PRICING_WEEK), check_point(folder, study=LOSSY_WEEK)


def cyclic_control():
    """Replay the unchanged fixed-half solution in both feasible sets."""
    folder = LOSSY_WEEK.root / "short"
    fixed = check_point(folder, study=LOSSY_WEEK)
    mapped = check_point(folder, study=CYCLIC_WEEK)
    if abs(fixed["cost"] - mapped["cost"]) > 0.01:
        raise ValueError("cyclic embedding changed the fixed schedule cost")
    return fixed, mapped


def verify_cyclic_pair():
    folder = CYCLIC_WEEK.root / "short"
    accepted(folder)
    request = run.read(folder / "request.json")
    current = request["identity"]
    if request["arm"] != "short" or current["fixed_reference"] != fixed_reference(
        current
    ):
        raise ValueError("fixed-half control mismatch")
    compare_starts(LOSSY_WEEK.root / "short", folder)
    fixed, mapped = cyclic_control()
    saved = run.read(CYCLIC_WEEK.root / "embedded.json")
    if (
        saved["reference"] != current["fixed_reference"]
        or saved["audit"]["failed"]
        or abs(saved["original_cost"] - fixed["cost"]) > 0.01
        or abs(saved["audit"]["cost"] - mapped["cost"]) > 0.01
    ):
        raise ValueError("fixed schedule replay mismatch")
    return fixed, check_point(folder, study=CYCLIC_WEEK)


def verify_summer_pair(study=SUMMER_WEEK):
    """The candidate must also fit the original (wider) ceilings at the same cost."""
    from .generator_sources import summer

    folder = study.root / "short"
    accepted(folder)
    request = run.read(folder / "request.json")
    current = request["identity"]
    if study == TIGHT_WEEK:
        tight_control()
        compare_starts(SUMMER_WEEK.root / "short", folder, tight=True)
        current = identity(SUMMER_WEEK)
    if (
        request["arm"] != "short"
        or current["cyclic_reference"] != summer_reference(current)
        or current["combined_cycle_mw"]
        != summer.summer_limits(snapshots.load_model("16h"))
    ):
        raise ValueError("summer case mismatch")
    compare_starts(CYCLIC_WEEK.root / "short", SUMMER_WEEK.root / "short")
    control = check_point(CYCLIC_WEEK.root / "short", study=CYCLIC_WEEK)
    revised = check_point(folder, study=study)
    original = check_point(folder, study=CYCLIC_WEEK)
    if abs(original["cost"] - revised["cost"]) > 0.01:
        raise ValueError("summer solution changed cost under original limits")
    return control, revised


def verify_county_pair():
    folder = COUNTY_WEEK.root / "short"
    county_control()
    compare_starts(TIGHT_WEEK.root / "short", folder)
    return check_point(TIGHT_WEEK.root / "short", study=TIGHT_WEEK), check_point(
        folder, study=COUNTY_WEEK
    )


def verify_solar_pair():
    folder = SOLAR_WEEK.root / "short"
    accepted(folder)
    request = run.read(folder / "request.json")
    if request["arm"] != "short" or request["identity"] != solar_identity():
        raise ValueError("changed solar comparison")
    compare_starts(COUNTY_WEEK.root / "short", folder)
    return check_point(COUNTY_WEEK.root / "short", study=COUNTY_WEEK), check_point(
        folder, study=SOLAR_WEEK
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    horizon = parser.add_mutually_exclusive_group()
    horizon.add_argument(
        "--week", action="store_true", help="July 15–21: one short-fleet solve"
    )
    horizon.add_argument(
        "--week-long", action="store_true", help="July 15–21: four-hour sensitivity"
    )
    horizon.add_argument(
        "--week-eia",
        action="store_true",
        help="July 15–21: revised fleet, vary only #75",
    )
    horizon.add_argument(
        "--week-pricing",
        action="store_true",
        help="July 15–21: revised short fleet, $0.01/MWh symmetric cycling cost",
    )
    horizon.add_argument(
        "--week-lossy",
        action="store_true",
        help="July 15–21: same revised short fleet and cycling cost with lithium-ion losses",
    )
    horizon.add_argument(
        "--week-cyclic",
        action="store_true",
        help="July 15–21: lossy short fleet, per-battery free cyclic energy",
    )
    horizon.add_argument(
        "--week-summer",
        action="store_true",
        help="Cyclic week with combined-cycle summer MW limits",
    )
    horizon.add_argument(
        "--week-summer-tight",
        action="store_true",
        help="Week006 diagnostic: set only IPOPT constr_viol_tol=1e-7",
    )
    horizon.add_argument(
        "--week-county",
        action="store_true",
        help="Week007 with spatially varying county load shapes",
    )
    horizon.add_argument(
        "--week-solar",
        action="store_true",
        help="Week008 county loads with plant-specific solar availability",
    )
    parser.add_argument(
        "action", choices=("check", "next", "status", "verify", "_worker")
    )
    parser.add_argument("arm", nargs="?", choices=ARMS)
    parser.add_argument("parent_fd", nargs="?", type=int)
    args = parser.parse_args()
    study = WEEK_LONG if args.week_long else WEEK if args.week else DAY
    if args.week_eia:
        study = EIA_WEEK
    if args.week_pricing:
        study = PRICING_WEEK
    if args.week_lossy:
        study = LOSSY_WEEK
    if args.week_cyclic:
        study = CYCLIC_WEEK
    if args.week_summer:
        study = SUMMER_WEEK
    if args.week_summer_tight:
        study = TIGHT_WEEK
    if args.week_county:
        study = COUNTY_WEEK
    if args.week_solar:
        study = SOLAR_WEEK
    root = study.root
    if args.action == "_worker":
        do_work(root, args.arm, args.parent_fd, study)
    elif args.action == "check":
        manifest = identity(study)
        if study == SOLAR_WEEK:
            print(
                "Week008 control",
                check_point(COUNTY_WEEK.root / "short", study=COUNTY_WEEK)["cost"],
            )
            print("Plant solar arrays", manifest["arrays"])
        elif study == COUNTY_WEEK:
            print(
                "Week007 control",
                check_point(TIGHT_WEEK.root / "short", study=TIGHT_WEEK)["cost"],
            )
            print("County arrays", manifest["arrays"])
        elif study.summer:
            print(
                "Cyclic control",
                check_point(CYCLIC_WEEK.root / "short", study=CYCLIC_WEEK)["cost"],
            )
            print("Summer MW", manifest["combined_cycle_mw"])
        elif study.cyclic:
            fixed, mapped = cyclic_control()
            print(
                "Fixed-half control", fixed["cost"], "in cyclic model", mapped["cost"]
            )
        elif study.lossy:
            ideal = check_point(PRICING_WEEK.root / "short", study=PRICING_WEEK)
            print("Ideal control", ideal["cost"], "losses", manifest["battery_losses"])
        elif study.throughput:
            original, repriced = pricing_control()
            print(
                "Fixed schedule: GridSFM",
                original["cost"],
                "throughput",
                repriced["cost"],
            )
        if study == WEEK_LONG:
            print("Short week", check_point(root / "short", study=WEEK)["cost"])
            print(
                "Mapped week",
                check_point(root / "short", mapped=True, study=study)["cost"],
            )
        for arm in study.arms:
            graph = fresh_build(arm, case_data(study), study)
            # Direct reductions bypass the ordinary CVXPY solve entry point.
            worker.named_start(graph)
            print(arm, worker.compiled(graph), flush=True)
    elif args.action == "status":
        status(root, study)
    elif args.action == "verify":
        if study == SOLAR_WEEK:
            county, solar = verify_solar_pair()
            print("Validated: week008", county["cost"], "solar", solar["cost"])
            return
        if study == COUNTY_WEEK:
            original, county = verify_county_pair()
            print("Validated: week007", original["cost"], "county", county["cost"])
            return
        if study.summer:
            original, summer = verify_summer_pair(study)
            print("Validated: original", original["cost"], "summer", summer["cost"])
            return
        if study.cyclic:
            fixed, cyclic = verify_cyclic_pair()
            print("Validated: fixed half", fixed["cost"], "free cyclic", cyclic["cost"])
            return
        if study.lossy:
            ideal, lossy = verify_loss_pair()
            print("Validated: ideal", ideal["cost"], "lossy", lossy["cost"])
            return
        if study.throughput:
            original, revised = verify_pricing_pair()
            print("Validated: GridSFM", original["cost"], "throughput", revised["cost"])
            return
        if study.eia and (root / "long").exists():
            for name, check in zip(
                ("short", "mapped", "long"), verify_revised_pair(root), strict=True
            ):
                print(name, check["cost"], "validated")
            return
        if study == WEEK_LONG:
            original = accepted(root / "short")["artifacts"]
            request = run.read(root / "long" / "request.json")
            if request["identity"]["short_reference"] != original:
                raise ValueError("weekly reference mismatch")
            print("Short week", check_point(root / "short", study=WEEK)["cost"])
            print(
                "Mapped week",
                check_point(root / "short", mapped=True, study=study)["cost"],
            )
            verify_week_starts(root)
        for arm in study.arms:
            folder = root / arm
            if folder.exists():
                check = check_point(folder, study=study)
                print(arm, check["cost"], "validated")
                if arm == "short" and not study.weekly:
                    print(
                        "short mapped to long", check_point(folder, mapped=True)["cost"]
                    )
    else:
        signal.signal(signal.SIGTERM, run.supervise_signals)
        current = identity(study)
        root.mkdir(exist_ok=True, parents=True)
        with (root / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            advance(root, current, lock.fileno(), study)


if __name__ == "__main__":
    main()
