"""Verify that wide-initialization feedback reuses only identical prefixes."""

from collections import Counter

from . import batch, cold, economics as econ, feedback, guard, replay_cold, screen, wide
from .audit_economic import read
from .replay_guard import manifest, require
from ..adaptive import report as audit


def validate(key, r, prior, kw, build):
    anchor, price = cold.initialize(kw, build, "angle")
    v = (
        anchor
        if key[1] == -1
        else screen.origin(key[0], key[1], anchor, build.data["ref"])
    )
    audit.match(v, prior["initial"])
    center = paid = halves = fresh = 0
    base = None
    radius = guard.TOP
    stop = False
    new = False
    for j, s in enumerate(r["steps"]):
        require(not stop and paid < econ.CAP, "Advanced after stop")
        new = new or radius != guard.TOP
        require(
            s["shared"] != new and s["radius"] == radius and s["center"] == center,
            "Motion",
        )
        if not new:
            original = prior["steps"][j]
            require(all(original[k] == s[k] for k in original), "Prefix changed")
        else:
            fresh += 1
        if s["outcome"] != "screened":
            paid += 1
            if center:
                price = econ.prices(kw, v)
            replay_cold.verify_step(build, kw, s, v, price)
        if s["outcome"] == "miss":
            agg = feedback.agreement(kw, build, v, base, s) if center else None
            audit.match(agg, s["agreement"])
            base = feedback.actual(kw, s["candidate"], s["audit"])
            radius = guard.resize(radius, s["max_step"], agg)
            require(s["next_radius"] == radius, "Wrong response")
            center, v = paid, s["candidate"]
        elif s["outcome"] == "screened" or s["native"]["status"] == "PrimalInfeasible":
            if not center:
                halves += 1
                require(halves <= screen.HALVES, "Halving limit")
                v = guard.restore.blend(v, anchor)
            elif radius < guard.TOP:
                radius = guard.TOP
            else:
                stop = True
        else:
            stop = True
    require(
        paid == r["paid"] and (stop or paid == econ.CAP),
        "Wrong call count or short path",
    )
    last = r["steps"][-1]
    original = prior["steps"][-1]
    valid = last["outcome"] == original["outcome"] == "passed"
    statuses = Counter(s.get("native", {}).get("status") for s in r["steps"])
    return dict(
        case=key[0],
        draw=key[1],
        result=last["outcome"],
        paid=paid,
        new=fresh,
        shared=paid - fresh,
        fixed_calls=sum(s["outcome"] != "screened" for s in prior["steps"]),
        cost_delta=(last["audit"]["cost"] - original["audit"]["cost"])
        if valid
        else None,
        almost_solved=statuses["AlmostSolved"],
        infeasible=statuses["PrimalInfeasible"],
        skips=statuses[None],
    )


def rows():
    for key in manifest("wide", wide):
        r = read(batch.record(batch.RESULTS / "wide_001", key))
        prior, sha = wide.donor(key)
        require(
            r["source"] == sha and r["key"] == key and r["replay_only"], "Wrong source"
        )
        kw = batch.history.fixture(key[0])
        yield validate(key, r, prior, kw, batch.build_opf_multistep(**kw))


if __name__ == "__main__":
    replay_cold.emit(list(rows()))
