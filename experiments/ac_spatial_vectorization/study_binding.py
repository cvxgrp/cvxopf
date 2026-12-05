"""Freeze the implemented assembly variants and their solver-free admission receipts."""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

from . import binding, preflight, run, study


REVISIONS = {
    "baseline": "d60502fb38bee8a2011da5bf62fc8cad9baeb978",
    "maps-only": "511ad8df629d3ff69ff8a1aeff24b082c9f9059d",
    "limits-only": "d60502fb38bee8a2011da5bf62fc8cad9baeb978",
    "combined": "ca3167768e06053d0cc88c545e7a7476b9c62c46",
}
AC_FILE = "src/cvxopf/ac_problem.py"
LIMIT_FUNCTION = "_make_branch_limit_constraints"
MAPS_FILES = {AC_FILE, "src/cvxopf/_admittance_preparation.py", "src/cvxopf/_component_adapters.py",
              "src/cvxopf/generator.py"}


def settings():
    snapshot = run.read(run.HERE / "settings.example.json")
    return dict(limits=study.LIMITS, snapshot_tolerances=snapshot["snapshot_tolerances"],
                probe_options={}, pair_options={**snapshot["ipopt"], "hessian_approximation": "exact",
                                                "warm_start": False})


def limit_source(path):
    text = path.read_text()
    (function,) = [node for node in ast.parse(text).body
                   if isinstance(node, ast.FunctionDef) and node.name == LIMIT_FUNCTION]
    lines = text.splitlines(keepends=True)
    return ("".join(lines[:function.lineno - 1]), "".join(lines[function.lineno - 1:function.end_lineno]),
            "".join(lines[function.end_lineno:]))


def snapshot_sources(root):
    hashes = {side: binding.source_snapshot(root, side, rev) for side, rev in REVISIONS.items()}
    for a, b, expected in (("baseline", "maps-only", MAPS_FILES), ("maps-only", "combined", {AC_FILE})):
        if {key for key in hashes[a].keys() | hashes[b].keys() if hashes[a].get(key) != hashes[b].get(key)} != expected:
            raise ValueError(f"Pinned production delta changed: {a} vs {b}")
    a, _, b = limit_source(root / "sources/maps-only" / AC_FILE)
    c, new, d = limit_source(root / "sources/combined" / AC_FILE)
    if (a, b) != (c, d):
        raise ValueError("The limits revision changed more than the thermal helper")
    target = root / "sources/limits-only" / AC_FILE
    a, _, b = limit_source(target)
    # This file belongs to the fresh, not yet bound limits-only snapshot.
    target.write_text(a + new + b)
    hashes["limits-only"][AC_FILE] = run.sha256_path(target)
    return hashes


def native_environment():
    env = binding.environment()
    library = env["ipopt"]["library"]
    command = ["otool", "-L", library] if sys.platform == "darwin" else ["ldd", library]
    links = subprocess.check_output(command, text=True).splitlines()
    # ldd prints per-process ASLR addresses; they are not build identity.
    links = [line.split(" (0x", 1)[0].strip() for line in links]
    hashes = {}
    for line in links:
        path = Path(line.split(" => ")[-1].split(" (", 1)[0])
        if path.is_absolute() and path.is_file():
            hashes[str(path)] = run.sha256_path(path)
    return dict(**env, machine=platform.node(), native_links=links, native_link_hashes=hashes,
                lockfile_sha256=run.sha256_path(run.ROOT / "uv.lock"), study_threads=study.THREADS)


def harness_sources():
    from . import study_coordinates, study_worker

    paths = [Path(__file__), Path(study.__file__), Path(study_coordinates.__file__), Path(study_worker.__file__),
             run.HERE / "settings.example.json"]
    return {**binding.harness_sources(),
            **{p.relative_to(run.ROOT).as_posix(): run.sha256_path(p) for p in paths}}


def check_imports(root, side):
    base = root / "sources" / side / "src/cvxopf"
    import cvxopf

    if Path(cvxopf.__file__).resolve().parent != base.resolve():
        raise ValueError("The worker did not import the bound production snapshot")
    for name, module in tuple(sys.modules.items()):
        path = getattr(module, "__file__", None)
        if name.startswith("cvxopf.") and path and not Path(path).resolve().is_relative_to(base):
            raise ValueError(f"Production module escaped the snapshot: {name}")


