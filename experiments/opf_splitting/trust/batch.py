"""Small, serial batches of independent AC correction experiments."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from time import perf_counter

from cvxopf import build_opf_multistep
from tests.socp_matched import digest, json_value

from ..adaptive import run as history
from ..correction import method
from ..correction.run import fingerprint, publish

ROOT = history.ROOT
RESULTS = ROOT / "results"


def archived():
    setup, cases, ref = history.prepare()
    setup.update(source="early_001", threads=setup["execution"]["threads"])
    for field in ("order", "radii", "screen_eps", "limit"):
        setup.pop(field)
    return setup, cases, ref


def setup_for(base, cases, keys, policy, files):
    return json_value(
        dict(
            base=base,
            policy=policy,
            order=[list(k) for k in keys],
            inputs={
                f"{name}_{k}": dict(
                    call=v["call"], candidate=v["candidate"], source=v["source"]
                )
                for (name, k), v in cases.items()
            },
            code={str(Path(f).name): fingerprint(Path(f)) for f in (__file__, *files)},
        )
    )


def record(path, key):
    return path / ("_".join(map(str, key)) + ".json")


def validate(row, key, src):
    if row["key"] != list(key) or any(
        row[k] != src[k] for k in ("call", "candidate", "source")
    ):
        raise ValueError("Mismatched starting point")
    if not row["steps"] or not 0 < row["setup_s"] <= row["wall_s"]:
        raise ValueError("Missing attempts or time")
    if any(s["outcome"] == "passed" and not s["audit"]["passed"] for s in row["steps"]):
        raise ValueError("Missing audited success")


def evaluate(key, src, experiment):
    name, _, policy = key
    started = datetime.now(timezone.utc).isoformat()
    start = perf_counter()
    kw = history.fixture(name)
    build = build_opf_multistep(**kw)
    if digest(src["origin"]) != src["candidate"]:
        raise ValueError("Changed source voltage or dispatch")
    before = method.audit(build, kw, src["origin"])
    ready = perf_counter()
    steps = experiment(policy, build, kw, src["origin"])
    return json_value(
        dict(
            key=list(key),
            call=src["call"],
            candidate=src["candidate"],
            source=src["source"],
            started=started,
            initial=before,
            steps=steps,
            setup_s=ready - start,
            wall_s=perf_counter() - start,
        )
    )


def execute(path, setup, cases, experiment, resume=False):
    if set(setup["base"]["threads"].values()) != {"1"}:
        raise ValueError("Set all numerical threads to one")
    path.mkdir(exist_ok=resume)
    manifest = path / "setup.json"
    if resume:
        if json.loads(manifest.read_text()) != setup or any(path.glob("*.started")):
            raise ValueError(
                "Changed setup or interrupted trial; inspect before resuming"
            )
    else:
        publish(manifest, setup)
    for i, key in enumerate(setup["order"], 1):
        src = cases[tuple(key[:2])]
        dest = record(path, key)
        if dest.exists():
            validate(json.loads(dest.read_text()), key, src)
            continue
        marker = dest.with_suffix(".started")
        marker.touch(exist_ok=False)
        row = evaluate(key, src, experiment)
        validate(row, key, src)
        marker.write_text(json.dumps(row, allow_nan=False) + "\n")
        marker.rename(dest)
        steps = row["steps"]
        print(
            f"{i}/{len(setup['order'])}",
            *key,
            len(steps),
            steps[-1]["outcome"],
            round(row["wall_s"], 4),
            flush=True,
        )


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if not args.run_id.isidentifier():
        parser.error("Choose a simple run ID")
    return RESULTS / args.run_id, args.resume
