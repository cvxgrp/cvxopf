"""Predeclared proximity controls reusing the historical correction implementation."""

from . import batch
from ..adaptive import run

RADII = {"wide32": 0.032, "wide64": 0.064}


def experiment(policy, build, kw, origin):
    center = origin
    result = []
    for i in range(run.method.LIMIT):
        r = RADII[policy]
        step = run.trial(r, build, kw, center, origin)
        result.append(dict(radius=r, center=i, **step))
        if step["outcome"] != "miss":
            break
        center = step["candidate"]
    return result


def settings(policy, cases, base):
    keys = [(*k, policy) for k in cases]
    return batch.setup_for(
        base, cases, keys, dict(r=RADII[policy], limit=run.method.LIMIT), [__file__]
    )


if __name__ == "__main__":
    path, resume = batch.cli()
    policy = {"trust_001": "wide32", "trust_002": "wide64"}[path.name]
    base, cases, _ = batch.archived()
    batch.execute(path, settings(policy, cases, base), cases, experiment, resume)
