from pathlib import Path

import numpy as np
import pytest

from lcms_eval.evaluate import Settings, evaluate_sample, set_quant_bounds
from lcms_eval.export import export_excel
from lcms_eval.integration import integrate
from lcms_eval.method import load_method
from lcms_eval.parser import parse_number, read_labsolutions_txt

ROOT = Path(__file__).resolve().parent.parent
MC_FILE = ROOT / "sample_data" / "0.02_ppb_kalb_95_uss5__meoh_Yeni_IS_012.txt"
REF_6ML = ROOT / "tests" / "fixture_6mL_quant_reference.txt"
METHOD = ROOT / "methods" / "opioid_benzo_method_TASLAK.csv"
pytestmark = pytest.mark.skipif(not (MC_FILE.exists() and REF_6ML.exists()),
                                reason="Laboratuvar veri dosyaları (sample_data/, tests/fixture_*.txt) depoda yok.")


@pytest.mark.parametrize("text,val", [("5.595", 5.595), ("5,595", 5.595), (" 1 234,5 ", 1234.5),
                                      ("1.234,5", 1234.5), ("1,234.5", 1234.5), (" 17", 17.0)])
def test_parse_number(text, val):
    assert parse_number(text) == pytest.approx(val)


def test_mc_file_structure():
    f = read_labsolutions_txt(MC_FILE)
    assert f.warnings == []
    kinds = [t.kind for t in f.traces]
    assert len(f.traces) == 147 and kinds.count("MRM") == 69 and kinds.count("TIC") == 39
    fent = f.find_mrm(337.1, 105.1)
    assert len(fent) == 1
    t = fent[0]
    assert (t.event, t.polarity, t.declared_points, len(t.rt)) == (17, "D+", 99, 99)
    assert t.start_min == pytest.approx(5.127) and t.end_min == pytest.approx(6.121)
    assert len(f.find_mrm(411.0, 100.1)) == 2  # aynı geçiş iki event'te
    assert f.sample_name == "0.02 ppb kalb_%95 uss%5  meoh_Yeni IS_012"


def test_tic_equals_sum_of_mrm():
    f = read_labsolutions_txt(MC_FILE)
    for tic in (t for t in f.traces if t.kind == "TIC"):
        s = sum(t.intensity for t in f.mrm_traces() if t.event == tic.event)
        assert np.abs(s - tic.intensity).max() <= 1


def test_tolerant_parsing(tmp_path):
    txt = ("[Header]\nApplication Name\tLabSolutions\n\n"
           "[MS Chromatogram]\nm/z\t1-1MS(D+)m/z 337,1000>105,1000\n# of Points\t3\n"
           "R.Time(min)\tAbsolute Intensity\tRelative Intensity\n5,500\t10\t1,0\n5,510\t20\t2,0\n5,520\t10\t1,0\n\n"
           "[MS Chromatogram]\nm/z\t2-2MS(D+)m/z 300.0>200.0\n# of Points\t2\n"
           "R.Time(min)\tAbsolute Intensity\tRelative Intensity\n1.0\tabc\t0\n")
    p = tmp_path / "x.txt"
    p.write_text(txt, encoding="cp1254")
    f = read_labsolutions_txt(p)
    assert len(f.mrm_traces()) == 1
    assert f.mrm_traces()[0].q1 == pytest.approx(337.1)
    assert any("300.0>200.0" in w for w in f.warnings)


@pytest.mark.parametrize("event,start,end,area,height", [
    (5, 4.399, 4.599, 1690624, 814458), (9, 5.104, 5.288, 745419, 269036),
    (13, 5.313, 5.512, 685333, 201458), (17, 5.527, 5.702, 676057, 208542)])
def test_area_matches_labsolutions(event, start, end, area, height):
    """LabSolutions MC Peak Table (TIC) değerleri ile aynı sınırlarda alan/yükseklik."""
    f = read_labsolutions_txt(REF_6ML)
    t = next(t for t in f.traces if t.kind == "TIC" and t.event == event)
    pk = integrate(t.rt, t.intensity, start, end)
    assert pk.area == pytest.approx(area, rel=0.002)
    assert pk.height == pytest.approx(height, rel=0.002)


def test_quant_results_parsed():
    f = read_labsolutions_txt(REF_6ML)
    row = next(r for r in f.quant_results if r["Name"] == "Fentanyl")
    assert row["m/z"] == "337.1000>105.1000" and row["Area"] == "375111" and row["Mode"] == "Manual"


def test_fentanyl_quant_qual_ratio():
    m = load_method(METHOD)
    sr = evaluate_sample(read_labsolutions_txt(MC_FILE), m, Settings())
    r = sr.get("Fentanyl")
    assert r.quant_trace.transition == "337.1000>105.1000"
    assert r.qual_trace.transition == "336.9000>187.9000"
    assert r.quant.rt == pytest.approx(5.595, abs=0.005)
    assert r.qual.rt == pytest.approx(5.595, abs=0.005)
    assert r.ratio == pytest.approx(100 * r.qual.area / r.quant.area)
    assert 80 < r.ratio < 120
    assert r.istd_area == sr.get("Fentanyl-d5").quant.area
    set_quant_bounds(r, 5.50, 5.75, Settings())
    assert r.manual and r.quant.start == 5.50


