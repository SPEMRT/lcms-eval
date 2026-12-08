"""Numune x analit değerlendirmesi: quant/qual entegrasyonu, iyon oranı, QC uyarıları.

QC uyarıları yalnızca analistin incelemesini yönlendirir; hiçbir sonucu
otomatik olarak reddetmez.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

import re

from . import calibration as cal_mod
from . import ion_ratio as ir_mod
from .integration import (LS_COMPAT, IntegrationParams, Peak, integrate_quantifier, integrate_window,
                          noise_outside)
from .method import AnalyteDef, Method
from .parser import LabSolutionsFile, Trace

INFO, WARN, ERROR = "bilgi", "uyarı", "hata"


@dataclass
class Settings:
    # --- entegrasyon (tek pencere; analit bazında metot dosyasından değiştirilebilir) ---
    search_window_min: float = 0.20     # beklenen RT ± (pik arama penceresi)
    apex_mode: str = "highest"          # highest | nearest
    smoothing_points: int = 5           # Savitzky–Golay penceresi: 0 = kapalı, 5 veya 7
    boundary_pct: float = 5.0           # sınır: gerçek zeminin üstünde apeks yüksekliğinin %'si
    baseline_region_min: float = 0.5    # zemin tahmini: apeksin iki yanında bu kadar dk'lık bölge
    valley_rise_noise: float = 2.0      # vadi kabulü için yeniden yükselme (gürültü σ katı)
    tail_slope_pct: float = 8.0         # kuyruk/omuz: düşüş hızı en dik düşüşün bu %'sinin altına inince sınır (0 = kapalı)
    tail_level_pct: float = 40.0        # ...yalnız sinyal apeks yüksekliğinin bu %'sinin altındayken
    baseline_mode: str = "linear"       # linear | zero
    baseline_avg_points: int = 3        # baz çizgisi uç değeri: sınır etrafındaki nokta sayısı
    clip_negative: bool = True          # baz çizgisinin altı alana negatif katkı yapmaz
    # --- pik kalitesi ---
    default_rt_tol_min: float = 0.10    # metotta RT toleransı yoksa kullanılır
    min_sn_detect: float = 3.0          # altı: "tespit sınırının altında"
    min_sn_quant: float = 10.0          # altı: "LOQ altında"
    max_width_min: float = 0.30         # yarı yükseklik genişliği üst sınırı
    max_tailing: float = 2.0            # USP kuyruklanma faktörü üst sınırı
    max_apex_shift_min: float = 0.02    # qual apeksi ile quant apeksi arasındaki fark
    ratio_height_diff_pct: float = 25.0  # alan oranı ile yükseklik oranı göreli farkı (girişim/omuz)
    second_peak_frac: float = 0.5       # pencerede bu oranın üstünde ikinci pik -> interferans uyarısı
    istd_dev_pct: float = 50.0          # ISTD alanı seri medyanından sapma eşiği
    ls_area_dev_pct: float = 5.0        # LabSolutions alanıyla fark eşiği
    max_background_ratio: float = 1.0   # baseline / pik yüksekliği üst sınırı (yüksek arka plan uyarısı)
    # --- iyon oranı ---
    ratio_tolerance_pct: float = 30.0   # iyon oranı göreli tolerans varsayılanı (±%)
    ratio_tolerance_mode: str = "fixed"  # fixed | tiered (2002/657/EC)
    ratio_basis: str = "area"           # area | height
    ratio_reference_mode: str = "calibrator_mean"  # calibrator_mean | fixed
    ratio_rsd_warn_pct: float = 20.0    # kalibratör oranlarının RSD uyarı eşiği
    qualifier_rule: str = "all"         # birden fazla qualifier: all | any
    # --- kalibrasyon ---
    cal_model: str = "linear"           # linear | quadratic
    cal_weighting: str = "none"         # none | 1/x | 1/x2
    cal_accuracy_pct: float = 15.0      # kalibratör geri hesaplama sınırı (±%)
    cal_accuracy_lloq_pct: float = 20.0  # en düşük kalibratörde sınır (±%)
    cal_min_r2: float = 0.99
    cal_min_points: int = 5
    conc_unit: str = ""
    # --- geri kazanım (QC / spike) ---
    recovery_min_pct: float = 70.0
    recovery_max_pct: float = 120.0
    recovery_subtract_blank: bool = True  # blank matriksteki konsantrasyon ortalaması çıkarılır


def integration_params(a: AnalyteDef | None, s: Settings) -> IntegrationParams:
    """Ayarlar + analit bazındaki metot değerleri (boşsa Ayarlar)."""
    g = lambda name: getattr(a, name, None) if a is not None else None
    return IntegrationParams(
        search_window_min=g("search_window_min") if g("search_window_min") is not None else s.search_window_min,
        apex_mode=s.apex_mode,
        smoothing_points=int(g("smoothing_points") if g("smoothing_points") is not None else s.smoothing_points),
        boundary_pct=g("boundary_pct") if g("boundary_pct") is not None else s.boundary_pct,
        baseline_region_min=s.baseline_region_min,
        valley_rise_noise=s.valley_rise_noise,
        tail_slope_pct=s.tail_slope_pct,
        tail_level_pct=s.tail_level_pct,
        baseline_mode=(g("baseline_mode") or s.baseline_mode),
        baseline_avg_points=int(s.baseline_avg_points),
        clip_negative=bool(s.clip_negative))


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
    ratio_basis: str = "area"
    ion: ir_mod.Judgement | None = None      # iyon oranı kararı (PASS/FAIL/NA)
    ion_ref: ir_mod.Reference | None = None  # serideki referans
    conc: float | None = None                 # hesaplanan konsantrasyon (seyreltme dahil)
    curve: cal_mod.Curve | None = None
    cal_accuracy: float | None = None         # kalibratörde geri hesaplama doğruluğu (%)
    cal_excluded: bool = False                # analist bu kalibratör noktasını eğriden çıkardı
    recovery: float | None = None             # QC/spike: geri kazanım (%)

    @property
    def cal_response(self) -> float | None:
        """Kalibrasyon yanıtı: alan / iç standart alanı (iç standart tanımlıysa), aksi halde alan."""
        if self.quant is None or self.marked_absent:
            return None
        if self.analyte.istd:
            return self.quant.area / self.istd_area if self.istd_area else None
        return self.quant.area

    @property
    def ratio(self) -> float | None:
        if self.quant is None or self.qual is None or self.marked_absent:
            return None
        if self.ratio_basis == ir_mod.BASIS_HEIGHT:
            return ir_mod.compute_ratio(self.quant.height, self.qual.height) if self.qual.height > 0 else None
        return ir_mod.compute_ratio(self.quant.area, self.qual.area) if self.qual.area > 0 else None

    @property
    def height_ratio(self) -> float | None:
        if self.quant is None or self.qual is None or self.marked_absent or self.qual.height <= 0:
            return None
        return ir_mod.compute_ratio(self.quant.height, self.qual.height)

    @property
    def area_ratio(self) -> float | None:
        if self.quant is None or self.qual is None or self.marked_absent or self.qual.area <= 0:
            return None
        return ir_mod.compute_ratio(self.quant.area, self.qual.area)

    @property
    def ion_decision(self) -> str:
        if self.analyte.qual_q1 is None:
            return ""
        return self.ion.decision if self.ion else ir_mod.NA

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
    _auto(res, s)
    update_flags(res, s)
    return res


def _auto(res: AnalyteResult, s: Settings) -> None:
    """Sınırlar yalnız quantifier'da bulunur; qualifier aynı pencereyle integre edilir."""
    a, t = res.analyte, res.quant_trace
    center = a.expected_rt if a.expected_rt is not None else float(t.rt[np.argmax(t.intensity)])
    p = integration_params(a, s)
    res.quant = integrate_quantifier(t.rt, t.intensity, center, p)
    res.qual = _apply_window(res, p, "Otomatik")


