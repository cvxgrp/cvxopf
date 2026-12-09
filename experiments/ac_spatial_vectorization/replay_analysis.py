"""Solver-free reconstruction and audit of a finalized diagnostic trace."""

from importlib.metadata import version
import json
import math
from pathlib import Path
import platform
import re
import sys
from tempfile import mkdtemp
from time import time_ns
from unittest.mock import patch

import numpy as np

from experiments.ac_cost_qualification.audit import canonical_objective
from experiments.ac_production_verification.audit import publication_check
from experiments.case118_tracy_2021.e3_prepared import ac_canonical

from . import binding, replay, run, worker


class Coordinates:
    def __init__(self, build, start_receipt, verified):
        self.build = build
        _, target, self.bindings, _, self.data, self.inverse, self.mapping = ac_canonical(build)
        offsets = self.inverse[-1].var_offsets
        self.parts = [(v, offsets[v.id]) for v in target.prob.variables()]
        archived_layout = start_receipt["full_canonical_layout"]
        if ([(v.shape, offsets[v.id], offsets[v.id]+v.size) for v in self.data["problem"].variables()]
                != replay.layout_key(archived_layout)
                or not np.array_equal(self.data["x0"], verified["assigned_full_x0"])
                or any(not np.array_equal(getattr(self.mapping, k), start_receipt["fixed"][k])
                       for k in ("free", "fixed", "values"))
                or not np.array_equal(self.data["x0"][self.mapping.free], start_receipt["x0"])):
            raise ValueError("Rebuilt prepared IPOPT coordinates do not match the actual handoff")
        archived = {row["id"]: row for row in archived_layout}
        for live, old in zip(self.bindings, verified["cost_coordinate_maps"], strict=True):
            row = archived[old["solver_variable_id"]]
            leaf = live.leaf
            offset = offsets[leaf.id]
            if (replay.layout_key([row]) != [(leaf.shape, offset, offset+leaf.size)]
                    or live.coordinate.kind != old["kind"] or not np.array_equal(live.scale, old["scale"])
                    or not np.array_equal(live.physical_start, old["physical_start"])):
                raise ValueError("Cost-coordinate maps do not match the original handoff")
        self.restore(np.asarray(start_receipt["x0"]))
        physical = {v.name(): v.value for v in build.prob.variables()}
        if (physical.keys() != verified["effective_physical_start"].keys()
                or any(not np.array_equal(v, verified["effective_physical_start"][k]) for k, v in physical.items())):
            raise ValueError("Decoded start does not recover original physical coordinates")

    def restore(self, vector):
        if vector.shape != self.mapping.free.shape or not np.isfinite(vector).all():
            raise ValueError("Malformed reduced vector")
        full = self.mapping.expand(vector)
        for var, offset in self.parts:
            var.save_value(full[offset:offset+var.size].reshape(var.shape, order="F"))
        for b in self.bindings:
            b.coordinate.variable.save_value(b.leaf.value / b.scale)
        return full

    def extract(self, vector, status="intermediate"):
        self.restore(vector)
        self.build.prob._status = status
        self.build.prob._value = float(self.build.prob.objective.value)
        return worker.extract_results(self.build)


def verification(old, directory, endpoint):
    build, _, kwargs = replay.build_historical(old, endpoint)
    start = run.read(directory / "start.json.gz")
    verified = run.read(directory / "verified-start.json.gz")
    return Coordinates(build, start, verified), kwargs


def forbidden(*args, **kwargs):
    raise AssertionError("Numerical solving is forbidden in replay verification and analysis")


def verify():
    old, _, directory, endpoint, _ = replay.historical()
    binding.verify_context(replay.HISTORICAL, old)
    with patch.object(worker.IPOPT, "solve_via_data", forbidden), patch.object(worker.cyipopt, "Problem", forbidden):
        coordinates, kwargs = verification(old, directory, endpoint)
        start = run.read(directory / "start.json.gz")
        candidate = coordinates.extract(np.asarray(start["x0"]))
        candidate_audit = worker.audit(coordinates.build, candidate, kwargs, "large-surplus", {})
        audit = worker.e3.audit_result(endpoint["result"], kwargs, endpoint["audit"]["costs"])
    if candidate["status"] != "intermediate" or not candidate_audit["residuals"] or candidate_audit["passed"]:
        raise ValueError("Extracted start did not exercise the non-converged audit path")
    if not audit["passed"] or any(not math.isclose(audit[group][k], value, rel_tol=1e-12, abs_tol=1e-12)
                                  for group in ("metrics", "costs") for k, value in endpoint["audit"][group].items()):
        raise ValueError("Original endpoint re-audit disagrees with its archived receipt")
    return dict(verified=True, full=coordinates.mapping.full_size, reduced=len(coordinates.mapping.free),
                fixed=len(coordinates.mapping.fixed), cost_coordinates=[b.coordinate.kind for b in coordinates.bindings],
                start_numeric_checks=len(candidate_audit["residuals"]),
                historical_cost=sum(audit["costs"].values()), service=audit["metrics"])


