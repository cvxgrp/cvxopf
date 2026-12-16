"""Run from the repository root: python -m experiments.gridsfm_arizona."""

import argparse
import json
from pathlib import Path

from .inputs import INPUT_DIR, REVISION, SHA256, fetch, load_inputs


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Replay the Arizona 16:00 AC point without solving."
    )
    parser.add_argument("--input-dir", type=Path, default=INPUT_DIR)
    parser.add_argument(
        "--fetch",
        action="store_true",
        help="Only download and verify the pinned inputs.",
    )
    args = parser.parse_args()
    if args.fetch:
        fetch(args.input_dir)
        print(f"Verified both GridSFM inputs in {args.input_dir}")
        return

    from .replay import replay
    from .shunts import reconstruct_reactors

    model, ac = load_inputs(args.input_dir)
    reactors = reconstruct_reactors(model)
    frozen_path = Path(__file__).with_name("FROZEN_REPLAY.json")
    frozen = json.loads(frozen_path.read_text())
    if frozen["dataset_revision"] != REVISION or frozen["sha256"] != SHA256:
        raise ValueError("input identities differ from the frozen replay")
    expected = {
        int(k): v for k, v in frozen["additional_shunt_bs_pu_by_external_bus"].items()
    }
    if reactors.keys() != expected.keys() or any(
        not abs(reactors[k] - expected[k]) <= 1e-12 for k in expected
    ):
        raise ValueError(
            "reconstructed shunt locations or susceptances differ from the frozen replay"
        )
    metrics = replay(model, ac, reactors)
    print(
        json.dumps(
            {
                "classification": "published_point_replayed_without_solving",
                "dataset_revision": REVISION,
                "sha256": SHA256,
                "additional_shunt_bs_pu_by_external_bus": reactors,
                "metrics": metrics,
            },
            allow_nan=False,
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
