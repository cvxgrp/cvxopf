"""Serial endpoint verification. Published receipts, not progress messages, count."""

from datetime import datetime, timezone
import json
from pathlib import Path
from time import perf_counter
import os
import subprocess

import scipy
from tests.socp_matched import digest

from ..trust import batch, stationarity as st, guard
from ..correction import method
from . import witness, search


def read(path):
    return json.loads(path.read_text())


def inputs(name):
    return batch.RESULTS / "guard_001" / f"{name}_-1_fixed.json"


def settings():
    saved = read(batch.RESULTS / "guard_001/setup.json")
    base, _, ref = batch.archived()
    assert len(ref) == 8 and base == saved["base"]
    assert set(base["threads"].values()) == {"1"}
    assert all(os.getenv(k) == "1" for k in base["threads"])
    files = [__file__, witness.__file__, search.__file__, st.__file__, guard.__file__]
    return batch.json_value(
        dict(
            order=sorted(ref),
            base=base,
            scipy=scipy.__version__,
            solver=method.SOLVER,
            policy=dict(widths=st.WIDTHS, main=1e-4, radius=guard.TOP),
            sources={Path(f).name: batch.fingerprint(Path(f)) for f in files},
            dirty_scope=subprocess.check_output(
                ["git", "status", "--short", "--", str(batch.ROOT), "src/cvxopf"],
                text=True,
            ),
            inputs={
                k: dict(
                    archive=batch.fingerprint(inputs(k)),
                    fixture=digest(batch.history.fixture(k)),
                )
                for k in ref
            },
        )
    )


def one(name):
    src = read(inputs(name))
    assert src["key"] == [name, -1, "fixed"]
    final = src["steps"][-1]
    point = final["candidate"]
    kw = batch.history.fixture(name)
    build = batch.build_opf_multistep(**kw)
    audit = method.audit(build, kw, point)
    assert audit["passed"] and audit["cost"] == final["audit"]["cost"]
    cost = audit["cost"]
    rows = st.linearize(kw, st.coordinates(kw, point))
    arms = {}

    def add(key, fn, *args, **kwargs):
        start = perf_counter()
        w, s = fn(*args, **kwargs)
        r = dict(evidence=s)
        if w is not None:
            stamp = perf_counter()
            r.update(witness.measure(kw, w, point, cost))
            r.update(check_s=perf_counter() - stamp)
        r.update(elapsed_s=perf_counter() - start)
        arms[key] = r

    add("svd", witness.fit, kw, point, rows, clip=True)
    for width in st.WIDTHS:
        add(f"fit_{width}", witness.fit, kw, point, rows, width)
    add("tangent", search.replay, kw, build, src["steps"])
    add("sdp", search.sdp, name)
    return dict(
        arms=arms,
        audit=audit,
        endpoint=digest(point),
        returned=sum("numerical_lower" in r for r in arms.values()),
    )


def run(path, setup, resume, compute=one):
    path.mkdir(exist_ok=resume)
    header = path / "setup.json"
    if not resume:
        batch.publish(header, setup)
    if setup != read(header):
        raise ValueError("Input or execution identity mismatch")
    token = digest(setup)
    for i, name in enumerate(setup["order"], 1):
        dest = path / f"{name}.json"
        if not dest.exists():
            k = len(list(path.glob(name + ".*.start")))
            start = perf_counter()
            attempt = path / f"{name}.{k:03d}"
            # Incomplete attempts retain markers, never reused as results.
            marker = Path(str(attempt) + ".start")
            marker.touch(exist_ok=False)
            try:
                result = compute(name)
                data = dict(
                    name=name,
                    setup=token,
                    attempt=k,
                    wall_s=perf_counter() - start,
                    utc=datetime.now(timezone.utc).isoformat(),
                    **result,
                )
                temp = Path(str(attempt) + ".part")
                with temp.open("x") as f:
                    json.dump(batch.json_value(data), f, allow_nan=False)
                temp.rename(dest)
            except BaseException as exc:
                batch.publish(
                    Path(str(attempt) + ".failure.json"),
                    dict(error=repr(exc), elapsed_s=perf_counter() - start),
                )
                raise
        r = read(dest)
        if r["name"] != name or r["setup"] != token or not r["audit"]["passed"]:
            raise ValueError("Invalid receipt")
        print(
            i,
            name,
            r["returned"],
            "gaps (%)",
            {
                k: float(f"{v['gap_pct']:.6g}") if "gap_pct" in v else "failed"
                for k, v in r["arms"].items()
            },
            flush=True,
        )


if __name__ == "__main__":
    target, resume = batch.cli()
    run(target, settings(), resume)