def _apply_window(res: AnalyteResult, p: IntegrationParams, mode: str) -> Peak | None:
    if res.quant is None or res.qual_trace is None:
        return None
    t = res.qual_trace
    return integrate_window(t.rt, t.intensity, res.quant.start, res.quant.end, p, mode=mode)


def set_quant_bounds(res: AnalyteResult, start: float, end: float, s: Settings) -> None:
    """Manuel sınır: quantifier ve tüm qualifier'lara aynı pencere uygulanır."""
    t = res.quant_trace
    p = integration_params(res.analyte, s)
    res.quant = integrate_window(t.rt, t.intensity, start, end, p, mode="Manuel")
    res.qual = _apply_window(res, p, "Manuel")
    res.reviewed = False
    update_flags(res, s)


def reintegrate_auto(res: AnalyteResult, s: Settings) -> None:
    if res.quant_trace is None:
        return
    _auto(res, s)
    res.reviewed = res.marked_absent = False
    update_flags(res, s)


def update_flags(res: AnalyteResult, s: Settings) -> None:
    a, q, ql = res.analyte, res.quant, res.qual
    F = res.flags = []
    if res.quant_trace is None:
        F.append(Flag(ERROR, "NO_TRACE", f"Quant geçişi {a.quant_label} dosyada yok."))
        return
    if q is None or (q.sn is not None and q.sn < s.min_sn_detect) or q.area <= 0:
        F.append(Flag(ERROR, "QUANT_NOT_FOUND",
                      "Quant piki tespit sınırının altında (S/N < %g)." % s.min_sn_detect))
        return
    tol = a.rt_tol if a.rt_tol is not None else s.default_rt_tol_min
    if a.expected_rt is not None and abs(q.rt - a.expected_rt) > tol:
        F.append(Flag(WARN, "RT_SHIFT", f"RT sapması {q.rt - a.expected_rt:+.3f} dk (tolerans ±{tol:g})."))
    if q.sn is not None and q.sn < s.min_sn_quant:
        F.append(Flag(WARN, "LOW_SN", f"LOQ altında: S/N {q.sn:.1f} (< {s.min_sn_quant:g})."))
    if q.width_min is not None and q.width_min > s.max_width_min:
        F.append(Flag(WARN, "WIDE", f"Geniş pik: FWHM {q.width_min:.3f} dk."))
    if q.tailing is not None and q.tailing > s.max_tailing:
        F.append(Flag(WARN, "TAILING", f"Kuyruklanma: USP T = {q.tailing:.2f} (> {s.max_tailing:g})."))
    if q.shoulder is not None:
        F.append(Flag(WARN, "SHOULDER", f"Omuz olası: {q.shoulder[0]:.3f}–{q.shoulder[1]:.3f} dk."))
    if q.edge:
        F.append(Flag(WARN, "WINDOW_EDGE", f"Pik penceresi kesilmiş olabilir: {q.edge} arama penceresinin kenarında."))
    if q.second_peak_ratio is not None and q.second_peak_ratio >= s.second_peak_frac:
        F.append(Flag(WARN, "SECOND_PEAK",
                      f"Arama penceresinde ikinci pik (%{100 * q.second_peak_ratio:.0f}): olası interferans/izomer."))
    _background_flag(F, "Quant", q, s)
    if a.qual_q1 is not None:
        if res.qual_trace is None:
            F.append(Flag(WARN, "NO_QUAL_TRACE", f"Qual geçişi {a.qual_label} dosyada yok."))
        elif ql is None or ql.area <= 0 or (ql.sn is not None and ql.sn < s.min_sn_detect):
            F.append(Flag(WARN, "QUAL_NOT_FOUND", "Qual piki quant penceresinde tespit sınırının altında."))
        else:
            _background_flag(F, "Qual", ql, s)
            if abs(ql.rt - q.rt) > s.max_apex_shift_min:
                F.append(Flag(WARN, "APEX_SHIFT", f"Qual apeksi quant apeksinden {ql.rt - q.rt:+.3f} dk farklı "
                                                 f"(> {s.max_apex_shift_min:g})."))
            ar, hr = res.area_ratio, res.height_ratio
            if ar is not None and hr is not None and (ar + hr) > 0:
                diff = 100.0 * abs(ar - hr) / ((ar + hr) / 2.0)
                if diff > s.ratio_height_diff_pct:
                    F.append(Flag(WARN, "RATIO_HEIGHT_DIFF",
                                  f"Olası girişim/omuz: alan oranı %{ar:.1f}, yükseklik oranı %{hr:.1f} "
                                  f"(göreli fark %{diff:.0f} > %{s.ratio_height_diff_pct:g})."))
    if res.ls_ref and q is not None:
        _compare_ls(res, s)


