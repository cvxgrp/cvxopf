"""Create the compact device book from the verified Week004/005 batches, once."""

from dataclasses import asdict
from pathlib import Path

from .. import archive, physical, run
from . import replay


def export(week):
    lab = archive.lab
    root = lab.LAB / "results" / f"az_lossy_{week}_001"
    data, prices, old, proof, pin = archive.replay(week, 1, "verify")
    summary = lab.read(root / "summary.json")
    assert lab.digest(root / "summary.json") == replay.SUMMARY[week]
    assert summary["setup"] == lab.digest(root / "setup.json")
    assert lab.read(root / "setup.json")["config"] == run.config(pin)
    fleet = []
    for a, g, rec in zip(
        physical.fleet(data, prices), old, summary["units"], strict=True
    ):
        path = root / f"unit-{a.unit:03d}.json.gz"
        assert lab.digest(path) == rec["receipt"]
        r = lab.read(path)["result"]
        assert dict(run.verify(a, g, r), receipt=rec["receipt"]) == rec
        fleet.append(dict(inputs=asdict(a), archived=g, result=r))
    book = dict(
        week=week,
        fleet=fleet,
        summary=summary,
        summary_sha=replay.SUMMARY[week],
        fixed_lower=proof["fixed_lower"],
        upper=proof["upper"],
    )
    replay.verify(book)
    path = Path(__file__).with_name(f"week{week:03d}.json.gz")
    if not path.exists():
        lab.publish(path, book)
    assert lab.raw(lab.read(path)) == lab.raw(book)
    print(lab.digest(path))


if __name__ == "__main__":
    for week in (4, 5):
        export(week)
