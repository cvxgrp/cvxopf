"""Reconstruct the stall decisions, transfers, AC checks and economics without solving."""

import argparse
import csv
from hashlib import sha256
import json
import sys

import numpy as np

from cvxopf import build_opf_multistep
from tests.socp_matched import digest
from ..oracle import fixture
from ..summarize import recheck
from .method import ARMS
from .run import CASES, ROOT


def state(row):
    return row["diagnostics"]["z_sha256"]


def check_transition(row, control):
    first, patience, second = ARMS[row["method"]]
    trace = row["trace"]
    cut = source = None
    if patience is not None:
        # First flat stretch in the uninterrupted Anderson running minimum.
        ref = control["trace"]
        low = np.minimum.accumulate([t["gap"] for t in ref])
        flat = np.flatnonzero(low[patience:] == low[:-patience])
        if len(flat) and flat[0] + patience + 1 < len(ref):
            cut = int(flat[0] + patience + 1)
            source = int(np.argmin(low[:cut])) + 1
        n = cut or len(ref)
        if len(trace) < n or (cut is None and len(trace) != n):
            raise ValueError("Unexpected length of Anderson prefix")
        for x, y in zip(trace[:n], ref[:n]):
            if state(x) != state(y) or x["gap"] != y["gap"] or x["cost"] != y["cost"]:
                raise ValueError("Anderson prefix mismatch")

    transfer = row["handoff"]
    if cut is not None:
        if (transfer["after"], transfer["source"]) != (cut, source):
            raise ValueError("Wrong stall decision")
        z = np.empty(np.shape(transfer["z_real"]), dtype=complex)
        z.real, z.imag = transfer["z_real"], transfer["z_imag"]
        if not (
            sha256(z.tobytes()).hexdigest()
            == state(trace[source - 1])
            == state(trace[cut])
        ):
            raise ValueError("Did not restart from the complete best Z")
        if second == "broyden" and trace[cut]["diagnostics"]["broyden_memory"] != 0:
            raise ValueError("Broyden must start with empty history")
    elif transfer is not None:
        raise ValueError("Unexpected handoff")
    for t in trace:
        expected = second if cut and t["call"] > cut else first
        if t["diagnostics"]["accelerator"] != expected:
            raise ValueError("Unexpected accelerator")
    return dict(
        switch_after=cut,
        from_call=source,
        second_phase_calls=len(trace) - cut if cut else 0,
        first_audited_ac_pass=next(
            (t["call"] for t in trace if t.get("ac_feasible")), None
        ),
    )


def report(path):
    config = json.loads((path / "setup.json").read_text())
    for name, expected in config["sources"].items():
        if sha256((ROOT / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Changed execution code: {name}")
    rows = []
    for case in CASES:
        kw = fixture(case)
        build = build_opf_multistep(**kw)
        runs = {m: json.loads((path / f"{case}_{m}.json").read_text()) for m in ARMS}
        if len({x["seed"]["start_sha256"] for x in runs.values()}) != 1:
            raise ValueError("Mismatched starts")
        for name, row in runs.items():
            if row["outcome"] not in ("passed", "budget") or (
                row["case"],
                row["method"],
            ) != (case, name):
                raise ValueError(f"Incomplete or mislabeled {case} {name}")
            if row["seed"]["input_sha256"] != digest(kw):
                raise ValueError("Fixture mismatch")
            summary = recheck(row, kw, build)
            summary.update(check_transition(row, runs["anderson"]))
            rows.append(summary)
        cut = runs["restart40"]["handoff"]
        if cut:
            k = cut["after"]
            for a, b in zip(
                runs["restart40"]["trace"][k : k + 2],
                runs["hybrid40"]["trace"][k : k + 2],
            ):
                if state(a) != state(b):
                    raise ValueError("Mismatched restart or initial plain DR step")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    rows = report(ROOT / "results" / parser.parse_args().run_id)
    writer = csv.DictWriter(sys.stdout, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