def _background_flag(F: list, name: str, p: Peak, s: Settings) -> None:
    if p is None or p.height <= 0:
        return
    bg = (p.base_start + p.base_end) / 2.0
    if bg / p.height > s.max_background_ratio:
        F.append(Flag(WARN, "HIGH_BACKGROUND",
                      f"{name} pikinde yüksek arka plan: baseline pik yüksekliğinin {bg / p.height:.1f} katı; "
                      "alan ve iyon oranı integrasyon sınırlarına duyarlı."))


def _compare_ls(res: AnalyteResult, s: Settings) -> None:
    r = res.ls_ref
    try:
        ls_area = float(r["Area"]); ls_start = float(r["Start Time"]); ls_end = float(r["End Time"])
    except (KeyError, ValueError):
        return
    t = res.quant_trace
    same = integrate_window(t.rt, t.intensity, ls_start, ls_end, LS_COMPAT, mode="LS sınırları")
    if ls_area > 0:
        dev = 100.0 * (same.area - ls_area) / ls_area
        if abs(dev) > s.ls_area_dev_pct:
            res.flags.append(Flag(WARN, "LS_AREA", f"LabSolutions sınırlarıyla alan farkı {dev:+.1f}%."))
    if abs(res.quant.start - ls_start) > 0.02 or abs(res.quant.end - ls_end) > 0.02:
        res.flags.append(Flag(INFO, "LS_BOUNDS",
                              f"Sınırlar LabSolutions'tan farklı (LS {ls_start:.3f}–{ls_end:.3f})."))