def verify_worker(root, bound, side):
    check_imports(root, side)
    binding.require_no_ambient_options()
    binding.verify_harness(bound["harness"])
    if any(os.environ.get(k) != v for k, v in study.THREADS.items()):
        raise ValueError("Worker does not have the bound single-thread environment")
    if binding.native_solver_identity() != bound["environment"]["ipopt"]:
        raise ValueError("The actual worker loaded a different IPOPT binary")
    verify_source(root, side, bound["source_hashes"][side])


def verify_source(root, side, expected):
    base = root / "sources" / side
    actual = {p.relative_to(base).as_posix(): run.sha256_path(p) for p in (base / "src/cvxopf").rglob("*")
              if p.is_file() and "__pycache__" not in p.parts}
    if actual != expected:
        raise ValueError(f"Bound {side} source snapshot changed")


def verify_context(root, bound):
    study.check_binding(bound)
    binding.require_no_ambient_options()
    if bound["revisions"] != REVISIONS or bound["settings"] != settings():
        raise ValueError("Production revisions or numerical settings differ from the study protocol")
    if native_environment() != bound["environment"]:
        raise ValueError("Execution environment differs from the binding")
    binding.verify_harness(bound["harness"])
    if run.sha256_path(root / "case500.m") != preflight.CASE500_SHA256:
        raise ValueError("Bound PGLib input changed")
    for side in REVISIONS:
        verify_source(root, side, bound["source_hashes"][side])


def verify_admissions(admissions):
    fixtures, starts = {}, {}
    for unit in study.work_matrix():
        fixture, side = unit["fixture"], unit["revision"]
        item = admissions[side][fixture]
        sig = item["signature"]
        baseline = admissions["baseline"][fixture]
        reference = baseline["signature"]
        if item["inputs"] != baseline["inputs"] or any(sig[k] != reference[k] for k in (
            "common_sha256", "physical_start_sha256", "native_options", "adapter_warm_start",
        )):
            raise ValueError(f"Unmatched production inputs, native starts/bounds or options: {fixture}:{side}")
        removed = reference["rating_coordinates"] - sig["rating_coordinates"]
        if (sig["variables"] != reference["variables"] - removed or sig["rows"] != reference["rows"] - removed
                or (side in {"combined", "limits-only"} and sig["rating_coordinates"]) or removed < 0):
            raise ValueError(f"Unexplained native dimension change: {fixture}:{side}")
        fixtures[fixture] = baseline["inputs"]
        starts.setdefault(fixture, {})[side] = sig
    return fixtures, starts


def bind(root, case500_path=None):
    binding.require_no_ambient_options()
    source = preflight.CASE500 if case500_path is None else case500_path
    if run.sha256_path(source) != preflight.CASE500_SHA256:
        raise ValueError("Wrong pinned PGLib input")
    root.mkdir(exist_ok=False)
    shutil.copyfile(source, root / "case500.m")
    if run.sha256_path(root / "case500.m") != preflight.CASE500_SHA256:
        raise ValueError("PGLib input changed during the copy")
    hashes = snapshot_sources(root)
    admitted = {}
    for side in REVISIONS:
        command = [sys.executable, "-B", "-m", f"{run.PACKAGE}.study_worker", "admit", str(root), side]
        admitted[side] = json.loads(subprocess.check_output(
            command, cwd=run.ROOT, env=study.environment_for(root / "sources" / side / "src"), text=True,
        ))
    fixtures, starts = verify_admissions(admitted)
    record = dict(schema=study.SCHEMA, created_utc=run.utc(),
                  harness_commit=binding.git("rev-parse", "HEAD").decode().strip(),
                  revisions=REVISIONS, source_hashes=hashes, harness=harness_sources(),
                  environment=native_environment(), settings=settings(), margins=study.MARGINS,
                  fixtures=fixtures, starts=starts, work=study.work_matrix())
    verify_context(root, record)
    run.atomic_immutable_json(root / "binding.json", record)
    return run.sha256_path(root / "binding.json")
