"""Kalibrasyon eğrisi ve metot oluşturma testleri."""
from pathlib import Path

import numpy as np
import pytest

from lcms_eval import calibration as cal
from lcms_eval.parser import parse_number, read_labsolutions_txt

ROOT = Path(__file__).resolve().parent.parent
KALB = ROOT / "sample_data" / "drug_nps" / "0.5 ppb kalb_008.txt"
needs_data = pytest.mark.skipif(not KALB.exists(), reason="Drug+NPS kalibratörü (sample_data/drug_nps/0.5 ppb kalb_008.txt) yok.")
X = [0.01, 0.02, 0.05, 0.1, 0.2, 0.5]


def test_perfect_linear_and_inverse():
    for w in (cal.W_NONE, cal.W_X, cal.W_X2):
        c = cal.fit(X, [2.0 * x + 0.1 for x in X], cal.LINEAR, w)
        assert (c.a1, c.a0, c.r2) == (pytest.approx(2.0), pytest.approx(0.1), pytest.approx(1.0))
        assert c.concentration(2.0 * 0.3 + 0.1) == pytest.approx(0.3)
        assert (c.xmin, c.xmax, c.n) == (0.01, 0.5, 6)


def test_perfect_quadratic_and_inverse():
    y = [0.5 * x * x + 1.5 * x + 0.02 for x in X]
    c = cal.fit(X, y, cal.QUADRATIC, cal.W_X)
    assert (c.a2, c.a1, c.a0) == (pytest.approx(0.5), pytest.approx(1.5), pytest.approx(0.02))
    assert c.concentration(0.5 * 0.37 ** 2 + 1.5 * 0.37 + 0.02) == pytest.approx(0.37)


def test_weighted_fit_matches_numpy():
    rng = np.random.default_rng(3)
    y = [2.0 * x + 0.01 + rng.normal(0, 0.05 * x) for x in X]
    for w, wn in ((cal.W_NONE, np.ones(6)), (cal.W_X, 1 / np.array(X)), (cal.W_X2, 1 / np.array(X) ** 2)):
        c = cal.fit(X, y, cal.LINEAR, w)
        a1, a0 = np.polyfit(X, y, 1, w=np.sqrt(wn))
        assert (c.a1, c.a0) == (pytest.approx(a1, rel=1e-9), pytest.approx(a0, rel=1e-7, abs=1e-12))


def test_too_few_points():
    assert cal.fit([0.1], [1.0]) is None
    assert cal.fit([0.1, 0.1], [1.0, 1.1]) is None
    assert cal.fit([0.1, 0.2], [1.0, 2.0], cal.QUADRATIC) is None


@needs_data
def test_labsolutions_concentrations_reproduced():
    """(alan / ISTD alanı − Constant) / 1st = LabSolutions Conc. (tüm hedef maddeler)."""
    from lcms_eval.method_builder import method_from_labsolutions
    f = read_labsolutions_txt(KALB)
    m = method_from_labsolutions(f)
    rows = {r["Name"]: r for r in f.quant_results}
    istd_area = {a.name: parse_number(rows[a.name]["Area"]) for a in m.analytes
                 if a.is_istd and rows.get(a.name, {}).get("Area")}
    checked = 0
    for a in m.analytes:
        r = rows.get(a.name)
        if a.is_istd or not r or not r.get("Area") or a.ls_curve_a1 is None or a.istd not in istd_area:
            continue
        curve = cal.Curve("linear", "none", 0.0, a.ls_curve_a1, a.ls_curve_a0, None, 0, 0, 1)
        conc = curve.concentration(parse_number(r["Area"]) / istd_area[a.istd])
        assert conc == pytest.approx(parse_number(r["Conc."]), abs=0.0015), a.name
        checked += 1
    assert checked >= 30


@needs_data
def test_method_builder_reproduces_drug_nps_method():
    from lcms_eval.method import load_method
    from lcms_eval.method_builder import method_from_labsolutions
    m = method_from_labsolutions(read_labsolutions_txt(KALB))
    assert len(m.analytes) == 45
    draft = load_method(ROOT / "methods" / "drug_nps_metot_TASLAK.csv")
    key = lambda a: (a.name, a.type, a.quant_q1, a.quant_q3, a.qual_q1, a.qual_q3, a.istd, a.expected_rt)
    assert [key(a) for a in m.analytes] == [key(a) for a in draft.analytes]
    f = m.by_name("Fentanyl")
    assert f.ls_curve == "Linear" and f.ls_curve_a1 == pytest.approx(0.9908169)


def _scaled_batch(levels, sample_k=None):
    """Kalibratörün hedef izlerini k katına ölçekleyip (ISTD sabit) farklı seviyeler üret (yalnız test için)."""
    import copy
    from lcms_eval.evaluate import Settings, evaluate_sample
    from lcms_eval.method import load_method
    m = load_method(ROOT / "methods" / "drug_nps_metot_TASLAK.csv")
    raw = read_labsolutions_txt(KALB)
    istd = {(round(q1, 1), round(q3, 1)) for a in m.analytes if a.is_istd
            for q1, q3 in ((a.quant_q1, a.quant_q3), (a.qual_q1, a.qual_q3)) if q1 is not None}

    def scaled(k):
        f = copy.deepcopy(raw)
        for t in f.traces:
            if t.kind == "MRM" and (round(t.q1, 1), round(t.q3, 1)) not in istd:
                t.intensity = t.intensity * k
        return f
    s = Settings(conc_unit="ppb")
    srs = []
    for c in levels:
        sr = evaluate_sample(scaled(c / 0.5), m, s)
        sr.sample_type, sr.cal_conc = "cal", c
        srs.append(sr)
    if sample_k is not None:
        sr = evaluate_sample(scaled(sample_k), m, s)
        sr.sample_type, sr.cal_conc = "sample", None
        srs.append(sr)
    return srs, s