SAMPLE_TYPES = {"cal": "Kalibratör", "qc": "QC / Spike", "sample": "Numune", "blank": "Blank", "zero": "Sıfır kalibratör"}


def guess_sample_type(name: str) -> str:
    n = name.lower()
    if re.search(r"blank|\bblk|bo[sş]\b|bo[sş]_|matriks bo", n):
        return "blank"
    if re.search(r"zero|s[iı]f[iı]r|\b0 ?ppb", n):
        return "zero"
    if re.search(r"\bqc|spike|\bspk|fortif|katk[iı]l", n):
        return "qc"
    if re.search(r"kal[ib]|kalib|\bcal|std|standart", n):
        return "cal"
    return "sample"


def guess_level(name: str) -> str:
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(ppb|ppt|ng/ml|µg/l|ug/l)", name, re.I)
    return f"{m.group(1).replace(',', '.')} {m.group(2).lower()}" if m else ""


@dataclass
class SampleResult:
    sample: LabSolutionsFile
    results: list[AnalyteResult]
    sample_type: str = ""
    cal_level: str = ""
    cal_conc: float | None = None     # kalibratör konsantrasyonu (sayısal)
    dilution: float = 1.0             # numune seyreltme faktörü
    spike_conc: float | None = None   # QC/spike: eklenen konsantrasyon (kalibrasyonla aynı birim)
    conc_by_analyte: dict = field(default_factory=dict)  # madde adı -> bu numunedeki kons. (girilen × katsayının yerine)

    def __post_init__(self):
        if not self.sample_type:
            self.sample_type = guess_sample_type(self.sample.sample_name)
            # LabSolutions'ta "Unknown" kaydedilmiş dosya adında "kalb" geçse de kalibratör sayılmaz (günlük kontrol vb.)
            ls_type = str(getattr(self.sample, "sample_info", {}).get("Sample Type", "")).strip()
            if self.sample_type == "cal" and ls_type.startswith("0"):
                self.sample_type = "sample"
        if not self.cal_level:
            self.cal_level = guess_level(self.sample.sample_name)
        if self.cal_conc is None and self.sample_type == "cal" and self.cal_level:
            m = re.match(r"\s*(\d+(?:[.,]\d+)?)", self.cal_level)
            self.cal_conc = float(m.group(1).replace(",", ".")) if m else None
        if self.spike_conc is None and self.sample_type == "qc" and self.cal_level:
            m = re.match(r"\s*(\d+(?:[.,]\d+)?)", self.cal_level)
            self.spike_conc = float(m.group(1).replace(",", ".")) if m else None

    def nominal(self, a: AnalyteDef) -> float | None:
        """Kalibratörde/spike'ta bu maddenin konsantrasyonu: madde başına girilen değer, yoksa numune kons. × katsayı."""
        v = self.conc_by_analyte.get(a.name)
        if v is not None:
            return v
        base = self.cal_conc if self.sample_type == "cal" else self.spike_conc if self.sample_type == "qc" else None
        return base * a.factor if base is not None else None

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


