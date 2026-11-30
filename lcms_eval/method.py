"""Analit / MRM geçiş metot dosyası (CSV, Excel ile düzenlenebilir).

Sütunlar:
  id, analyte, type (Target/ISTD), quant_q1, quant_q3, qual_q1, qual_q3,
  expected_rt_min, rt_tolerance_min, internal_standard,
  expected_ion_ratio_pct, ion_ratio_tolerance_pct, notes,
  ion_ratio_reference_mode, ion_ratio_basis, ion_ratio_tolerance_mode, exclude_cal_levels
Boş bırakılan alanlar "tanımlı değil" kabul edilir; program bunları tahmin etmez.

İyon oranı (iyon_orani_spesifikasyonu.md):
  ion_ratio_reference_mode : calibrator_mean (varsayılan; serideki kalibratörlerin ortalaması) | fixed
  expected_ion_ratio_pct   : sabit referans oran (%), yalnız reference_mode = fixed iken kullanılır
  ion_ratio_tolerance_pct  : göreli tolerans (%), boşsa Ayarlar'daki varsayılan (30 -> referansın ±%30'u)
  ion_ratio_tolerance_mode : fixed | tiered (2002/657/EC kademeli); boşsa Ayarlar'daki varsayılan
  ion_ratio_basis          : area (varsayılan) | height
  exclude_cal_levels       : referanstan hariç tutulacak kalibratör seviyeleri, '|' ile ayrılır (ör. 0.02 ppb)

Entegrasyon (tek pencere; boşsa Ayarlar'daki değer):
  search_window_min : pik arama penceresi (beklenen RT ±, dk)
  boundary_pct      : sınır eşiği (apeks yüksekliğinin %'si)
  smoothing_points  : Savitzky–Golay penceresi (0 = kapalı, 5, 7)
  baseline_mode     : linear | zero
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

from .parser import parse_number

COLUMNS = ["id", "analyte", "type", "quant_q1", "quant_q3", "qual_q1", "qual_q3",
           "expected_rt_min", "rt_tolerance_min", "internal_standard",
           "expected_ion_ratio_pct", "ion_ratio_tolerance_pct", "notes",
           "ion_ratio_reference_mode", "ion_ratio_basis", "ion_ratio_tolerance_mode", "exclude_cal_levels",
           "search_window_min", "boundary_pct", "smoothing_points", "baseline_mode",
           "ls_curve", "ls_curve_a2", "ls_curve_a1", "ls_curve_a0", "conc_factor"]


@dataclass
class AnalyteDef:
    id: str
    name: str
    type: str
    quant_q1: float
    quant_q3: float
    qual_q1: float | None
    qual_q3: float | None
    expected_rt: float | None
    rt_tol: float | None
    istd: str
    expected_ratio: float | None
    ratio_tol: float | None
    notes: str = ""
    ratio_ref_mode: str = ""         # "" -> Ayarlar varsayılanı
    ratio_basis: str = ""
    ratio_tol_mode: str = ""
    exclude_cal_levels: list[str] = field(default_factory=list)
    search_window_min: float | None = None
    boundary_pct: float | None = None
    smoothing_points: int | None = None
    baseline_mode: str = ""
    ls_curve: str = ""               # LabSolutions eğri modeli (metot TXT'sinden; yalnız karşılaştırma için)
    ls_curve_a2: float | None = None
    ls_curve_a1: float | None = None
    ls_curve_a0: float | None = None
    conc_factor: float | None = None   # bu maddenin kalibratör/spike'taki kons. = girilen kons. × katsayı (boş = 1)

    @property
    def factor(self) -> float:
        return self.conc_factor if self.conc_factor else 1.0

    @property
    def is_istd(self) -> bool:
        return self.type.strip().upper() == "ISTD"

    @property
    def quant_label(self) -> str:
        return f"{self.quant_q1:.1f}>{self.quant_q3:.1f}"

    @property
    def qual_label(self) -> str:
        if self.qual_q1 is None:
            return ""
        return f"{self.qual_q1:.1f}>{self.qual_q3:.1f}"


@dataclass
class Method:
    path: Path | None
    analytes: list[AnalyteDef] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    name: str = ""

    def __post_init__(self):
        if not self.name and self.path is not None:
            self.name = Path(self.path).name

    def by_name(self, name: str) -> AnalyteDef | None:
        for a in self.analytes:
            if a.name == name:
                return a
        return None


def _opt(v):
    v = (v or "").strip()
    if not v:
        return None
    try:
        return parse_number(v)
    except ValueError:
        return None


def load_method(path: str | Path) -> Method:
    path = Path(path)
    m = load_method_text(path.read_bytes().decode("utf-8-sig", errors="replace"), path.name)
    m.path = path
    return m


def load_method_text(text: str, name: str = "metot.csv") -> Method:
    m = Method(path=None, name=name)
    if text.startswith("\ufeff"):
        text = text[1:]
    sample = text[:2000]
    delim = ";" if sample.count(";") > sample.count(",") else ","  # Türkçe Excel ';' kaydeder
    reader = csv.DictReader(text.splitlines(), delimiter=delim)
    for n, row in enumerate(reader, start=2):
        row = {(k or "").strip(): (v or "") for k, v in row.items()}
        name = row.get("analyte", "").strip()
        q1, q3 = _opt(row.get("quant_q1")), _opt(row.get("quant_q3"))
        if not name:
            continue
        if q1 is None or q3 is None:
            m.warnings.append(f"Satır {n}: '{name}' için quantifier Q1/Q3 eksik, atlandı.")
            continue
        m.analytes.append(AnalyteDef(
            id=row.get("id", "").strip() or str(len(m.analytes) + 1), name=name,
            type=row.get("type", "Target").strip() or "Target",
            quant_q1=q1, quant_q3=q3,
            qual_q1=_opt(row.get("qual_q1")), qual_q3=_opt(row.get("qual_q3")),
            expected_rt=_opt(row.get("expected_rt_min")), rt_tol=_opt(row.get("rt_tolerance_min")),
            istd=row.get("internal_standard", "").strip(),
            expected_ratio=_opt(row.get("expected_ion_ratio_pct")),
            ratio_tol=_opt(row.get("ion_ratio_tolerance_pct")),
            notes=row.get("notes", "").strip(),
            ratio_ref_mode=row.get("ion_ratio_reference_mode", "").strip().lower(),
            ratio_basis=row.get("ion_ratio_basis", "").strip().lower(),
            ratio_tol_mode=row.get("ion_ratio_tolerance_mode", "").strip().lower(),
            exclude_cal_levels=[x.strip() for x in row.get("exclude_cal_levels", "").split("|") if x.strip()],
            search_window_min=_opt(row.get("search_window_min")),
            boundary_pct=_opt(row.get("boundary_pct")),
            smoothing_points=(int(_opt(row.get("smoothing_points"))) if _opt(row.get("smoothing_points")) is not None else None),
            baseline_mode=row.get("baseline_mode", "").strip().lower(),
            ls_curve=row.get("ls_curve", "").strip(),
            ls_curve_a2=_opt(row.get("ls_curve_a2")), ls_curve_a1=_opt(row.get("ls_curve_a1")),
            ls_curve_a0=_opt(row.get("ls_curve_a0")), conc_factor=_opt(row.get("conc_factor"))))
    istds = {a.name for a in m.analytes if a.is_istd}
    for a in m.analytes:
        if a.istd and not a.is_istd and a.istd not in istds:
            m.warnings.append(f"'{a.name}' için iç standart '{a.istd}' metotta ISTD olarak tanımlı değil.")
    names = [a.name for a in m.analytes]
    for d in sorted({x for x in names if names.count(x) > 1}):
        m.warnings.append(f"'{d}' adı metotta birden fazla kez geçiyor; adlar benzersiz olmalı.")
    return m


def save_method(method: Method, path: str | Path) -> None:
    def f(v):
        return "" if v is None else f"{v:.10g}"
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(COLUMNS)
        for a in method.analytes:
            w.writerow([a.id, a.name, a.type, f(a.quant_q1), f(a.quant_q3), f(a.qual_q1), f(a.qual_q3),
                        f(a.expected_rt), f(a.rt_tol), a.istd, f(a.expected_ratio), f(a.ratio_tol), a.notes,
                        a.ratio_ref_mode, a.ratio_basis, a.ratio_tol_mode, "|".join(a.exclude_cal_levels),
                        f(a.search_window_min), f(a.boundary_pct),
                        "" if a.smoothing_points is None else str(a.smoothing_points), a.baseline_mode,
                        a.ls_curve, f(a.ls_curve_a2), f(a.ls_curve_a1), f(a.ls_curve_a0), f(a.conc_factor)])