def test_no_ratio_criterion_invented():
    m = load_method(METHOD)
    sr = evaluate_sample(read_labsolutions_txt(MC_FILE), m, Settings())
    for r in sr.results:
        assert not any(f.code == "RATIO_OUT" for f in r.flags)  # beklenen oran tanımlı değil


def test_method_semicolon(tmp_path):
    p = tmp_path / "m.csv"
    p.write_text("analyte;type;quant_q1;quant_q3;qual_q1;qual_q3;expected_rt_min;expected_ion_ratio_pct;"
                 "ion_ratio_tolerance_pct\nFentanyl;Target;337,1;105,1;336,9;187,9;5,595;80;20\n",
                 encoding="utf-8-sig")
    m = load_method(p)
    a = m.analytes[0]
    assert (a.quant_q1, a.qual_q3, a.expected_rt, a.expected_ratio) == (337.1, 187.9, 5.595, 80)


def test_export(tmp_path):
    from openpyxl import load_workbook
    m = load_method(METHOD)
    sr = evaluate_sample(read_labsolutions_txt(MC_FILE), m, Settings())
    out = tmp_path / "r.xlsx"
    export_excel([sr], m, Settings(), out)
    wb = load_workbook(out)
    assert {"Sonuçlar", "Kontrol listesi", "Alan matrisi", "İyon oranı matrisi", "Ayarlar"} <= set(wb.sheetnames)
    assert wb["Sonuçlar"].max_row == len(m.analytes) + 1


def test_istd_link_and_missing_flag():
    from lcms_eval.evaluate import link_istd
    m = load_method(METHOD)
    sr = evaluate_sample(read_labsolutions_txt(MC_FILE), m, Settings())
    fent = sr.get("Fentanyl")
    assert fent.istd_result is sr.get("Fentanyl-d5")
    assert fent.response == pytest.approx(fent.quant.area / sr.get("Fentanyl-d5").quant.area)
    sr.get("Fentanyl-d5").marked_absent = True
    link_istd(sr)
    assert fent.istd_area is None and any(f.code == "ISTD_MISSING" for f in fent.flags)
    assert fent.status == "Kontrol et"


def test_batch_ion_ratio_with_real_files():
    from lcms_eval.evaluate import refresh_batch
    m = load_method(METHOD)
    files = sorted((ROOT / "sample_data").glob("*.txt"))
    srs = [evaluate_sample(read_labsolutions_txt(f), m, Settings()) for f in files]
    refresh_batch(srs, Settings())
    assert [sr.sample_type for sr in srs] == ["cal", "cal", "cal", "sample"]
    fent = [sr.get("Fentanyl") for sr in srs]
    assert fent[0].ion_ref.n == 3
    assert fent[0].ion.reference == pytest.approx(sum(r.ratio for r in fent[:3]) / 3)
    assert [r.ion_decision for r in fent] == ["PASS", "PASS", "PASS", "PASS"]
    nor = srs[3].get("Norfentanyl")                 # matrikste oranı belirgin sapan madde
    assert nor.ion_decision == "FAIL" and any(f.code == "ION_RATIO_FAIL" for f in nor.flags)
    srs[3].sample_type = "cal"            # numune tipi değişince referans yeniden hesaplanır
    refresh_batch(srs, Settings())
    assert fent[0].ion_ref.n == 4
    for sr in srs:
        sr.sample_type = "sample"         # kalibratör yoksa: NA + uyarı
    refresh_batch(srs, Settings())
    assert fent[0].ion_decision == "NA" and any(f.code == "ION_RATIO_NO_REF" for f in fent[0].flags)


def test_matrix_checks_spike_and_blank():
    from lcms_eval.evaluate import guess_sample_type, matrix_summary, refresh_batch
    assert guess_sample_type("atik su spike 0.5 ppb") == "qc"
    assert guess_sample_type("Blank atık su") == "blank"
    m = load_method(METHOD)
    files = sorted((ROOT / "sample_data").glob("*.txt"))
    srs = [evaluate_sample(read_labsolutions_txt(f), m, Settings()) for f in files]
    srs[3].sample_type = "qc"              # MCX (spike'lı matriks)
    srs[2].sample_type = "blank"           # yalnız test için
    refresh_batch(srs, Settings())
    rows = {r["analyte"]: r for r in matrix_summary(srs)}
    assert rows["Norfentanyl"]["matrix_fail"] and "FAIL" in rows["Norfentanyl"]["note"]
    assert rows["Metonitazene"]["note"].startswith("uygun") or "blank" in rows["Metonitazene"]["note"]
    assert any(f.code == "BLANK_SIGNAL" for f in srs[2].get("Fentanyl").flags)
    assert any(f.code == "HIGH_BACKGROUND" for r in srs[3].results for f in r.flags)