def ratio_config(a: AnalyteDef, s: Settings) -> ir_mod.IonRatioConfig:
    tol = a.ratio_tol if a.ratio_tol is not None else s.ratio_tolerance_pct
    return ir_mod.IonRatioConfig(
        ratio_basis=a.ratio_basis or s.ratio_basis,
        reference_mode=a.ratio_ref_mode or s.ratio_reference_mode,
        fixed_reference=a.expected_ratio,
        exclude_cal_levels=list(a.exclude_cal_levels),
        tolerance_mode=a.ratio_tol_mode or s.ratio_tolerance_mode,
        tolerance=tol / 100.0,
        qualifier_rule=s.qualifier_rule)


def _usable_for_reference(r: AnalyteResult) -> bool:
    return (not r.marked_absent and r.quant is not None and r.qual is not None
            and not any(f.level == ERROR for f in r.flags)
            and not any(f.code in ("QUAL_NOT_FOUND", "NO_QUAL_TRACE") for f in r.flags))


ION_CODES = ("ION_RATIO_FAIL", "ION_RATIO_NO_REF", "ION_RATIO_RSD", "ION_RATIO_NO_QUAL", "ION_RATIO_FEW_CAL",
             "ION_RATIO_MATRIX", "BLANK_SIGNAL")


def apply_ion_ratio(samples: list[SampleResult], s: Settings) -> dict[str, ir_mod.Reference]:
    """Seri bazında referans oranları hesaplar ve her sonuca PASS/FAIL/NA kararı yazar."""
    refs: dict[str, ir_mod.Reference] = {}
    if not samples:
        return refs
    for a in [r.analyte for r in samples[0].results]:
        rs = [(sr, sr.get(a.name)) for sr in samples]
        cfg = ratio_config(a, s)
        for _, r in rs:
            if r is None:
                continue
            r.ratio_basis = cfg.ratio_basis
            r.flags = [f for f in r.flags if f.code not in ION_CODES]
            r.ion, r.ion_ref = None, None
        if a.qual_q1 is None:
            continue
        ref_type = "qc" if cfg.reference_mode == ir_mod.REF_SPIKE_MEAN else "cal"
        cals = [(sr.sample.sample_name, sr.cal_level, r.ratio if _usable_for_reference(r) else None)
                for sr, r in rs if r is not None and sr.sample_type == ref_type]
        ref = ir_mod.compute_reference(cals, cfg)
        refs[a.name] = ref
        for sr, r in rs:
            if r is None:
                continue
            r.ion_ref = ref
            r.ion = ir_mod.judge(r.ratio, ref.value, cfg)
            found = r.quant is not None and not r.marked_absent and not any(f.level == ERROR for f in r.flags)
            if not found:
                continue
            j = r.ion
            if j.decision == ir_mod.FAIL:
                r.flags.append(Flag(WARN, "ION_RATIO_FAIL",
                                    f"İyon oranı uyumsuz, doğrulanamadı: %{j.ratio:.1f} (referans %{j.reference:.1f}, "
                                    f"aralık %{j.low:.1f}–%{j.high:.1f}, sapma {j.deviation:+.0f}%)."))
            elif j.decision == ir_mod.NA and j.ratio is not None and ref.value is None:
                why = ("sabit referans oran metotta girilmemiş" if cfg.reference_mode == ir_mod.REF_FIXED
                       else "seride geçerli spike/QC numunesi yok" if ref_type == "qc"
                       else "seride geçerli kalibratör yok")
                r.flags.append(Flag(WARN, "ION_RATIO_NO_REF", f"Referans iyon oranı hesaplanamadı ({why}); karar NA."))
            if ref.mode != ir_mod.REF_FIXED and ref.n == 1:
                own = sr.sample_type == ref_type and j.ratio is not None and j.reference is not None and abs(j.ratio - j.reference) < 1e-9
                r.flags.append(Flag(INFO, "ION_RATIO_FEW_CAL",
                                    ("Referans yalnız 1 spike numunesinden hesaplandı" if ref_type == "qc"
                                     else "Referans yalnız 1 kalibratörden hesaplandı") +
                                    (" (bu numunenin kendisi); karar anlamlı değil." if own else "; karar sınırlı güvenilir.")))
            if ref.rsd is not None and ref.rsd > s.ratio_rsd_warn_pct:
                lvl = WARN if sr.sample_type == ref_type else INFO
                src = "Spike" if ref_type == "qc" else "Kalibratör"
                r.flags.append(Flag(lvl, "ION_RATIO_RSD",
                                    f"{src} oranlarının RSD'si %{ref.rsd:.0f} (> %{s.ratio_rsd_warn_pct:g})."))
    return refs


