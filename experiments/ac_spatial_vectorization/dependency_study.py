"""Work lists and historical admission for the nine-case dependency comparison."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from experiments.case118_tracy_2021.e3 import input_digest

from . import binding, run, study, study_binding


WINDOW = "hour-6047"
HISTORICAL = run.HERE / "results/production_study_001"
HISTORICAL_SHA = "7de0058963880df4c30bd29604e256cd4c611432d11d51f334bbc65413579259"
REVISIONS = {
    **study_binding.REVISIONS,
    "combined": "6f6758273c1bde06bb3753c646780b843a811123",
}
STACKS = {
    "pinned": {"cvxpy": "1.9.3", "sparsediffpy": "0.6.1"},
    "upgraded": {"cvxpy": "1.9.4", "sparsediffpy": "0.10.0"},
}


def reused_groups():
    """Only baseline and maps-only rows are compatible with the new study."""
    return [u for u in study.work_matrix() if u["revision"] in {"baseline", "maps-only"}]


def work_matrix(stack):
    window = [
        dict(id=f"{WINDOW}:{side}", fixture=WINDOW, revision=side, phase="group", repetitions=[1])
        for side in ("combined", "baseline")
    ]
    original = study.work_matrix()
    if stack == "pinned":
        reused_ids = {u["id"] for u in reused_groups()}
        return window + [u for u in original if u["id"] not in reused_ids]
    if stack == "upgraded":
        return original + window
    raise ValueError(f"Unknown dependency stack: {stack}")


def snapshot_sources(root):
    """Create fresh experiment-private builder snapshots, not a source checkout."""
    hashes = {side: binding.source_snapshot(root, side, rev) for side, rev in REVISIONS.items()}
    ac_file = study_binding.AC_FILE
    for a, b, expected in (
        ("baseline", "maps-only", study_binding.MAPS_FILES),
        ("maps-only", "combined", {ac_file}),
    ):
        changed = {k for k in hashes[a].keys() | hashes[b].keys() if hashes[a].get(k) != hashes[b].get(k)}
        if changed != expected:
            raise ValueError(f"Unexpected production source changes: {a} vs {b}: {sorted(changed)}")
    before, _, after = study_binding.limit_source(root / "sources/maps-only" / ac_file)
    c_before, ci_limits, c_after = study_binding.limit_source(root / "sources/combined" / ac_file)
    if (before, after) != (c_before, c_after):
        raise ValueError("The CI-fixed combined builder also differs outside the thermal helper")
    target = root / "sources/limits-only" / ac_file
    before, _, after = study_binding.limit_source(target)
    target.write_text(before + ci_limits + after)
    hashes["limits-only"][ac_file] = run.sha256_path(target)
    return hashes


def admit_retained(root=HISTORICAL):
    """Admit the 13 unchanged samples from their original supervised receipts."""
    study.verify_authority(root, HISTORICAL_SHA)
    bound = run.read(root / "binding.json")
    study.check_binding(bound)
    if any(bound["environment"]["packages"][k] != v for k, v in STACKS["pinned"].items()):
        raise ValueError("Historical results did not use the pinned stack")
    progress = study.status(root)
    samples = {}
    for unit in reused_groups():
        identity, fixture, side = unit["id"], unit["fixture"], unit["revision"]
        if bound["revisions"][side] != REVISIONS[side]:
            raise ValueError(f"Historical {side} is not the selected source revision")
        group = progress["groups"][identity]
        if group["unit"] != unit or identity not in progress["terminal"]:
            raise ValueError(f"Historical group not finalized: {identity}")
        for repeat in unit["repetitions"]:
            row = group["repetitions"].get(repeat, {})
            if row.get("disposition") != "accepted" or row.get("audit_passed") is not True:
                raise ValueError(f"Historical sample not accepted: {identity}:{repeat}")
            path = root / row["path"]
            result = run.check_publication(path, "solve")
            verified = run.read(path / "verified-start.json.gz")
            observed = run.read(path / "start.json.gz")
            signature = bound["starts"][fixture][side]
            native_options = {"linear_solver": "mumps", "max_iter": 3000, **observed["applied_options"]}
            if (verified["signature"] != signature
                    or input_digest(observed["physical_start"]) != signature["physical_start_sha256"]
                    or native_options != signature["native_options"]
                    or result["metrics"]["native_options_sha256"] != input_digest(native_options)
                    or result["metrics"]["common_coordinates_sha256"] != signature["common_sha256"]
                    or not (math.isfinite(t := result["metrics"]["build_to_extraction_seconds"]) and t > 0)):
                raise ValueError(f"Historical start, options or timing differs: {identity}:{repeat}")
            samples[f"{identity}:{repeat}"] = dict(
                path=row["path"],
                completion_sha256=run.sha256_path(path / "completion.json"),
                supervision_sha256=run.sha256_path(path.parent / "supervision.json"),
            )
    return dict(binding_sha256=HISTORICAL_SHA, samples=samples)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("matrix", "retained"))
    parser.add_argument("--historical", type=Path, default=HISTORICAL)
    args = parser.parse_args()
    record = (admit_retained(args.historical) if args.action == "retained" else
              {stack: work_matrix(stack) for stack in STACKS})
    print(json.dumps(record, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