def native_rows(path):
    with path.open() as stream:
        return [line.split() for line in stream if re.match(r"^\s*\d+r?\s+[-+\d.]+e[-+]\d+\s+", line, re.I)]


def native_key(row):
    return int(row[0].endswith("r")), int(row[0].rstrip("r"))


def trace_coverage(log_rows, callbacks, final_iteration):
    keys = [native_key(r) for r in log_rows]
    aligned = keys == [(r["phase"], r["iteration"]) for r in callbacks]
    iterations = [i for _, i in keys]
    complete = (bool(iterations) and iterations[0] == 0 and iterations[-1] == final_iteration
                and all(b - a in (0, 1) for a, b in zip(iterations, iterations[1:])))
    return aligned, complete


def read_trace(directory, evidence, n):
    if evidence["trace"] != replay.trace_checksums(directory):
        raise ValueError("Trace checksum mismatch")
    rows = [json.loads(line) for line in (directory / "iterations.jsonl").read_text().splitlines()]
    offsets = [row["offset"] for row in rows if row["offset"] is not None]
    size = len(offsets) * n * 8
    times = [row["elapsed"] for row in rows]
    if (not rows or len(rows) != evidence["callbacks"] or len(rows)-len(offsets) != evidence["missing"]
            or size != evidence["vector_bytes"] or size != (directory / "iterates.f64").stat().st_size
            or offsets != list(range(0, size, n*8)) or [row["seq"] for row in rows] != list(range(len(rows)))
            or not math.isfinite(evidence["native_elapsed"])
            or any(not math.isfinite(t) or not 0 <= t <= evidence["native_elapsed"] for t in times)
            or times != sorted(times) or any((r["offset"] is None) != bool(r["missing"]) for r in rows)):
        raise ValueError("Incomplete or inconsistent iterate stream")
    return rows


def callback_parity(result, reference):
    """Tight roundoff bounds in each published field's units, not feasibility tolerances."""
    if result.keys() != reference.keys():
        raise ValueError("Final callback result schema differs")
    deviations = {}
    for name, expected in reference.items():
        actual = result[name]
        if type(actual) is not type(expected):
            raise ValueError(f"Final callback result schema differs: {name}")
        a, e = np.asarray(actual), np.asarray(expected)
        identity = name in {"status", "storage_device_ids", "storage_device_id_is_explicit"}
        if identity or e.dtype.kind not in "fiu":
            if actual != expected:
                raise ValueError(f"Final callback identity differs: {name}")
            continue
        atol = 1e-7 if name == "objective" else 1e-9
        if (a.shape != e.shape or a.dtype.kind not in "fiu" or not np.isfinite(e).all()
                or not np.allclose(a, e, atol=atol, rtol=1e-12)):
            raise ValueError(f"Final callback physical parity differs: {name}")
        deviations[name] = float(np.max(np.abs(a - e), initial=0.))
    return deviations


def endpoint_gate(coordinates, returned, captured, published, kwargs, settings, margins):
    """Both views must reproduce the independently published normal extraction."""
    reference = published["result"]
    normal = coordinates.extract(returned, status=reference["status"])
    publication_check(worker.serializable(normal), reference)
    checked = worker.audit(coordinates.build, normal, kwargs, "large-surplus", settings)
    if not checked["passed"] or any(
        not math.isclose(value, published["audit"][group][key], rel_tol=1e-12, abs_tol=1e-12)
        for group in ("costs", "metrics") for key, value in checked[group].items()
    ):
        raise ValueError("Reconstructed native return disagrees with normal physical audit")

    last = coordinates.extract(captured, status=reference["status"])
    deviations = callback_parity(worker.serializable(last), reference)
    checked = worker.audit(coordinates.build, last, kwargs, "large-surplus", settings)
    if not checked["passed"] or not assess(checked, published["audit"], margins)["usable"]:
        raise ValueError("Final callback disagrees with normal physical audit or materiality margins")
    return deviations