def _found(r: AnalyteResult) -> bool:
    return r.quant is not None and not r.marked_absent and not any(f.level == ERROR for f in r.flags)


def matrix_summary(samples: list[SampleResult]) -> list[dict]:
    """Analit başına: MeOH (kalibratör) referansı, spike/QC oranları ve kararları, blank sinyali."""
    rows = []
    if not samples:
        return rows
    qcs = [sr for sr in samples if sr.sample_type == "qc"]
    blanks = [sr for sr in samples if sr.sample_type == "blank"]
    for r0 in samples[0].results:
        a = r0.analyte
        qc_res = [(sr, sr.get(a.name)) for sr in qcs]
        bl_res = [(sr, sr.get(a.name)) for sr in blanks]
        qc_area = [r.quant.area for _, r in qc_res if r is not None and _found(r)]
        bl_area = [r.quant.area for _, r in bl_res if r is not None and _found(r)]
        decisions = [r.ion_decision for _, r in qc_res if r is not None and r.ion_decision]
        blank_pct = (100.0 * max(bl_area) / (sum(qc_area) / len(qc_area))) if (bl_area and qc_area) else None
        notes = []
        if a.qual_q1 is not None and "FAIL" in decisions:
            notes.append("spike'ta iyon oranı FAIL: matriks oranı etkiliyor")
        elif a.qual_q1 is not None and qc_area and "NA" in decisions:
            notes.append("spike'ta iyon oranı değerlendirilemedi (NA)")
        if qcs and not qc_area:
            notes.append("spike'ta pik bulunamadı")
        if bl_area:
            notes.append("blank'ta sinyal" + (f" (spike alanının %{blank_pct:.0f}'i)" if blank_pct is not None else ""))
        if not notes and qcs:
            notes.append("uygun")
        rows.append(dict(
            analyte=a.name, is_istd=a.is_istd, has_qual=a.qual_q1 is not None,
            reference=r0.ion_ref.value if r0.ion_ref else None, ref_n=r0.ion_ref.n if r0.ion_ref else 0,
            qc=[(sr.sample.sample_name, r.ratio if r is not None else None, r.ion_decision if r is not None else "",
                 r.ion.deviation if (r is not None and r.ion) else None) for sr, r in qc_res],
            blank=[(sr.sample.sample_name, r.quant.area if (r is not None and _found(r)) else None,
                    r.quant.sn if (r is not None and _found(r)) else None) for sr, r in bl_res],
            blank_pct=blank_pct, matrix_fail="FAIL" in decisions, note="; ".join(notes),
            recovery=[(sr.sample.sample_name, r.recovery if r is not None else None, sr.spike_conc)
                      for sr, r in qc_res]))
    return rows


def apply_matrix_checks(samples: list[SampleResult], s: Settings) -> None:
    rows = {row["analyte"]: row for row in matrix_summary(samples)}
    for sr in samples:
        for r in sr.results:
            row = rows.get(r.analyte.name)
            if row is None:
                continue
            if sr.sample_type == "blank" and _found(r) and not r.analyte.is_istd:
                r.flags.append(Flag(WARN, "BLANK_SIGNAL",
                                    f"Blank'ta pik: alan {r.quant.area:,.0f}, S/N {r.quant.sn or 0:.0f} "
                                    "(matriks interferansı veya taşınma olabilir).".replace(",", " ")))
            if sr.sample_type == "sample" and row["matrix_fail"] and r.ion_decision == "FAIL":
                r.flags.append(Flag(INFO, "ION_RATIO_MATRIX",
                                    "Bu analit spike'lı matrikste de iyon oranı FAIL verdi; FAIL matriks etkisinden "
                                    "kaynaklanıyor olabilir (Seri özeti → Matriks kontrolü)."))


