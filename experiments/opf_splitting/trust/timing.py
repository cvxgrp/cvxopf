"""Counterbalanced fresh-model repetitions; no new solver settings."""

from itertools import permutations

from . import batch, cold, economics as econ, reuse


def rotation(names):
    names = sorted(names)
    treatments = list(permutations(reuse.POLICIES))
    for r in range(len(treatments)):
        for name in names[r:] + names[:r]:
            for policy in treatments[(r + names.index(name)) % len(treatments)]:
                yield name, r, policy


def settings():
    base, _, ref = batch.archived()
    return batch.setup_for(
        base,
        {},
        rotation(ref),
        dict(
            radius=econ.RADIUS,
            cap=econ.CAP,
            warm_start=False,
            solver=reuse.method.SOLVER,
            repeats=6,
        ),
        [__file__, cold.__file__, econ.__file__, reuse.__file__],
    )


if __name__ == "__main__":
    path, resume = batch.cli()
    if path.name != "timing_001":
        raise ValueError("Wrong batch")
    reuse.collect(path, resume, settings(), reuse.evaluate)
