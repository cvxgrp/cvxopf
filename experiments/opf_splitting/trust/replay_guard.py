"""Reconstruct sparse/guarded paths, acceptance, rejections, pricing and costs."""

from collections import Counter
import numpy as np

from . import (
    batch,
    cold,
    economics as econ,
    feedback,
    guard,
    loose,
    physical,
    replay_cold as replay,
    restore,
    retry,
    screen,
    sparse_loss,
    stationarity,
)
from ..adaptive import report as audit
from .audit_economic import read, direct

BATCHES = {
    "sparse": sparse_loss,
    "tangent_screen": screen,
    "retry": retry,
    "loose": loose,
    "guard": guard,
}


def require(test, reason):
    if not test:
        raise ValueError(reason)


def directory(run):
    return batch.RESULTS / (run + "_001")


def manifest(run, mod):
    path = directory(run)
    saved = read(path / "setup.json")
    require(saved == mod.settings(), "Source or order")
    require(not any(path.glob("*.started")), "Interrupted")
    require(
        set(path.glob("*.json"))
        == {path / "setup.json", *(batch.record(path, k) for k in saved["order"])},
        "Changed roster",
    )
    return saved["order"]


def check_screen(kw, build, s, v):
    check = screen.inspect(kw, build, v)
    saved = s["check"]
    for k in ("line", "injection", "reject", "error"):
        audit.match(check[k], saved[k])
    require(0 < saved["screen_s"] < np.inf, "Screen time")
    return check["reject"]


def simulate(row, kw, build, run, anchor, price):
    case, k, mode = row["key"]
    prior = 0
    prior_s = 0
    adaptive = mode == "adaptive"
    first = 0.128 if adaptive else guard.TOP
    is_guard = run == "guard"
    limit = econ.CAP
    scored = run in ("retry", "loose")
    if scored:
        donor, sha = retry.source(case, k)
        require(
            row["source"] == sha and donor["key"] == [case, k, "screen"], "Wrong donor"
        )
        prior = sum(s["outcome"] != "screened" for s in donor["steps"])
        prior_s = donor["wall_s"]
        require(prior == row["paid"] and prior_s == row["prior_s"], "Prior costs")
        v = donor["steps"][-2]["candidate"]
        price = econ.prices(kw, v)
        audit.match(price, donor["steps"][-1]["price"])
        r = (
            loose.RADII[mode]
            if run == "loose"
            else (0.064 if mode.endswith("box") else None)
        )
    elif run == "sparse":
        v = anchor
        r = sparse_loss.MODES[mode]
        factor = physical.incidence(kw["case"])
        require(physical.gram_error(factor, build.data["Ybus"]) < 1e-9, "Wrong gram")
        g = physical.rectangular(factor)
        require(row["factor_shape"] == list(g.shape) and row["nnz"] == g.nnz, "Factor")
    else:
        v = anchor if k == -1 else screen.origin(case, k, anchor, build.data["ref"])
        r = first if is_guard else None
    replay.validate_clocks(row)
    audit.match(v, row["initial"])
    calls = halves = center = 0
    predicted = None
    clocks = row["setup_s"]
    for i, s in enumerate(row["steps"]):
        require((s["center"], s.get("radius")) == (center, r), "Center/radius")
        require(s.get("halves", 0) == halves, "Displacement")
        precheck = not center and (is_guard or mode == "screen")
        require(("check" in s) == precheck, "Screen coverage")
        rejected = precheck and check_screen(kw, build, s, v)
        clocks += sum(
            s.get(key, 0) for key in ("build_s", "solve_s", "audit_s", "decision_s")
        )
        clocks += s.get("check", {}).get("screen_s", 0)
        cont = False
        blend = False
        if rejected:
            require(s["outcome"] == "screened" and "native" not in s, "Wrong skip")
            blend = halves < screen.HALVES
        else:
            calls += 1
            if center:
                price = econ.prices(kw, v)
            replay.verify_step(build, kw, s, v, price)
            if s["outcome"] == "miss":
                if adaptive:
                    agreement = (
                        feedback.agreement(kw, build, v, predicted, s)
                        if center
                        else None
                    )
                    audit.match(agreement, s["agreement"])
                    predicted = feedback.actual(kw, s["candidate"], s["audit"])
                    r = guard.resize(r, s["max_step"], agreement)
                    require(r == s["next_radius"], "Resize")
                center, v, cont = calls, s["candidate"], True
            elif s["native"]["status"] == "PrimalInfeasible":
                if adaptive and r < guard.TOP:
                    r, cont = guard.TOP, True
                elif (is_guard or run == "tangent_screen") and not center:
                    blend = halves < screen.HALVES
        if blend:
            v = restore.blend(v, anchor)
            halves += 1
            r = first if is_guard else None
            cont = True
        require(
            (cont and calls + prior < limit) == (i < len(row["steps"]) - 1),
            "Wrong stop",
        )
    require(calls + prior <= limit and clocks <= row["wall_s"], "Missed budget")
    return calls, prior, prior_s