def assess(audit, final, margins):
    residuals, limits = audit["residuals"], audit["limits"]
    if not residuals or residuals.keys() != limits.keys() or not all(math.isfinite(v) for v in residuals.values()):
        return dict(audit_pass=False, usable=False, reason=audit.get("reason", "nonfinite or incomplete audit"))
    def ratio(name):
        return residuals[name] / limits[name] if limits[name] > 0 else (0. if residuals[name] == 0 else math.inf)

    limiting = max(residuals, key=ratio)
    # Intermediate points have deliberately not been given a solver success status.
    failed = [k for k in residuals if residuals[k] > limits[k]]
    cost = sum(audit["costs"].values()) - sum(final["costs"].values())
    ens = audit["metrics"]["energy_not_served_mwh"] - final["metrics"]["energy_not_served_mwh"]
    curtailment = audit["metrics"]["curtailed_mwh"] - final["metrics"]["curtailed_mwh"]
    economic = (abs(cost) <= margins["cost"] and ens <= margins["additional_ens_mwh"]
                and abs(curtailment) <= margins["curtailment_mwh"])
    return dict(audit_pass=not failed, usable=not failed and economic, failed_checks=failed,
                limiting_constraint=limiting, worst_audit_ratio=ratio(limiting) if math.isfinite(ratio(limiting)) else None,
                cost_difference=cost, ens_difference_mwh=ens, curtailment_difference_mwh=curtailment,
                costs=audit["costs"], metrics=audit["metrics"])


def landmarks(rows, aligned, elapsed):
    def mark(row):
        if row is None:
            return None
        return {**{k: row[k] for k in ("seq", "phase", "iteration", "elapsed")},
                "remaining_native_wall_seconds": elapsed - row["elapsed"]}

    first = next((r for r in rows if r["usable"] is True), None)
    earliest = first if aligned and first and all(r["usable"] is not None for r in rows[:first["seq"]]) else None
    sustained = None
    if aligned:
        for row in reversed(rows):
            if row["usable"] is not True:
                break
            sustained = row
    return dict(first_observed_usable=mark(first), first_usable=mark(earliest), sustained_usable=mark(sustained))


def plot(rows, points, margins, path):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    fig = Figure(figsize=(9, 5.5), layout="constrained")
    FigureCanvasAgg(fig)
    cost, residual = fig.subplots(2, 1, sharex=True)
    for passed, color, marker, label in ((True, "#0072B2", "o", "Audit pass"),
                                          (False, "#D55E00", "x", "Audit fail")):
        data = [r for r in rows if r.get("audit_pass") is passed and "cost_difference" in r]
        cost.scatter([r["elapsed"] for r in data], [r["cost_difference"] for r in data],
                     c=color, marker=marker, s=12, label=label)
    cost.axhspan(-margins["cost"], margins["cost"], color="0.86", label="Cost margin", zorder=0)
    cost.set(yscale="symlog", ylabel="Cost minus final (cost units)")
    values = [r.get("worst_audit_ratio") for r in rows]
    residual.plot([r["elapsed"] for r in rows], [np.nan if v is None else v for v in values], color="0.22")
    residual.axhline(1, color="#D55E00", linestyle="--", linewidth=1)
    residual.set(yscale="symlog", ylabel="Worst audit residual / tolerance", xlabel="Native solver elapsed time (s)")
    named = [r for r in rows if r.get("worst_audit_ratio") is not None]
    if named:
        worst = max(named, key=lambda r: r["worst_audit_ratio"])
        residual.annotate(worst["limiting_constraint"], (worst["elapsed"], worst["worst_audit_ratio"]),
                          xytext=(.98, .94), textcoords="axes fraction", ha="right", va="top",
                          arrowprops={"arrowstyle": "-", "color": "0.35"}, fontsize=8)
    for j, key in enumerate(("first_usable", "sustained_usable")):
        if (point := points[key]) is not None:
            for ax in (cost, residual):
                ax.axvline(point["elapsed"], color="0.5", linestyle=(":", "--")[j], linewidth=1)
    for rows_to_mark, marker, color, label in (
        ([r for r in rows if r["usable"] is None], "|", "0.4", "Missing capture"),
        ([r for r in rows if r.get("audit_pass") is False and "cost_difference" not in r], "x", "#D55E00", "No auditable cost"),
    ):
        if rows_to_mark:
            cost.plot([r["elapsed"] for r in rows_to_mark], [.98] * len(rows_to_mark), linestyle="none",
                      marker=marker, color=color, label=label, transform=cost.get_xaxis_transform())
    cost.legend(loc="best")
    fig.savefig(path, dpi=160)


