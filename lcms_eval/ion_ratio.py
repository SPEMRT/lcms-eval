"""İyon oranı (qualifier/quantifier) kontrolü — G/Ç'den bağımsız hesaplama modülü.

Kurallar (iyon_orani_spesifikasyonu.md):
  * oran_% = qualifier / quantifier x 100 (alan veya yükseklik; varsayılan alan)
  * referans = aynı serideki geçerli kalibratör oranlarının aritmetik ortalaması
    (blank / sıfır kalibratör / integrasyonu başarısız olanlar ve hariç tutulan seviyeler katılmaz),
    ya da sabit (elle girilmiş) referans
  * göreli tolerans: [ref x (1 - tol), ref x (1 + tol)]; varsayılan ±%30,
    isteğe bağlı kademeli mod (2002/657/EC)
  * karar: aralıkta -> PASS, dışında -> FAIL, hesaplanamıyorsa -> NA
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field

PASS, FAIL, NA = "PASS", "FAIL", "NA"
BASIS_AREA, BASIS_HEIGHT = "area", "height"
REF_CAL_MEAN, REF_FIXED, REF_SPIKE_MEAN = "calibrator_mean", "fixed", "spike_mean"
TOL_FIXED, TOL_TIERED = "fixed", "tiered"
RULE_ALL, RULE_ANY = "all", "any"


@dataclass
class IonRatioConfig:
    ratio_basis: str = BASIS_AREA
    reference_mode: str = REF_CAL_MEAN
    fixed_reference: float | None = None     # %; reference_mode == "fixed" iken
    exclude_cal_levels: list[str] = field(default_factory=list)
    tolerance_mode: str = TOL_FIXED
    tolerance: float = 0.30                   # kesir (0.30 = ±%30, göreli)
    qualifier_rule: str = RULE_ALL            # birden fazla qualifier: "all" / "any"


@dataclass
class Reference:
    value: float | None        # %
    n: int
    values: list[float]        # referansa katılan kalibratör oranları
    rsd: float | None          # %
    excluded: list[str]        # dışarıda kalan kalibratörler (neden ile)
    mode: str


@dataclass
class Judgement:
    decision: str              # PASS / FAIL / NA
    ratio: float | None
    reference: float | None
    low: float | None
    high: float | None
    deviation: float | None    # göreli sapma, %
    tolerance: float | None    # kullanılan tolerans (kesir)
    reason: str = ""


def _valid(v) -> bool:
    return v is not None and isinstance(v, (int, float)) and math.isfinite(v) and v >= 0


def compute_ratio(quant: float | None, qual: float | None) -> float | None:
    """Quantifier 0/yok, ya da negatif/NaN değer -> None."""
    if not _valid(quant) or not _valid(qual) or quant <= 0:
        return None
    return 100.0 * qual / quant


def tiered_tolerance(reference: float) -> float:
    """2002/657/EC kademeli tolerans (göreli, kesir)."""
    if reference > 50:
        return 0.20
    if reference > 20:
        return 0.25
    if reference > 10:
        return 0.30
    return 0.50


def effective_tolerance(cfg: IonRatioConfig, reference: float) -> float:
    return tiered_tolerance(reference) if cfg.tolerance_mode == TOL_TIERED else cfg.tolerance


def norm_level(level: str | None) -> str:
    return " ".join(str(level or "").replace(",", ".").lower().split())


def compute_reference(calibrators: list[tuple[str, str | None, float | None]],
                      cfg: IonRatioConfig) -> Reference:
    """`calibrators`: (ad, seviye, oran|None) listesi — yalnız kalibratör tipindeki numuneler."""
    if cfg.reference_mode == REF_FIXED:
        v = cfg.fixed_reference if _valid(cfg.fixed_reference) and cfg.fixed_reference > 0 else None
        return Reference(v, 0, [], None, [], REF_FIXED)
    excl = {norm_level(x) for x in cfg.exclude_cal_levels if str(x).strip()}
    used, skipped = [], []
    for name, level, ratio in calibrators:
        if level and norm_level(level) in excl:
            skipped.append(f"{name} (seviye hariç: {level})")
        elif ratio is None or not math.isfinite(ratio) or ratio < 0:
            skipped.append(f"{name} (oran yok / integrasyon başarısız)")
        else:
            used.append(ratio)
    if not used:
        return Reference(None, 0, [], None, skipped, cfg.reference_mode)
    mean = statistics.fmean(used)
    rsd = 100.0 * statistics.stdev(used) / mean if len(used) > 1 and mean > 0 else None
    return Reference(mean, len(used), used, rsd, skipped, cfg.reference_mode)


def judge(ratio: float | None, reference: float | None, cfg: IonRatioConfig) -> Judgement:
    if ratio is None:
        return Judgement(NA, None, reference, None, None, None, None, "oran hesaplanamadı")
    if reference is None or reference <= 0:
        return Judgement(NA, ratio, None, None, None, None, None, "referans oran yok")
    tol = effective_tolerance(cfg, reference)
    low, high = reference * (1 - tol), reference * (1 + tol)
    dev = 100.0 * (ratio - reference) / reference
    eps = 1e-9 * max(1.0, reference)
    decision = PASS if low - eps <= ratio <= high + eps else FAIL
    return Judgement(decision, ratio, reference, low, high, dev, tol)


def combine(decisions: list[str], rule: str = RULE_ALL) -> str:
    """Birden fazla qualifier için genel kimlik kararı."""
    if not decisions:
        return NA
    if rule == RULE_ANY:
        if PASS in decisions:
            return PASS
        return FAIL if FAIL in decisions else NA
    if FAIL in decisions:
        return FAIL
    return PASS if all(d == PASS for d in decisions) else NA