def paired_screen(r):
    case, k, _ = r["key"]
    donor = read(batch.record(directory("tangent_screen"), (case, k, "blind")))
    require(len(donor["steps"]) == len(r["steps"]), "Paired lengths")
    for a, b in zip(donor["steps"], r["steps"], strict=True):
        require(a["halves"] == b["halves"], "Changed paired trial")
        if b["outcome"] == "screened":
            require(a["native"]["status"] == "PrimalInfeasible", "False positive")
        else:
            audit.match(a.get("candidate"), b.get("candidate"))
            require(a["native"]["status"] == b["native"]["status"], "Status")


def rows():
    for run, mod in BATCHES.items():
        order = manifest(run, mod)
        for case in sorted(set(k[0] for k in order)):
            kw = batch.history.fixture(case)
            build = batch.build_opf_multistep(**kw)
            anchor, p = cold.initialize(kw, build, "angle")
            ip = read(batch.history.SOURCE / f"{case}_ipopt.json")
            direct(
                kw,
                ip["candidate"],
                audit.checked(build, kw, ip["candidate"], ip["audit"]),
            )
            relaxed = read(batch.RESULTS / "seed_001" / f"{case}.json")
            require(relaxed["info"]["relaxation_passed"], "Relaxation not accepted")
            for key in order:
                if key[0] != case:
                    continue
                r = read(batch.record(directory(run), key))
                require(r["key"] == key, "Changed key")
                calls, prior, paid = simulate(r, kw, build, run, anchor, p)
                if key[-1] == "screen":
                    paired_screen(r)
                # A precheck does not instantiate a model, consume solver
                # budget or have a native status. Its time remains in wall_s.
                attempted = [s for s in r["steps"] if s["outcome"] != "screened"]
                require(
                    attempted and attempted[-1] is r["steps"][-1], "Unsolved endpoint"
                )
                out = replay.summary(dict(r, steps=attempted), ip, run, paid)
                statuses = Counter(
                    s.get("native", {}).get("status") for s in r["steps"]
                )
                out.update(
                    draw=key[1],
                    calls=calls,
                    total_calls=prior + calls,
                    skip=statuses[None],
                    infeasible=statuses["PrimalInfeasible"],
                    final_native=r["steps"][-1].get("native", {}).get("status"),
                    diagnostic_s=sum(
                        s.get("check", {}).get("screen_s", 0) for s in r["steps"]
                    ),
                )
                if out["outcome"] == "passed":
                    out["socp_separation_pct"] = 100 * (
                        out["cost"] / relaxed["info"]["cost"] - 1
                    )
                    if run == "guard":
                        out["stationarity"] = stationarity.summarize(
                            kw, r["steps"][-1]["candidate"]
                        )["relative"]
                yield out


if __name__ == "__main__":
    replay.emit(list(rows()))
