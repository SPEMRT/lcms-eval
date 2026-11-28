"""iyon_orani_spesifikasyonu.md test senaryosu."""
import pytest

from lcms_eval import ion_ratio as ir

CALS = [(10000, 4300), (25000, 11500), (50000, 22000), (100000, 46000), (200000, 90000)]


def _cal_list(levels=None):
    levels = levels or [f"L{i}" for i in range(1, 6)]
    return [(f"Kal {i + 1}", levels[i], ir.compute_ratio(q, l)) for i, (q, l) in enumerate(CALS)]


def test_reference_and_range_fixed_30():
    cfg = ir.IonRatioConfig()
    ref = ir.compute_reference(_cal_list(), cfg)
    assert ref.value == pytest.approx(44.8) and ref.n == 5
    a = ir.judge(ir.compute_ratio(30000, 15600), ref.value, cfg)
    assert (a.low, a.high) == (pytest.approx(31.36), pytest.approx(58.24))
    assert a.ratio == pytest.approx(52.0) and a.decision == ir.PASS
    b = ir.judge(ir.compute_ratio(30000, 7500), ref.value, cfg)
    assert b.ratio == pytest.approx(25.0) and b.decision == ir.FAIL
    assert b.deviation == pytest.approx((25 - 44.8) / 44.8 * 100)
    c = ir.judge(ir.compute_ratio(0, 7500), ref.value, cfg)
    assert c.ratio is None and c.decision == ir.NA


def test_tiered_mode():
    cfg = ir.IonRatioConfig(tolerance_mode=ir.TOL_TIERED)
    j = ir.judge(52.0, 44.8, cfg)
    assert j.tolerance == 0.25
    assert (j.low, j.high) == (pytest.approx(33.6), pytest.approx(56.0)) and j.decision == ir.PASS
    assert [ir.tiered_tolerance(x) for x in (60, 50, 30, 20, 15, 10, 5)] == [0.20, 0.25, 0.25, 0.30, 0.30, 0.50, 0.50]


def test_exclusions_and_invalid_values():
    cfg = ir.IonRatioConfig(exclude_cal_levels=["L1"])
    ref = ir.compute_reference(_cal_list(), cfg)
    assert ref.n == 4 and ref.value == pytest.approx((46 + 44 + 46 + 45) / 4)
    assert ir.compute_ratio(-5, 10) is None and ir.compute_ratio(10, float("nan")) is None
    assert ir.compute_ratio(10, -1) is None
    cals = _cal_list() + [("Kal başarısız", "L6", None)]
    ref = ir.compute_reference(cals, ir.IonRatioConfig())
    assert ref.n == 5 and any("başarısız" in x for x in ref.excluded)
    assert ir.compute_reference([], ir.IonRatioConfig()).value is None
    assert ir.judge(50.0, None, ir.IonRatioConfig()).decision == ir.NA


def test_level_matching_is_tolerant():
    cfg = ir.IonRatioConfig(exclude_cal_levels=["0,02 PPB"])
    ref = ir.compute_reference([("a", "0.02 ppb", 10.0), ("b", "0.05 ppb", 20.0)], cfg)
    assert ref.n == 1 and ref.value == 20.0


def test_fixed_reference_mode():
    cfg = ir.IonRatioConfig(reference_mode=ir.REF_FIXED, fixed_reference=40.0)
    ref = ir.compute_reference(_cal_list(), cfg)
    assert ref.value == 40.0 and ref.mode == ir.REF_FIXED
    assert ir.compute_reference([], ir.IonRatioConfig(reference_mode=ir.REF_FIXED)).value is None


def test_rsd():
    ref = ir.compute_reference(_cal_list(), ir.IonRatioConfig())
    import statistics
    vals = [43, 46, 44, 46, 45]
    assert ref.rsd == pytest.approx(100 * statistics.stdev(vals) / statistics.mean(vals))


def test_combine_rules():
    assert ir.combine([ir.PASS, ir.PASS]) == ir.PASS
    assert ir.combine([ir.PASS, ir.FAIL]) == ir.FAIL
    assert ir.combine([ir.PASS, ir.NA]) == ir.NA
    assert ir.combine([ir.FAIL, ir.PASS], ir.RULE_ANY) == ir.PASS
    assert ir.combine([ir.FAIL, ir.NA], ir.RULE_ANY) == ir.FAIL
    assert ir.combine([]) == ir.NA