def analyze(root):
    bound = run.read(root / "binding.json")
    old, history, original = replay.validate_archive(bound)
    status = run.status(root)
    entry = status["terminal"].get(replay.ID)
    if entry is None or entry["disposition"] != "accepted":
        raise ValueError("Analysis requires an accepted normal replay endpoint")
    directory = root / entry["path"]
    replay.check_supervision(directory)
    published = run.check_publication(directory, "solve")
    evidence = published["evidence"]
    start = run.read(directory / "start.json.gz")
    replay.compare_handoff(start, run.read(history / "start.json.gz"))
    n = len(start["x0"])
    rows = read_trace(directory, evidence, n)
    if rows[-1]["offset"] is None:
        raise ValueError("Final callback primal unavailable; endpoint reconstruction gate cannot pass")
    with patch.object(worker.IPOPT, "solve_via_data", forbidden), patch.object(worker.cyipopt, "Problem", forbidden):
        coordinates, kwargs = verification(old, history, original)
        with (directory / "iterates.f64").open("rb") as vectors:
            def vector_at(row):
                vectors.seek(row["offset"])
                return np.fromfile(vectors, dtype="<f8", count=n)

            returned = np.load(directory / "returned.npy", allow_pickle=False)
            callback_delta = endpoint_gate(coordinates, returned, vector_at(rows[-1]), published, kwargs,
                                           bound["settings"]["snapshot_tolerances"], bound["margins"])
            # Check the smooth solver objective separately from the physical cost; an
            # intermediate epigraph need not agree with its physical throughput cost.
            canonical, _ = canonical_objective(coordinates.data, coordinates.inverse, coordinates.mapping.expand(returned))
            target = evidence["final_native_cost"]
            if (target is None or not math.isfinite(canonical)
                    or abs(canonical - target) > 1e-7 + 1e-12 * abs(target)):
                raise ValueError("Reconstructed canonical objective disagrees with the native return")
            for row in rows:
                if row["offset"] is None:
                    row.update(audit_pass=None, usable=None)
                    continue
                result = coordinates.extract(vector_at(row))
                audit = worker.audit(coordinates.build, result, kwargs, "large-surplus",
                                     bound["settings"]["snapshot_tolerances"])
                row.update(assess(audit, published["audit"], bound["margins"]))
    here_log, old_log = [p / "worker.log" for p in (directory, history)]
    current_rows, original_rows = native_rows(here_log), native_rows(old_log)
    trace_matches = current_rows == original_rows
    current_exit, original_exit = run.native_log(here_log), run.native_log(old_log)
    aligned, complete = trace_coverage(current_rows, rows, current_exit["iterations"])
    points = landmarks(rows, aligned and complete, evidence["native_elapsed"])
    fields = ("iterations", "exit")
    phase_match = all(current_exit[k] == original_exit[k] for k in fields)
    trajectories = ("Pg", "Qg", "Vm", "Va_deg", "b", "b_q", "soc", "p_nd", "q_nd", "p_load_shed")
    max_delta = {k: float(np.max(np.abs(np.asarray(published["result"][k]) - original["result"][k])))
                 for k in trajectories}
    analyzer = dict(commit=binding.git("rev-parse", "HEAD").decode().strip(), files=replay.replay_files(),
                    python=sys.version, executable=sys.executable, platform=platform.platform(),
                    packages={name: version(name) for name in ("cvxpy", "numpy", "scipy", "matplotlib")})
    summary = dict(landmarks=points, callback_log_alignment=aligned, native_iteration_coverage=complete,
                   printed_trace_matches=trace_matches, final_callback_max_abs_delta=callback_delta,
                   native_exit_matches=phase_match, trajectory_max_abs_delta=max_delta,
                   native={"replay": current_exit, "original": original_exit},
                   endpoint_trajectory_matches=all(v == 0. for v in max_delta.values()),
                   audit={"replay": published["audit"], "original": original["audit"]},
                   native_end_canonical_objective=canonical, margins=bound["margins"], evidence=evidence,
                   historical_landmark_iteration=289, binding_sha256=status["binding_sha256"],
                   analyzer=analyzer, historical_binding_sha256=bound["historical"]["binding_sha256"],
                   completion_sha256=run.sha256_path(directory / "completion.json"),
                   supervision_sha256=run.sha256_path(directory / "supervision.json"),
                   native_log_sha256=run.sha256_path(here_log),
                   replay_attempt=directory.name, historical_attempt=history.name,
                   iterations=rows)
    target_dir = root / "analysis"
    target_dir.mkdir(exist_ok=True)
    staged = Path(mkdtemp(prefix=".analysis-", dir=target_dir))
    run.atomic_immutable_json(staged / "audit.json", summary)
    plot(rows, points, bound["margins"], staged / "trace.png")
    output = target_dir / f"analysis-{time_ns()}"
    staged.rename(output)
    return output
