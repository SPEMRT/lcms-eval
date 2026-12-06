from pathlib import Path

import numpy as np
import pytest

from lcms_eval.evaluate import Settings, evaluate_sample, set_quant_bounds
from lcms_eval.export import export_excel
from lcms_eval.integration import integrate
from lcms_eval.method import load_method
from lcms_eval.parser import parse_number, read_labsolutions_txt

ROOT = Path(__file__).resolve().parent.parent
# Laboratuvar verisi depoda yok (.gitignore); dosya yoksa veriye bağlı testler atlanır.
KALB = ROOT / "sample_data" / "drug_nps" / "0.5 ppb kalb_008.txt"
METHOD = ROOT / "methods" / "drug_nps_metot_TASLAK.csv"
needs_data = pytest.mark.skipif(not KALB.exists(), reason="Drug+NPS kalibratörü (sample_data/drug_nps/0.5 ppb kalb_008.txt) yok.")


@pytest.mark.parametrize("text,val", [("5.595", 5.595), ("5,595", 5.595), (" 1 234,5 ", 1234.5),
                                      ("1.234,5", 1234.5), ("1,234.5", 1234.5), (" 17", 17.0)])
def test_parse_number(text, val):
    assert parse_number(text) == pytest.approx(val)


@needs_data
def test_mc_file_structure():
    f = read_labsolutions_txt(KALB)
    assert f.warnings == []
    kinds = [t.kind for t in f.traces]
    assert len(f.traces) == 176 and kinds.count("MRM") == 86 and kinds.count("TIC") == 45
    fent = f.find_mrm(337.1, 105.1)
    assert len(fent) == 1
    assert f.sample_name == "0.5 ppb kalb"
    assert f.sample_info["Sample Type"].startswith("1") and f.sample_info["Level"] == "2"


@needs_data
def test_tic_equals_sum_of_mrm():
    f = read_labsolutions_txt(KALB)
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


@needs_data
def test_area_matches_labsolutions():
    """MS Quantitative Results: LabSolutions sınırlarında bu programın alanı LabSolutions alanıyla aynı."""
    from lcms_eval.integration import LS_COMPAT, integrate_window
    sr = evaluate_sample(read_labsolutions_txt(KALB), load_method(METHOD), Settings())
    devs = []
    for r in sr.results:
        ls = r.ls_ref
        if not ls or not ls.get("Area") or r.quant_trace is None:
            continue
        t = r.quant_trace
        pk = integrate_window(t.rt, t.intensity, float(ls["Start Time"]), float(ls["End Time"]), LS_COMPAT, mode="LS")
        devs.append(abs(pk.area / parse_number(ls["Area"]) - 1) * 100)
    assert len(devs) >= 40
    assert sorted(devs)[len(devs) // 2] < 0.3 and max(devs) < 1.0


@needs_data
def test_quant_results_parsed():
    f = read_labsolutions_txt(KALB)
    row = next(r for r in f.quant_results if r["Name"] == "Fentanyl")
    assert row["m/z"] == "337.1000>105.1000" and row["Area"] == "213525" and row["Mode"] == "Manual"


@needs_data
def test_fentanyl_quant_qual_ratio():
    m = load_method(METHOD)
    sr = evaluate_sample(read_labsolutions_txt(KALB), m, Settings())
    r = sr.get("Fentanyl")
    assert r.quant_trace.transition == "337.1000>105.1000"
    assert r.qual_trace.transition == "336.9000>187.9000"
    assert r.quant.rt == pytest.approx(5.626, abs=0.005)
    assert r.ratio == pytest.approx(100 * r.qual.area / r.quant.area)
    assert r.istd_area == sr.get(r.analyte.istd).quant.area
    set_quant_bounds(r, 5.55, 5.78, Settings())
    assert r.manual and r.quant.start == 5.55


def test_method_semicolon(tmp_path):
    p = tmp_path / "m.csv"
    p.write_text("analyte;type;quant_q1;quant_q3;qual_q1;qual_q3;expected_rt_min;expected_ion_ratio_pct;"
                 "ion_ratio_tolerance_pct\nFentanyl;Target;337,1;105,1;336,9;187,9;5,595;80;20\n",
                 encoding="utf-8-sig")
    m = load_method(p)
    a = m.analytes[0]
    assert (a.quant_q1, a.qual_q3, a.expected_rt, a.expected_ratio) == (337.1, 187.9, 5.595, 80)


@needs_data
def test_export(tmp_path):
    from openpyxl import load_workbook
    m = load_method(METHOD)
    sr = evaluate_sample(read_labsolutions_txt(KALB), m, Settings())
    out = tmp_path / "r.xlsx"
    export_excel([sr], m, Settings(), out)
    wb = load_workbook(out)
    assert {"Sonuçlar", "Kontrol listesi", "Alan matrisi", "İyon oranı matrisi", "Ayarlar"} <= set(wb.sheetnames)
    assert wb["Sonuçlar"].max_row == len(m.analytes) + 1


@needs_data
def test_istd_link_and_missing_flag():
    from lcms_eval.evaluate import link_istd
    m = load_method(METHOD)
    sr = evaluate_sample(read_labsolutions_txt(KALB), m, Settings())
    fent = sr.get("Fentanyl")
    istd = sr.get(fent.analyte.istd)
    assert fent.istd_result is istd
    assert fent.response == pytest.approx(fent.quant.area / istd.quant.area)
    istd.marked_absent = True
    link_istd(sr)
    assert fent.istd_area is None and any(f.code == "ISTD_MISSING" for f in fent.flags)
    assert fent.status == "Kontrol et"


@needs_data
def test_batch_ion_ratio_reference():
    from lcms_eval.evaluate import refresh_batch
    m = load_method(METHOD)
    raw = read_labsolutions_txt(KALB)
    srs = [evaluate_sample(raw, m, Settings()) for _ in range(2)]
    srs[1].sample_type = "sample"
    refresh_batch(srs, Settings())
    cal_r, smp = srs[0].get("Fentanyl"), srs[1].get("Fentanyl")
    assert cal_r.ion_ref.n == 1 and cal_r.ion.reference == pytest.approx(cal_r.ratio)
    assert smp.ion_decision == "PASS"                   # aynı veri: oran referansla aynı
    for sr in srs:
        sr.sample_type = "sample"                       # kalibratör yoksa: NA + uyarı
    refresh_batch(srs, Settings())
    assert smp.ion_decision == "NA" and any(f.code == "ION_RATIO_NO_REF" for f in smp.flags)


def test_guess_sample_type():
    from lcms_eval.evaluate import guess_sample_type
    assert guess_sample_type("atik su spike 0.5 ppb") == "qc"
    assert guess_sample_type("Blank atık su") == "blank"
    assert guess_sample_type("0.5 ppb kalb") == "cal"
