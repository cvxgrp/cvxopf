from experiments.opf_splitting.trust import guard


def test_resize_limits_and_rules():
    assert guard.resize(0.128, 0.103, None) == 0.256
    assert guard.resize(0.128, 0.103, dict(ratio=0.5)) == 0.128
    assert guard.resize(0.128, 0.103, dict(ratio=0.1)) == 0.064
    assert guard.resize(0.128, 0.103, dict(ratio=None)) == 0.064
    assert guard.resize(0.128, 0.008, dict(ratio=0.9)) == 0.064
    assert guard.resize(0.016, 0.001, None) == 0.016
    assert guard.resize(0.256, 0.256, None) == 0.256


def test_disjoint_starts():
    assert set(guard.JOBS).isdisjoint(range(8))
    assert len(guard.JOBS) == 9