@needs_data
def test_batch_calibration_and_concentration():
    from lcms_eval.evaluate import refresh_batch
    srs, s = _scaled_batch([0.5, 1, 2], sample_k=3.0)
    refresh_batch(srs, s)
    fent = [sr.get("Fentanyl") for sr in srs]
    c = fent[0].curve
    assert c is not None and c.n == 3 and (c.xmin, c.xmax) == (0.5, 2)
    y = fent[3].cal_response
    assert fent[3].conc == pytest.approx((y - c.a0) / c.a1)
    assert fent[3].conc == pytest.approx(1.5, rel=0.05)                # 3 × 0.5 ppb
    assert any(f.code == "CAL_FEW" for f in fent[3].flags)          # 3 < 5 nokta
    srs[3].dilution = 2.0
    refresh_batch(srs, s)
    assert fent[3].conc == pytest.approx(2 * (y - c.a0) / c.a1)
    fent[1].cal_excluded = True                                     # bir noktayı eğriden çıkar
    refresh_batch(srs, s)
    assert fent[0].curve.n == 2 and any(f.code == "CAL_EXCLUDED" for f in fent[1].flags)
    fent[2].cal_excluded = True                                     # tek seviye kalırsa eğri kurulamaz
    refresh_batch(srs, s)
    assert fent[3].curve is None and any(f.code == "CAL_NONE" for f in fent[3].flags)


@needs_data
def test_conc_above_range_is_info_only():
    from lcms_eval.evaluate import refresh_batch
    srs, s = _scaled_batch([0.5, 1, 2, 5, 10], sample_k=40.0)      # ≈ 20 ppb > en yüksek kalibratör
    refresh_batch(srs, s)
    r = srs[-1].get("Fentanyl")
    hi = [f for f in r.flags if f.code == "CONC_HIGH"]
    assert hi and hi[0].level == "bilgi"


@needs_data
def test_recovery_and_spike_reference():
    from lcms_eval.evaluate import Settings, refresh_batch
    srs, s = _scaled_batch([0.5, 1, 2], sample_k=2.0)
    blank = _scaled_batch([], sample_k=0.0)[0][0]
    srs[-1].sample_type, srs[-1].spike_conc = "qc", 1.0            # spike gibi (bilinen 1.0)
    blank.sample_type = "blank"
    srs.append(blank)
    refresh_batch(srs, s)
    fq, fb = srs[3].get("Fentanyl"), srs[4].get("Fentanyl")
    assert fq.recovery is not None
    assert fq.recovery == pytest.approx(100 * (fq.conc - (fb.conc or 0)) / 1.0)
    s2 = Settings(conc_unit="ppb", recovery_subtract_blank=False)
    refresh_batch(srs, s2)
    assert fq.recovery == pytest.approx(100 * fq.conc / 1.0)
    s3 = Settings(conc_unit="ppb", ratio_reference_mode="spike_mean")
    refresh_batch(srs, s3)
    assert fq.ion_ref.mode == "spike_mean" and fq.ion_ref.n == 1
    assert fq.ion.reference == pytest.approx(fq.ratio)
    srs[3].spike_conc = None
    refresh_batch(srs, s)
    assert fq.recovery is None and any(f.code == "RECOVERY_NO_SPIKE" for f in fq.flags)


DRUG_NPS = ROOT / "methods" / "drug_nps_metot_TASLAK.csv"
DRUG_CAL = ROOT / "sample_data" / "drug_nps" / "kalibrasyon"


@pytest.mark.skipif(not DRUG_CAL.exists(), reason="Drug+NPS kalibratörleri yok (sample_data/drug_nps/kalibrasyon)")
def test_conc_factor_suggestion_drug_nps():
    """TXT'den oluşturulan (katsayısız) metotta kannabinoidler için ×0.1 önerilmeli, diğerleri için öneri olmamalı."""
    from lcms_eval.evaluate import Settings, evaluate_sample, suggest_conc_factors
    from lcms_eval.method import load_method
    from lcms_eval.method_builder import method_from_labsolutions
    from lcms_eval.parser import read_labsolutions_txt
    files = sorted(DRUG_CAL.glob("* ppb kalb_0[0-4]*.txt"))
    raws = [read_labsolutions_txt(f) for f in files]
    raws = [r for r in raws if r.sample_info.get("Sample Type", "").startswith("1")]
    m = method_from_labsolutions(raws[0])
    s = Settings()
    srs = [evaluate_sample(r, m, s) for r in raws]
    sug = {x["analyte"]: x["factor"] for x in suggest_conc_factors(srs)}
    ref = {a.name: a.factor for a in load_method(DRUG_NPS).analytes if not a.is_istd}
    for name, f in ref.items():
        if f != 1.0 and name != "4F-MDMB BINACA N-(4-hydroxybutyl) metabolite":
            assert sug.get(name) == f, name
        if f == 1.0:
            assert name not in sug, name


def test_conc_by_analyte_overrides_nominal():
    from lcms_eval.evaluate import SampleResult
    from lcms_eval.method import AnalyteDef
    a = AnalyteDef(id="1", name="X", type="Target", quant_q1=1, quant_q3=2, qual_q1=None, qual_q3=None,
                   expected_rt=None, rt_tol=None, istd="", expected_ratio=None, ratio_tol=None, conc_factor=0.1)

    class F:
        sample_name = "5 ppb kalb"
    sr = SampleResult(F(), [])
    assert sr.sample_type == "cal" and sr.cal_conc == 5
    assert abs(sr.nominal(a) - 0.5) < 1e-12
    sr.conc_by_analyte["X"] = 0.8
    assert sr.nominal(a) == 0.8
