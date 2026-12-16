"""One additional charged update on the sole failed seed-only control."""

import json
from . import batch
from .seed import all_starts
from ..adaptive.run import trial
from ..correction.run import fingerprint

PREVIOUS = batch.RESULTS / "trust_003/case30_ramp_0_wide64.json"


def last():
    previous = json.loads(PREVIOUS.read_text())
    if len(previous["steps"]) != 3 or previous["steps"][-1]["outcome"] != "miss":
        raise ValueError("Expected a three-update miss")
    return previous


def experiment(policy, build, kw, origin):
    prev = last()
    if prev["candidate"] != batch.digest(origin):
        raise ValueError("Changed objective anchor")
    step = trial(0.064, build, kw, prev["steps"][-1]["candidate"], origin)
    return [dict(center=3, radius=0.064, **step)]


if __name__ == "__main__":
    path, resume = batch.cli()
    if path.name != "trust_004":
        raise ValueError("Wrong output")
    base, cases, _ = all_starts()
    key = ("case30_ramp", 0)
    cases = {key: cases[key]}
    setup = batch.setup_for(
        base,
        cases,
        [(*key, "fourth")],
        dict(radius=0.064, previous=fingerprint(PREVIOUS)),
        [__file__, __file__.replace("fourth.py", "seed.py")],
    )
    batch.execute(path, setup, cases, experiment, resume)
