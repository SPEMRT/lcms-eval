"""Numune x analit değerlendirmesi: quant/qual entegrasyonu, iyon oranı, QC uyarıları.

QC uyarıları yalnızca analistin incelemesini yönlendirir; hiçbir sonucu
otomatik olarak reddetmez.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .integration import Peak, detect_peak, estimate_noise, integrate
from .method import AnalyteDef, Method
from .parser import LabSolutionsFile, Trace

INFO, WARN, ERROR = "bilgi", "uyarı", "hata"


@dataclass
class Settings:
    search_window_min: float = 0.15     # beklenen RT ± (pik arama penceresi)
    default_rt_tol_min: float = 0.10    # metotta RT toleransı yoksa kullanılır
    qual_search_min: float = 0.05       # qual piki quant RT ± bu aralıkta aranır
    qq_rt_tol_min: float = 0.025        # quant/qual RT farkı uyarı eşiği
    min_sn_detect: float = 3.0          # altı: "pik bulunamadı"
    min_sn_quant: float = 10.0          # altı: "düşük S/N"
    max_width_min: float = 0.30         # yarı yükseklik genişliği üst sınırı
    max_asymmetry: float = 2.5          # %10 yükseklikte kuyruklanma üst sınırı
    second_peak_frac: float = 0.5       # pencerede bu oranın üstünde ikinci pik -> interferans uyarısı
    istd_dev_pct: float = 50.0          # ISTD alanı seri medyanından sapma eşiği
    ls_area_dev_pct: float = 5.0        # LabSolutions alanıyla fark eşiği
    qual_same_bounds: bool = False      # True: qual quant sınırlarıyla entegre edilir


@dataclass
class Flag:
    level: str
    code: str
    message: str


@dataclass
class AnalyteResult:
    analyte: AnalyteDef
    quant_trace: Trace | None
    qual_trace: Trace | None
    quant: Peak | None = None
    qual: Peak | None = None
    flags: list[Flag] = field(default_factory=list)
    reviewed: bool = False         # analist onayladı
    marked_absent: bool = False    # analist "pik yok" dedi
    ls_ref: dict | None = None     # LabSolutions kantitatif sonuç satırı (varsa)
    istd_area: float | None = None
    istd_result: "AnalyteResult | None" = None

    @property
    def ratio(self) -> float | None:
        if self.quant is None or self.qual is None or self.quant.area <= 0 or self.qual.area <= 0:
            return None
        return 100.0 * self.qual.area / self.quant.area

    @property
    def response(self) -> float | None:
        if self.quant is None or not self.istd_area:
            return None
        return self.quant.area / self.istd_area

    @property
    def status(self) -> str:
        if self.marked_absent:
            return "Pik yok (analist)"
        if any(f.level == ERROR for f in self.flags):
            return "Pik bulunamadı"
        if any(f.level == WARN for f in self.flags):
            return "Onaylandı (uyarılı)" if self.reviewed else "Kontrol et"
        return "Onaylandı" if self.reviewed else "Uygun"

    @property
    def manual(self) -> bool:
        return any(p is not None and p.mode == "Manuel" for p in (self.quant, self.qual))


def pick_trace(sample: LabSolutionsFile, q1: float | None, q3: float | None,
               expected_rt: float | None) -> Trace | None:
    if q1 is None or q3 is None:
        return None
    hits = sample.find_mrm(q1, q3)
    if not hits:
        return None
    if expected_rt is None:
        return hits[0]
    inside = [t for t in hits if t.contains_rt(expected_rt)] or hits
    return min(inside, key=lambda t: abs((t.rt[0] + t.rt[-1]) / 2 - expected_rt))


def _ls_row(sample: LabSolutionsFile, a: AnalyteDef) -> dict | None:
    key = f"{a.quant_q1:.4f}>{a.quant_q3:.4f}"
    rows = [r for r in sample.quant_results if r.get("m/z") == key]
    named = [r for r in rows if r.get("Name", "").strip() == a.name]
    return (named or rows or [None])[0]


def evaluate_analyte(sample: LabSolutionsFile, a: AnalyteDef, s: Settings) -> AnalyteResult:
    center = a.expected_rt
    qt = pick_trace(sample, a.quant_q1, a.quant_q3, center)
    ql = pick_trace(sample, a.qual_q1, a.qual_q3, center)
    res = AnalyteResult(a, qt, ql, ls_ref=_ls_row(sample, a))
    if qt is None:
        res.flags.append(Flag(ERROR, "NO_TRACE", f"Quant geçişi {a.quant_label} dosyada yok."))
        return res
    if center is None:
        center = float(qt.rt[np.argmax(qt.intensity)])
    res.quant = detect_peak(qt.rt, qt.intensity, center, s.search_window_min)
    if res.quant is not None and ql is not None:
        res.qual = _qual_peak(ql, res.quant, s)
    update_flags(res, s)
    return res


def _qual_peak(ql: Trace, quant: Peak, s: Settings) -> Peak | None:
    if s.qual_same_bounds:
        return integrate(ql.rt, ql.intensity, quant.start, quant.end, mode=quant.mode)
    pk = detect_peak(ql.rt, ql.intensity, quant.rt, s.qual_search_min)
    return pk if (pk is not None and pk.area > 0) else None


def set_quant_bounds(res: AnalyteResult, start: float, end: float, s: Settings) -> None:
    t = res.quant_trace
    res.quant = integrate(t.rt, t.intensity, start, end, "Manuel", estimate_noise(t.intensity))
    res.reviewed = False
    update_flags(res, s)


def set_qual_bounds(res: AnalyteResult, start: float, end: float, s: Settings) -> None:
    t = res.qual_trace
    if t is None:
        return
    res.qual = integrate(t.rt, t.intensity, start, end, "Manuel", estimate_noise(t.intensity))
    res.reviewed = False
    update_flags(res, s)


def reintegrate_auto(res: AnalyteResult, s: Settings) -> None:
    a = res.analyte
    t = res.quant_trace
    if t is None:
        return
    center = a.expected_rt if a.expected_rt is not None else float(t.rt[np.argmax(t.intensity)])
    res.quant = detect_peak(t.rt, t.intensity, center, s.search_window_min)
    res.qual = _qual_peak(res.qual_trace, res.quant, s) if (res.quant and res.qual_trace) else None
    res.reviewed = res.marked_absent = False
    update_flags(res, s)


def update_flags(res: AnalyteResult, s: Settings) -> None:
    a, q, ql = res.analyte, res.quant, res.qual
    F = res.flags = []
    if res.quant_trace is None:
        F.append(Flag(ERROR, "NO_TRACE", f"Quant geçişi {a.quant_label} dosyada yok."))
        return
    if q is None or (q.sn is not None and q.sn < s.min_sn_detect) or q.area <= 0:
        F.append(Flag(ERROR, "QUANT_NOT_FOUND", "Quant piki bulunamadı (S/N < %g)." % s.min_sn_detect))
        return
    tol = a.rt_tol if a.rt_tol is not None else s.default_rt_tol_min
    if a.expected_rt is not None and abs(q.rt - a.expected_rt) > tol:
        F.append(Flag(WARN, "RT_SHIFT", f"RT sapması {q.rt - a.expected_rt:+.3f} dk (tolerans ±{tol:g})."))
    if q.sn is not None and q.sn < s.min_sn_quant:
        F.append(Flag(WARN, "LOW_SN", f"Düşük S/N: {q.sn:.1f} (< {s.min_sn_quant:g})."))
    if q.width_min is not None and q.width_min > s.max_width_min:
        F.append(Flag(WARN, "WIDE", f"Geniş pik: FWHM {q.width_min:.3f} dk."))
    if q.asymmetry is not None and q.asymmetry > s.max_asymmetry:
        F.append(Flag(WARN, "TAILING", f"Kuyruklanma: asimetri {q.asymmetry:.2f}."))
    if q.second_peak_ratio is not None and q.second_peak_ratio >= s.second_peak_frac:
        F.append(Flag(WARN, "SECOND_PEAK",
                      f"Arama penceresinde ikinci pik (%{100 * q.second_peak_ratio:.0f}): olası interferans/izomer."))
    if a.qual_q1 is not None:
        if res.qual_trace is None:
            F.append(Flag(WARN, "NO_QUAL_TRACE", f"Qual geçişi {a.qual_label} dosyada yok."))
        elif ql is None or ql.area <= 0 or (ql.sn is not None and ql.sn < s.min_sn_detect):
            F.append(Flag(WARN, "QUAL_NOT_FOUND", "Qual piki bulunamadı."))
        else:
            if abs(ql.rt - q.rt) > s.qq_rt_tol_min:
                F.append(Flag(WARN, "QQ_RT", f"Quant/qual RT farkı {ql.rt - q.rt:+.3f} dk."))
            r = res.ratio
            if a.expected_ratio is None or a.ratio_tol is None:
                F.append(Flag(INFO, "RATIO_UNDEFINED", "Beklenen iyon oranı/tolerans metotta tanımlı değil."))
            elif r is not None:
                dev = 100.0 * (r - a.expected_ratio) / a.expected_ratio
                if abs(dev) > a.ratio_tol:
                    F.append(Flag(WARN, "RATIO_OUT",
                                  f"İyon oranı %{r:.1f}, beklenen %{a.expected_ratio:g} ±%{a.ratio_tol:g} "
                                  f"(bağıl sapma {dev:+.0f}%)."))
    if res.ls_ref and q is not None:
        _compare_ls(res, s)


def _compare_ls(res: AnalyteResult, s: Settings) -> None:
    r = res.ls_ref
    try:
        ls_area = float(r["Area"]); ls_start = float(r["Start Time"]); ls_end = float(r["End Time"])
    except (KeyError, ValueError):
        return
    t = res.quant_trace
    same = integrate(t.rt, t.intensity, ls_start, ls_end, "LS sınırları")
    if ls_area > 0:
        dev = 100.0 * (same.area - ls_area) / ls_area
        if abs(dev) > s.ls_area_dev_pct:
            res.flags.append(Flag(WARN, "LS_AREA", f"LabSolutions sınırlarıyla alan farkı {dev:+.1f}%."))
    if abs(res.quant.start - ls_start) > 0.02 or abs(res.quant.end - ls_end) > 0.02:
        res.flags.append(Flag(INFO, "LS_BOUNDS",
                              f"Sınırlar LabSolutions'tan farklı (LS {ls_start:.3f}–{ls_end:.3f})."))


@dataclass
class SampleResult:
    sample: LabSolutionsFile
    results: list[AnalyteResult]

    def get(self, name: str) -> AnalyteResult | None:
        for r in self.results:
            if r.analyte.name == name:
                return r
        return None


def evaluate_sample(sample: LabSolutionsFile, method: Method, s: Settings) -> SampleResult:
    sr = SampleResult(sample, [evaluate_analyte(sample, a, s) for a in method.analytes])
    link_istd(sr)
    return sr


def link_istd(sr: SampleResult) -> None:
    """Her analiti metotta tanımlı iç standardına bağlar; ISTD piki yoksa uyarı ekler."""
    for r in sr.results:
        r.istd_area = None
        r.istd_result = None
        r.flags = [f for f in r.flags if f.code != "ISTD_MISSING"]
        if not r.analyte.istd or r.analyte.is_istd:
            continue
        ir = sr.get(r.analyte.istd)
        r.istd_result = ir
        if (ir is not None and ir.quant is not None and not ir.marked_absent and ir.quant.area > 0
                and not any(f.level == ERROR for f in ir.flags)):
            r.istd_area = ir.quant.area
        elif r.quant is not None and not r.marked_absent and not any(f.level == ERROR for f in r.flags):
            msg = (f"İç standart ({r.analyte.istd}) piki yok; Alan/ISTD hesaplanamadı." if ir is not None
                   else f"İç standart '{r.analyte.istd}' metotta bulunamadı.")
            r.flags.append(Flag(WARN, "ISTD_MISSING", msg))


def batch_istd_check(samples: list[SampleResult], s: Settings) -> None:
    """ISTD alanlarını seri medyanı ile karşılaştırır."""
    if len(samples) < 3:
        return
    names = {r.analyte.name for sr in samples for r in sr.results if r.analyte.is_istd}
    for name in names:
        rs = [sr.get(name) for sr in samples]
        areas = [r.quant.area for r in rs if r and r.quant and r.quant.area > 0]
        if len(areas) < 3:
            continue
        med = float(np.median(areas))
        for r in rs:
            if not (r and r.quant):
                continue
            r.flags = [f for f in r.flags if f.code != "ISTD_DEV"]
            dev = 100.0 * (r.quant.area - med) / med
            if abs(dev) > s.istd_dev_pct:
                r.flags.append(Flag(WARN, "ISTD_DEV", f"ISTD alanı seri medyanından {dev:+.0f}% sapmış."))
