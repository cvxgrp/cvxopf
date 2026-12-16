"""Create the compact device book from the verified Week003 batch, once."""

from dataclasses import asdict

from .. import archive, physical, run
from . import replay


def export():
    lab = archive.lab
    root = lab.LAB / "results" / "az_recovery_001"
    data, prices, old, proof, pin = archive.replay(1, "verify")
    summary = lab.read(root / "summary.json")
    assert lab.digest(root / "summary.json") == replay.SUMMARY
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
        fleet=fleet,
        summary=summary,
        summary_sha=replay.SUMMARY,
        fixed_lower=proof["fixed_lower"],
        upper=proof["upper"],
    )
    replay.verify(book)
    lab.publish(replay.BOOK, book)
    print(lab.digest(replay.BOOK))


if __name__ == "__main__":
    export()
