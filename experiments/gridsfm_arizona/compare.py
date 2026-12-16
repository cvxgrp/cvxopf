"""Read and independently recheck a completed snapshot pair without optimizing."""

import argparse
import hashlib
import json

import numpy as np

from . import inputs, snapshots
from .snapshot_audit import audit


def verify_pair(label):
    points = {}
    common = None
    for hour in snapshots.HOURS:
        directory = snapshots.attempt_path(label, hour)

        def read(name):
            return json.loads((directory / name).read_bytes())

        status = read("status.json")
        if status["outcome"] != "accepted" or status["returncode"] != 0:
            raise ValueError(f"{hour}: no accepted completion")
        for name in (
            "request.json",
            "model.json",
            "worker.log",
            "start.json",
            "point.json",
            "solver.json",
            "result.json",
        ):
            if (
                hashlib.sha256((directory / name).read_bytes()).hexdigest()
                != status["sha256"][name]
            ):
                raise ValueError(f"{hour}: changed artifact {name}")

        model, reactors, build = snapshots.prepare(hour)
        info, result, point = (
            read("model.json"),
            read("result.json"),
            read("point.json"),
        )
        if (
            info["hour"] != hour
            or info["profile"] != snapshots.profile(model)
            or info["additional_bs_pu"] != {str(k): v for k, v in reactors.items()}
            or info["revision"] != inputs.REVISION
            or result["native_status"] != 0
            or result["status"] != "optimal"
            or result["outcome"] != "accepted"
        ):
            raise ValueError(f"{hour}: unexpected case or solver outcome")
        identity = [
            info[key] for key in ("sources", "environment", "settings", "limits")
        ]
        identity.append(status["sha256"]["start.json"])
        if common is not None and identity != common:
            raise ValueError("different starts, code, environment or settings")
        common = identity
        check = audit(model, reactors, build, point["primal"], point["cost"])
        if check["failed"]:
            raise ValueError(f"{hour}: {check['failed']}")
        qg = np.array(point["primal"]["Qg"])
        battery = [
            model["gen"][k]["fuel_type"] == "battery"
            for k in sorted(model["gen"], key=int)
        ]
        points[hour] = dict(
            **info["profile"],
            **check,
            iterations=status["iterations"],
            ipopt_seconds=status["ipopt_seconds"],
            solve_seconds=result["solve_seconds"],
            worker_seconds=status["wall_seconds"],
            total_q_mvar=model["baseMVA"] * sum(qg),
            battery_q_mvar=model["baseMVA"] * sum(qg[battery]),
        )
        if hour == "16h":
            afternoon = point["primal"]

    # Only the post-solve comparison needs the published AC result.
    model, ref = inputs.load_inputs(inputs.INPUT_DIR)
    cost = ref["objective"]
    diff = points["16h"]["cost_per_hour"] - cost
    delta = {}
    for var, group, field, scale in (
        ("Pg", "gen", "pg", model["baseMVA"]),
        ("Qg", "gen", "qg", model["baseMVA"]),
        ("v", "bus", "vm", 1),
        ("theta", "bus", "va", 180 / np.pi),
    ):
        values = [
            ref["solution"][group][k][field] for k in sorted(model[group], key=int)
        ]
        delta[var] = scale * np.max(abs(np.ravel(afternoon[var]) - values))
    return dict(
        snapshots=points,
        start_sha256=common[-1],
        published_cost_per_hour=cost,
        difference_per_hour=diff,
        relative_difference=diff / cost,
        within_relative_1e_6=abs(diff / cost) <= 1e-6,
        max_deltas_mw_mvar_pu_deg=delta,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label")
    print(json.dumps(verify_pair(parser.parse_args().label), indent=2, allow_nan=False))