CAL_CODES = ("CAL_ACCURACY", "CAL_EXCLUDED", "CAL_NONE", "CAL_R2", "CAL_FEW", "CONC_HIGH", "CONC_LOW")


def apply_calibration(samples: list[SampleResult], s: Settings) -> dict[str, cal_mod.Curve]:
    """Analit başına kalibrasyon eğrisi kurar ve her sonuca konsantrasyon yazar."""
    curves: dict[str, cal_mod.Curve] = {}
    if not samples:
        return curves
    cals = [sr for sr in samples if sr.sample_type == "cal" and sr.cal_conc is not None]
    for a in [r.analyte for r in samples[0].results]:
        rs = [(sr, sr.get(a.name)) for sr in samples]
        for _, r in rs:
            if r is None:
                continue
            r.flags = [f for f in r.flags if f.code not in CAL_CODES]
            r.conc = r.curve = r.cal_accuracy = None
        if a.is_istd or not cals:
            continue
        pts = []
        for sr in cals:
            r = sr.get(a.name)
            y = r.cal_response if (r is not None and _found(r)) else None
            pts.append((sr, r, sr.nominal(a), y, r is not None and not r.cal_excluded and y is not None))
        used = [(x, y) for _, _, x, y, u in pts if u and x is not None]
        curve = cal_mod.fit([p[0] for p in used], [p[1] for p in used], s.cal_model, s.cal_weighting)
        if curve is not None:
            curves[a.name] = curve
            for sr, r, x, y, u in pts:
                bc = curve.concentration(y) if y is not None else None
                acc = 100.0 * bc / x if (bc is not None and x) else None
                curve.points.append((sr.sample.sample_name, x, y, u, bc, acc))
        for sr, r in rs:
            if r is None or not _found(r):
                continue
            r.curve = curve
            if sr.sample_type == "cal" and r.cal_excluded:
                r.flags.append(Flag(INFO, "CAL_EXCLUDED", "Bu kalibratör noktası eğriden çıkarıldı."))
            if curve is None:
                r.flags.append(Flag(INFO, "CAL_NONE", "Kalibrasyon eğrisi kurulamadı (yeterli kalibratör yok)."))
                continue
            y = r.cal_response
            if y is None:
                continue
            c = curve.concentration(y)
            if sr.sample_type == "cal" and sr.cal_conc:
                r.conc = c
                nom = sr.nominal(a)
                if not r.cal_excluded and c is not None and nom:
                    r.cal_accuracy = 100.0 * c / nom
                    lim = cal_mod.accuracy_limit(nom, curve.xmin, s.cal_accuracy_pct, s.cal_accuracy_lloq_pct)
                    if abs(r.cal_accuracy - 100.0) > lim:
                        r.flags.append(Flag(WARN, "CAL_ACCURACY",
                                            f"Kalibratör geri hesaplama %{r.cal_accuracy:.0f} (sınır ±%{lim:g})."))
                continue
            r.conc = c * sr.dilution if c is not None else None
            unit = f" {s.conc_unit}" if s.conc_unit else ""
            if c is not None and c > curve.xmax * (1 + 1e-9):
                r.flags.append(Flag(INFO, "CONC_HIGH", f"Kalibrasyon aralığının üstünde (en yüksek kalibratör "
                                                       f"{curve.xmax:g}{unit}); seyreltip tekrar analiz edin."))
            elif c is not None and c < curve.xmin * (1 - 1e-9):
                r.flags.append(Flag(INFO, "CONC_LOW", f"En düşük kalibratörün (LLOQ {curve.xmin:g}{unit}) altında."))
            if curve.r2 is not None and curve.r2 < s.cal_min_r2:
                r.flags.append(Flag(WARN, "CAL_R2", f"Kalibrasyon eğrisi R² {curve.r2:.4f} (< {s.cal_min_r2:g})."))
            if curve.n < s.cal_min_points:
                r.flags.append(Flag(WARN, "CAL_FEW", f"Eğri {curve.n} noktadan kuruldu (< {s.cal_min_points})."))
    return curves


REC_CODES = ("RECOVERY_OUT", "RECOVERY_INFO", "RECOVERY_NO_SPIKE")


