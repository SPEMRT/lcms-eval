"""LabSolutions TXT'sinden metot oluşturma.

Kaynak: `[MS Quantitative Results]` tablosu (madde adı, tip, ISTD grubu, quantifier m/z, RT,
LabSolutions eğri katsayıları). Qualifier'lar ham MRM verisindeki event gruplamasından bulunur:
quantifier ile aynı event'teki diğer MRM geçişi. Metot TXT'sinde MRM izi yoksa (yalnız TIC),
qualifier'lar MC içeren başka bir TXT ile `fill_qualifiers` ile tamamlanabilir.
"""
from __future__ import annotations

import re

from .method import AnalyteDef, Method
from .parser import LabSolutionsFile, parse_number

_MZ = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*>\s*(\d+(?:[.,]\d+)?)\s*$")


def _num(v):
    try:
        return parse_number(v)
    except (ValueError, TypeError):
        return None


def method_from_labsolutions(f: LabSolutionsFile, name: str | None = None,
                             ratio_tolerance_pct: float = 30.0) -> Method:
    m = Method(path=None, name=name or f"{f.path.stem}_metot.csv")
    rows = f.quant_results
    if not rows:
        m.warnings.append("Dosyada 'MS Quantitative Results' tablosu yok. LabSolutions ASCII dönüşümünde "
                          "'MS Quantitative Results' seçeneğini işaretleyin.")
        return m
    istd_by_group = {}
    for r in rows:
        if r.get("Type", "").strip().upper() == "ISTD" and r.get("ISTD Group#", "").strip():
            istd_by_group.setdefault(r["ISTD Group#"].strip(), r.get("Name", "").strip())
    seen = set()
    for r in rows:
        nm = r.get("Name", "").strip()
        mz = _MZ.match(r.get("m/z", ""))
        if not nm or not mz:
            m.warnings.append(f"ID {r.get('ID#', '?')}: ad veya m/z okunamadı, atlandı.")
            continue
        q1, q3 = parse_number(mz.group(1)), parse_number(mz.group(2))
        if nm in seen:
            nm = f"{nm} ({q1:.1f})"
            m.warnings.append(f"'{r.get('Name', '').strip()}' adı birden fazla kez geçiyor; ikincisi '{nm}' olarak adlandırıldı.")
        seen.add(nm)
        typ = "ISTD" if r.get("Type", "").strip().upper() == "ISTD" else "Target"
        rt = _num(r.get("R. Time")) or _num(r.get("Std. Ret. Time"))
        istd = "" if typ == "ISTD" else istd_by_group.get(r.get("ISTD Group#", "").strip(), "")
        curve = r.get("Calibration Curve", "").strip()
        a2, a1, a0 = _num(r.get("2nd")), _num(r.get("1st")), _num(r.get("Constant"))
        has_curve = typ != "ISTD" and a1 not in (None, 0.0)
        m.analytes.append(AnalyteDef(
            id=str(len(m.analytes) + 1), name=nm, type=typ, quant_q1=q1, quant_q3=q3, qual_q1=None, qual_q3=None,
            expected_rt=rt, rt_tol=None, istd=istd, expected_ratio=None, ratio_tol=None,
            notes="" if _num(r.get("R. Time")) is not None else "Kaynak dosyada 'Not Identified'; RT = Std. Ret. Time.",
            ls_curve=curve if has_curve else "", ls_curve_a2=a2 if has_curve else None,
            ls_curve_a1=a1 if has_curve else None, ls_curve_a0=a0 if has_curve else None))
    if f.mrm_traces():
        fill_qualifiers(m, f, ratio_tolerance_pct)
    else:
        m.warnings.append("Metot TXT'sinde MRM izi yok (yalnız TIC); qualifier geçişleri belirlenemedi. "
                          "MS Chromatogram (MC) içeren bir TXT ile qualifier'ları tamamlayın.")
    return m


def fill_qualifiers(m: Method, raw: LabSolutionsFile, ratio_tolerance_pct: float = 30.0) -> int:
    """Quantifier ile aynı event'teki diğer MRM geçişini qualifier olarak atar. Atanan sayıyı döndürür."""
    from .evaluate import pick_trace
    n = 0
    for a in m.analytes:
        qt = pick_trace(raw, a.quant_q1, a.quant_q3, a.expected_rt)
        if qt is None:
            if a.qual_q1 is None:
                m.warnings.append(f"'{a.name}': quantifier geçişi {a.quant_label} ham veride yok.")
            continue
        others = [t for t in raw.mrm_traces() if t.event == qt.event and t is not qt]
        if not others or a.qual_q1 is not None:
            continue
        q = others[0]
        a.qual_q1, a.qual_q3 = q.q1, q.q3
        if len(others) > 1:
            a.notes = (a.notes + " " if a.notes else "") + f"Event {qt.event}'te {len(others)} qualifier adayı; ilki seçildi."
        if a.ratio_tol is None and not a.is_istd:
            a.ratio_tol = ratio_tolerance_pct
        a.ratio_ref_mode = a.ratio_ref_mode or "calibrator_mean"
        n += 1
    return n
