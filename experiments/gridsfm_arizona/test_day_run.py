"""Rehearse the actual single-arm supervisor and continuation without IPOPT."""

import os
from pathlib import Path
import sys
import time

import numpy as np
import pytest

# experiments/ is a namespace package when pytest runs by filename.
if __name__ == "__main__":
    # Lightweight child: simulate publication before a clean or nonzero exit.
    import json
    import hashlib

    directory = Path(sys.argv[1])
    manifest = {}
    for name in ("request.json", "solver.json", "start.json.gz", "point.json.gz"):
        path = directory / name
        if name != "request.json":
            path.write_bytes(b"example")
        manifest[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    result = dict(
        arm=directory.name,
        outcome="accepted",
        artifacts=manifest,
        metrics=dict(native_status=0, status="optimal"),
        audit=dict(cost=40, failed=[]),
    )
    (directory / "result.json").write_text(json.dumps(result))
    time.sleep(0.08)
    raise SystemExit(int(sys.argv[2]))


@pytest.fixture
def runner(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from . import day_run

    def launch(root, arm, fd, study):
        day_run.run.supervise(
            [
                sys.executable,
                __file__,
                str(root / arm),
                "0" if arm == "generator" or study.weekly else "1",
            ],
            root / arm,
            root,
            dict(study.limits, poll_seconds=0.03),
            os.environ,
            fd,
            rss_reader=lambda pid: 1.0,
            journal_stop=True,
        )

    monkeypatch.setattr(day_run, "launch", launch)
    return day_run


def test_stop_after_nonzero_exit_and_refuse_changed_prefix(tmp_path, runner):
    with (tmp_path / "lock").open("a") as lock:
        fd = lock.fileno()
        assert runner.advance(tmp_path, {}, fd) == "generator"
        first = tmp_path / "generator" / "point.json.gz"
        with pytest.raises(ValueError, match="identity changed"):
            runner.advance(tmp_path, {"source": "changed"}, fd)
        assert not (tmp_path / "short").exists()
        for _ in range(2):
            with pytest.raises(ValueError, match="did not finish cleanly"):
                runner.advance(tmp_path, {}, fd)
        assert not (tmp_path / "long").exists()
        assert first.read_bytes() == b"example"
        first.write_bytes(b"changed")
        with pytest.raises(ValueError, match="changed artifact"):
            runner.advance(tmp_path, {}, fd)


def test_incomplete_attempt_never_repeated(tmp_path, runner):
    (tmp_path / "generator").mkdir()
    with pytest.raises(ValueError, match="incomplete"):
        runner.advance(tmp_path, {}, -1)


def test_week_is_one_separate_attempt(tmp_path, runner):
    study = runner.WEEK
    assert study.root != runner.ROOT
    assert study.arms == ("short",)
    with (tmp_path / "lock").open("a") as lock:
        assert runner.advance(tmp_path, {}, lock.fileno(), study) == "short"
        assert runner.advance(tmp_path, {}, lock.fileno(), study) is None
        with pytest.raises(ValueError, match="identity changed"):
            runner.advance(tmp_path, {"hours": 24}, lock.fileno(), study)
        assert not (tmp_path / "generator").exists()
        assert not (tmp_path / "long").exists()


def test_week_sensitivity_needs_the_correct_short_solution(
    tmp_path, runner, monkeypatch
):
    current = dict(arms=["long"], hours=list(range(168)), ipopt={"tol": 1e-7})
    with pytest.raises(ValueError, match="accepted short week"):
        runner.week_reference(tmp_path, current)
    with (tmp_path / "lock").open("a") as lock:
        short = dict(current, arms=["short"])
        runner.advance(tmp_path, short, lock.fileno(), runner.WEEK)
        with pytest.raises(ValueError, match="inputs"):
            runner.week_reference(tmp_path, dict(current, hours=[1]))
        with pytest.raises(ValueError, match="settings"):
            runner.week_reference(tmp_path, dict(current, ipopt={"tol": 1e-6}))
        current["short_reference"] = runner.week_reference(tmp_path, current)
        checks = []

        def check(folder, *, mapped=False, study):
            checks.append((folder.name, mapped, study))
            return {"cost": 40}

        monkeypatch.setattr(runner, "check_point", check)
        study = runner.WEEK_LONG
        assert runner.advance(tmp_path, current, lock.fileno(), study) == "long"
        assert runner.advance(tmp_path, current, lock.fileno(), study) is None
        assert checks == [("short", False, runner.WEEK), ("short", True, study)]


def test_matched_week_starts(tmp_path, runner, monkeypatch):
    point = dict(
        native_add_options={"tol": 1e-7},
        explicit_adapter_options={},
        fixed=None,
        x0=[0, 1],
        full_canonical_layout=[dict(name="x", shape=[2], start=0, stop=2)],
    )
    other = dict(point)
    monkeypatch.setattr(
        runner.run, "read", lambda p: point if p.parent.name == "short" else other
    )
    runner.verify_week_starts(tmp_path)
    other["x0"] = [1, 0]
    with pytest.raises(ValueError, match="coordinates"):
        runner.verify_week_starts(tmp_path)
    other.update(point, native_add_options={"tol": 1e-6})
    with pytest.raises(ValueError, match="settings"):
        runner.verify_week_starts(tmp_path)


def test_summer_tolerance_is_only_change(tmp_path, runner, monkeypatch):
    first = tmp_path / "original"
    second = tmp_path / "tight"
    control = dict(
        native_add_options={"tol": 1e-7},
        explicit_adapter_options={"tol": 1e-7},
        fixed=None,
        x0=[0, 1],
        full_canonical_layout=[dict(name="x", shape=[2], start=0, stop=2)],
    )
    changed = dict(control)
    monkeypatch.setattr(
        runner.run, "read", lambda p: control if p.parent == first else changed
    )
    for name in ("native_add_options", "explicit_adapter_options"):
        with pytest.raises(ValueError, match="settings"):
            runner.compare_starts(first, second, tight=True)
        changed[name] = dict(control[name], constr_viol_tol=1e-7)
    runner.compare_starts(first, second, tight=True)
    with pytest.raises(ValueError, match="settings"):
        runner.compare_starts(first, second)
    changed["native_add_options"]["tol"] = 1e-6
    with pytest.raises(ValueError, match="settings"):
        runner.compare_starts(first, second, tight=True)
    changed["native_add_options"]["tol"] = 1e-7
    changed["x0"] = [1, 0]
    with pytest.raises(ValueError, match="coordinates"):
        runner.compare_starts(first, second, tight=True)


@pytest.mark.parametrize(
    "arm, name",
    (
        ("short", "WEEK"),
        ("long", "WEEK_LONG"),
        ("short", "EIA_WEEK"),
        ("long", "EIA_WEEK"),
        ("short", "PRICING_WEEK"),
        ("short", "LOSSY_WEEK"),
        ("short", "CYCLIC_WEEK"),
        ("short", "SUMMER_WEEK"),
        ("short", "TIGHT_WEEK"),
        ("short", "COUNTY_WEEK"),
        ("short", "SOLAR_WEEK"),
    ),
)
def test_week_worker_invocation(monkeypatch, tmp_path, arm, name):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from . import day_run

    def simulate(cmd, folder, root, limits, env, fd, **kwargs):
        assert folder == root / arm and root == tmp_path
        assert limits == day_run.WEEK.limits
        monkeypatch.setattr(sys, "argv", [*cmd[3:], str(fd)])
        day_run.main()

    calls = []
    monkeypatch.setattr(day_run.run, "supervise", simulate)
    monkeypatch.setattr(day_run, "do_work", lambda *args: calls.append(args))
    study = getattr(day_run, name)
    day_run.launch(tmp_path, arm, 7, study)
    assert calls == [(study.root, arm, 7, study)]


def test_pricing_control_and_one_attempt(tmp_path, runner, monkeypatch):
    old = dict(
        fleet=dict(reactive_bounds_and_discharge_bids="unchanged GridSFM"),
        environment=dict(executable="/old", native="same"),
        arms=["short", "long"],
        inputs="same",
    )
    new = dict(
        old,
        environment=dict(executable="/new", native="same"),
        arms=["short"],
        fleet=dict(reactive_bounds="unchanged GridSFM", throughput_usd_per_mwh=0.01),
    )
    with monkeypatch.context() as patch:
        patch.setattr(
            runner, "accepted", lambda _: {"artifacts": {"request.json": "example"}}
        )
        patch.setattr(runner.run, "read", lambda _: dict(arm="short", identity=old))
        for change in (
            dict(inputs="other"),
            dict(environment=dict(executable="/new", native="other")),
            dict(fleet=dict(new["fleet"], throughput_usd_per_mwh=0.02)),
        ):
            with pytest.raises(ValueError):
                runner.pricing_reference(dict(new, **change))
        new["pricing_reference"] = runner.pricing_reference(new)
    study = runner.PRICING_WEEK
    assert study.root != runner.EIA_WEEK.root and study.arms == ("short",)
    monkeypatch.setattr(
        runner, "pricing_control", lambda: (dict(cost=43), dict(cost=41, failed=[]))
    )
    with (tmp_path / "lock").open("a") as lock:
        assert runner.advance(tmp_path, new, lock.fileno(), study) == "short"
        assert runner.advance(tmp_path, new, lock.fileno(), study) is None
        assert runner.run.read(tmp_path / "repriced.json") == dict(
            reference=new["pricing_reference"],
            original_cost=43,
            audit=dict(cost=41, failed=[]),
        )
        assert not (tmp_path / "long").exists()


def test_lossy_reference_and_single_attempt(tmp_path, runner, monkeypatch):
    from .day_model import LOSS_PARAMETERS

    ideal = dict(arms=["short"], inputs="same", ipopt={"tol": 1e-7})
    current = dict(ideal, battery_losses=LOSS_PARAMETERS.copy())
    with monkeypatch.context() as patch:
        patch.setattr(
            runner, "accepted", lambda _: {"artifacts": {"request.json": "example"}}
        )
        patch.setattr(runner.run, "read", lambda _: dict(arm="short", identity=ideal))
        for change in (
            dict(inputs="changed"),
            dict(ipopt={"tol": 1e-6}),
            dict(battery_losses=dict(LOSS_PARAMETERS, charge_efficiency=1.0)),
        ):
            with pytest.raises(ValueError):
                runner.ideal_reference(dict(current, **change))
        current["ideal_reference"] = runner.ideal_reference(current)
    study = runner.LOSSY_WEEK
    assert study.root != runner.PRICING_WEEK.root and study.arms == ("short",)
    checks = []
    monkeypatch.setattr(
        runner, "check_point", lambda folder, study: checks.append((folder, study))
    )
    with (tmp_path / "lock").open("a") as lock:
        assert runner.advance(tmp_path, current, lock.fileno(), study) == "short"
        assert runner.advance(tmp_path, current, lock.fileno(), study) is None
        assert checks == [(runner.PRICING_WEEK.root / "short", runner.PRICING_WEEK)]
        assert not (tmp_path / "repriced.json").exists()
        assert not (tmp_path / "long").exists()


def test_free_cyclic_single_matched_attempt(tmp_path, runner, monkeypatch):
    from .day_model import LOSS_PARAMETERS

    fixed = dict(arms=["short"], inputs="same", battery_losses=LOSS_PARAMETERS.copy())
    current = dict(fixed, energy_boundary="free_cyclic_per_battery")
    with monkeypatch.context() as patch:
        patch.setattr(
            runner, "accepted", lambda _: {"artifacts": {"request.json": "example"}}
        )
        patch.setattr(runner.run, "read", lambda _: dict(arm="short", identity=fixed))
        for change in (
            dict(inputs="other"),
            dict(battery_losses={}),
            dict(energy_boundary="fleet"),
        ):
            with pytest.raises(ValueError):
                runner.fixed_reference(dict(current, **change))
        current["fixed_reference"] = runner.fixed_reference(current)

    study = runner.CYCLIC_WEEK
    assert study.root != runner.LOSSY_WEEK.root and study.arms == ("short",)
    checks = []

    def check(folder, study):
        assert folder == runner.LOSSY_WEEK.root / "short"
        checks.append(study)
        return dict(cost=40, failed=[])

    monkeypatch.setattr(runner, "check_point", check)
    with (tmp_path / "lock").open("a") as lock:
        assert runner.advance(tmp_path, current, lock.fileno(), study) == "short"
        assert runner.advance(tmp_path, current, lock.fileno(), study) is None
        assert checks == [runner.LOSSY_WEEK, study]
        assert runner.run.read(tmp_path / "embedded.json")["audit"]["cost"] == 40
        assert not (tmp_path / "long").exists()

    monkeypatch.setattr(
        runner, "check_point", lambda folder, study: dict(cost=40 + int(study.cyclic))
    )
    with pytest.raises(ValueError, match="changed the fixed schedule cost"):
        runner.cyclic_control()


@pytest.mark.parametrize(
    "name", ["SUMMER_WEEK", "TIGHT_WEEK", "COUNTY_WEEK", "SOLAR_WEEK"]
)
def test_summer_week_attempt(tmp_path, runner, monkeypatch, name):
    study = getattr(runner, name)
    if study == runner.TIGHT_WEEK:
        assert study.root != runner.SUMMER_WEEK.root
        assert study.settings == dict(runner.SUMMER_WEEK.settings, constr_viol_tol=1e-7)
    assert study.root != runner.CYCLIC_WEEK.root and study.arms == ("short",)
    calls = []
    monkeypatch.setattr(
        runner, "check_point", lambda folder, study: calls.append((folder, study))
    )
    current = {"combined_cycle_mw": {"6": 257.868}}
    with (tmp_path / "lock").open("a") as lock:
        assert runner.advance(tmp_path, current, lock.fileno(), study) == "short"
        assert runner.advance(tmp_path, current, lock.fileno(), study) is None
        with pytest.raises(ValueError, match="identity changed"):
            runner.advance(tmp_path, {}, lock.fileno(), study)
    prior = runner.TIGHT_WEEK if study == runner.COUNTY_WEEK else runner.CYCLIC_WEEK
    if study == runner.SOLAR_WEEK:
        prior = runner.COUNTY_WEEK
        assert study.root != prior.root
        assert study.settings == prior.settings
    assert calls == [(prior.root / "short", prior)]


def test_county_replay_exempts_only_the_archived_runner(runner, monkeypatch):
    key = "experiments/gridsfm_arizona/day_run.py"
    current = {"files": {key: "new", "other": "same"}}
    archived = {
        key: "6b3471d179fe5068bab920656d93323416f931c296876eb987e41ec0ce1c12dc",
        "other": "same",
    }
    request = dict(arm="short", identity={"files": archived})
    reference = {"point.json.gz": "week008"}
    monkeypatch.setattr(runner, "accepted", lambda _: {"artifacts": reference})
    monkeypatch.setattr(runner, "county_identity", lambda: current)
    monkeypatch.setattr(runner.run, "read", lambda _: request)
    monkeypatch.setattr(
        runner.run,
        "sha256_path",
        lambda _: "ca270534a71147c0b426e5199dfb537b937f48115f196637cae3d6fb662d8f46",
    )
    assert runner.county_control() == (current, reference)
    for name in archived:
        request["identity"] = {"files": {**archived, name: "different"}}
        with pytest.raises(ValueError, match="county comparison"):
            runner.county_control()
    request["identity"] = {"files": archived}
    monkeypatch.setattr(runner.run, "sha256_path", lambda _: "different")
    with pytest.raises(ValueError, match="county comparison"):
        runner.county_control()


def test_solar_identity_binds_county_loads_and_plant_order(runner, monkeypatch):
    from .county_inputs import digest

    control = dict(
        pd_mw=np.array([[3.0]]),
        qd_mvar=np.array([[1.0]]),
        solar_ids=[2, 7],
        utc_start=["2024-07-15T13:00:00Z"],
        solar_pu=np.array([[0.1], [0.1]]),
    )

    def arrays(data):
        return {k: digest(data[k]) for k in ("pd_mw", "qd_mvar", "solar_pu")}

    control["array_sha256"] = arrays(control)
    old = dict(files={"county": "hash"}, arrays=arrays(control))
    reference = {"point.json.gz": "week008"}
    monkeypatch.setattr(runner, "county_control", lambda: (old, reference))
    monkeypatch.setattr(runner.run, "sha256_path", lambda path: path.name)
    solar = dict(control, solar_pu=np.array([[0.05], [0.2]]))
    solar["array_sha256"] = arrays(solar)
    candidate = solar.copy()
    monkeypatch.setattr(
        runner,
        "case_data",
        lambda study: (
            None,
            None,
            control if study == runner.COUNTY_WEEK else candidate,
        ),
    )
    current = runner.identity(runner.SOLAR_WEEK)
    assert current["week008_reference"] == reference
    assert current["arrays"] == arrays(solar)
    assert set(current["files"].values()) == {
        "hash",
        "solar_inputs.py",
        "SOLAR_INPUTS.json",
    }
    for change in (
        dict(pd_mw=np.array([[4.0]])),
        dict(qd_mvar=np.array([[0.0]])),
        dict(solar_ids=[7, 2]),
        dict(utc_start=["2024-07-15T14:00:00Z"]),
        dict(solar_pu=control["solar_pu"]),
    ):
        candidate = dict(solar, **change)
        candidate["array_sha256"] = arrays(candidate)
        with pytest.raises(ValueError, match="solar"):
            runner.identity(runner.SOLAR_WEEK)


def test_solar_replay_checks_both_saved_weeks(runner, monkeypatch):
    checks, starts = [], []
    old, new = runner.COUNTY_WEEK, runner.SOLAR_WEEK
    request = dict(arm="short", identity={"week008_reference": "accepted"})
    monkeypatch.setattr(runner, "accepted", lambda folder: None)
    monkeypatch.setattr(runner.run, "read", lambda path: request)
    monkeypatch.setattr(
        runner, "solar_identity", lambda: {"week008_reference": "accepted"}
    )
    monkeypatch.setattr(runner, "compare_starts", lambda *args: starts.append(args))
    monkeypatch.setattr(
        runner, "check_point", lambda folder, study: checks.append((folder, study))
    )
    runner.verify_solar_pair()
    assert starts == [(old.root / "short", new.root / "short")]
    assert checks == [(old.root / "short", old), (new.root / "short", new)]
    request["identity"]["week008_reference"] = "other"
    with pytest.raises(ValueError, match="solar comparison"):
        runner.verify_solar_pair()


def test_eia_week_continuation_and_translation(tmp_path, runner, monkeypatch):
    from .day_model import BATTERY_IDS

    study = runner.EIA_WEEK
    assert study.root != runner.WEEK.root
    checks = []

    def check(folder, *, mapped=False, study):
        checks.append((folder.name, mapped, study))
        return {"cost": 40}

    monkeypatch.setattr(runner, "check_point", check)
    current = {"fleet": "revised"}
    with (tmp_path / "lock").open("a") as lock:
        assert runner.advance(tmp_path, current, lock.fileno(), study) == "short"
        with pytest.raises(ValueError, match="identity changed"):
            runner.advance(tmp_path, {"fleet": "other"}, lock.fileno(), study)
        assert not (tmp_path / "long").exists()
        assert runner.advance(tmp_path, current, lock.fileno(), study) == "long"
        assert runner.advance(tmp_path, current, lock.fileno(), study) is None
    assert checks == [("short", False, study), ("short", True, study)]
    monkeypatch.setattr(runner, "verify_week_starts", lambda root: None)
    runner.verify_revised_pair(tmp_path)
    assert checks[-3:] == [*checks[:2], ("long", False, study)]
    energy = np.zeros((12, 169))
    mapped = runner.embed_short({"E_mwh": energy}, eia=True)
    energy[BATTERY_IDS.index(75)] = 150
    np.testing.assert_array_equal(mapped["E_mwh"], energy)


@pytest.mark.parametrize("hours", (24, 168))
def test_translate_each_boundary(runner, hours):
    from .day_model import BATTERY_IDS

    initial = np.zeros((12, hours + 1))
    x = {"E_mwh": initial, "Pg": np.ones((78, hours))}
    mapped = runner.embed_short(x)
    assert mapped["Pg"] is x["Pg"] and not initial.any()
    for i, k in enumerate(BATTERY_IDS):
        assert np.all(mapped["E_mwh"][i] == {51: 150.0, 60: 37.5, 75: 150.0}.get(k, 0))


def test_day_publication_without_optimizer(tmp_path, runner, monkeypatch):
    """Pass an infeasible flat point through both archive writers and the audit."""
    if not (runner.inputs.INPUT_DIR / runner.snapshots.MORNING).exists():
        pytest.skip("Arizona model inputs not cached")
    for key, value in runner.THREADS.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(runner.worker, "watch_supervisor", lambda fd: None)
    folder = tmp_path / "short"
    folder.mkdir()
    runner.run.atomic_immutable_json(
        folder / "request.json", dict(identity=runner.identity(), arm="short")
    )

    def simulate(build, settings, capture):
        runner.worker.named_start(build)
        x = np.concatenate([v.value.ravel(order="F") for v in build.prob.variables()])
        capture(dict(x0=x, problem=build.prob), settings, settings, {})
        monkeypatch.setattr(build.prob, "_status", "optimal")
        monkeypatch.setattr(build.prob, "_value", float(build.prob.objective.value))
        return dict(native_status=0)

    monkeypatch.setattr(runner.worker, "solve", simulate)
    runner.do_work(tmp_path, "short", -1)
    record = runner.run.read(folder / "result.json")
    assert record["outcome"] == "audit_rejection"
    assert "balance_mw" in record["audit"]["failed"]
    assert runner.read_point(folder)[0]["E_mwh"].shape == (12, 25)
    assert runner.run.read(folder / "start.json.gz")["iteration"] == 1