def apply_recovery(samples: list[SampleResult], s: Settings) -> None:
    """QC/spike: geri kazanım = (bulunan − blank ortalaması) / eklenen × 100."""
    if not samples:
        return
    blanks = [sr for sr in samples if sr.sample_type == "blank"]
    for a in [r.analyte for r in samples[0].results]:
        bl = [sr.get(a.name) for sr in blanks]
        bl_conc = [r.conc for r in bl if r is not None and _found(r) and r.conc is not None]
        blank_mean = (sum(bl_conc) / len(bl_conc)) if (s.recovery_subtract_blank and bl_conc) else 0.0
        for sr in samples:
            r = sr.get(a.name)
            if r is None:
                continue
            r.flags = [f for f in r.flags if f.code not in REC_CODES]
            r.recovery = None
            if sr.sample_type != "qc" or a.is_istd or r.conc is None or not _found(r):
                continue
            if not sr.spike_conc:
                r.flags.append(Flag(INFO, "RECOVERY_NO_SPIKE", "Geri kazanım için eklenen konsantrasyonu girin."))
                continue
            nom = sr.nominal(a)
            if not nom:
                r.flags.append(Flag(INFO, "RECOVERY_NO_SPIKE", "Geri kazanım için eklenen konsantrasyonu girin."))
                continue
            r.recovery = 100.0 * (r.conc - blank_mean) / nom
            bl_txt = f", blank ortalaması {blank_mean:.4g} çıkarıldı" if blank_mean else ""
            if not (s.recovery_min_pct <= r.recovery <= s.recovery_max_pct):
                r.flags.append(Flag(WARN, "RECOVERY_OUT", f"Geri kazanım %{r.recovery:.0f} (kabul %{s.recovery_min_pct:g}–"
                                                          f"%{s.recovery_max_pct:g}{bl_txt})."))
            else:
                r.flags.append(Flag(INFO, "RECOVERY_INFO", f"Geri kazanım %{r.recovery:.0f}{bl_txt}."))


NICE_FACTORS = (0.001, 0.002, 0.0025, 0.005, 0.01, 0.02, 0.025, 0.05, 0.1, 0.2, 0.25, 0.5, 1.0,
                2.0, 2.5, 4.0, 5.0, 10.0, 20.0, 25.0, 50.0, 100.0, 1000.0)


def suggest_conc_factors(samples: list[SampleResult]) -> list[dict]:
    """Kalibratörlerdeki LabSolutions konsantrasyonu (Conc.) / girilen kalibratör kons. oranından madde başına
    katsayı önerir: en çok kalibratörün ±%35 içinde kaldığı yuvarlak değer (eşitlikte medyana en yakını). En az 3
    kalibratör ve en az %40'ı uymalı; metottakinden farklıysa öneri verir. Dönen: [{analyte, factor, current,
    median, n, agree}]."""
    cals = [sr for sr in samples if sr.sample_type == "cal" and sr.cal_conc]
    if not cals:
        return []
    out = []
    for a in [r.analyte for r in cals[0].results if not r.analyte.is_istd]:
        ratios = []
        for sr in cals:
            r = sr.get(a.name)
            ls = r.ls_ref if r is not None else None
            try:
                c = float(ls.get("Conc.")) if ls else None
            except (TypeError, ValueError):
                c = None
            if c is not None and c > 0:
                ratios.append(c / sr.cal_conc)
        if len(ratios) < 3:
            continue
        med = float(np.median(ratios))
        agree = lambda f: sum(1 for x in ratios if abs(x / f - 1) <= 0.35)
        nice = max(NICE_FACTORS, key=lambda f: (agree(f), -abs(np.log(med / f))))
        k = agree(nice)
        if k < 0.4 * len(ratios):
            continue
        if abs(nice - a.factor) > 1e-12:
            out.append({"analyte": a.name, "factor": nice, "current": a.factor, "median": med, "n": len(ratios), "agree": k})
    return out


def refresh_batch(samples: list[SampleResult], s: Settings) -> dict[str, ir_mod.Reference]:
    """Seri düzeyindeki tüm kontrolleri yeniler: ISTD bağlantısı, ISTD sapması, iyon oranı, matriks, kalibrasyon."""
    for sr in samples:
        link_istd(sr)
    batch_istd_check(samples, s)
    refs = apply_ion_ratio(samples, s)
    apply_matrix_checks(samples, s)
    apply_calibration(samples, s)
    apply_recovery(samples, s)
    return refs
