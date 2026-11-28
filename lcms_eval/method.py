"""Analit / MRM geçiş metot dosyası (CSV, Excel ile düzenlenebilir).

Sütunlar:
  id, analyte, type (Target/ISTD), quant_q1, quant_q3, qual_q1, qual_q3,
  expected_rt_min, rt_tolerance_min, internal_standard,
  expected_ion_ratio_pct, ion_ratio_tolerance_pct, notes
Boş bırakılan alanlar "tanımlı değil" kabul edilir; program bunları tahmin etmez.
`ion_ratio_tolerance_pct` beklenen orana göre BAĞIL yüzdedir (ör. 20 -> beklenen ±%20).
"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field
from pathlib import Path

from .parser import parse_number

COLUMNS = ["id", "analyte", "type", "quant_q1", "quant_q3", "qual_q1", "qual_q3",
           "expected_rt_min", "rt_tolerance_min", "internal_standard",
           "expected_ion_ratio_pct", "ion_ratio_tolerance_pct", "notes"]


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
    m = Method(path=path)
    text = path.read_bytes().decode("utf-8-sig", errors="replace")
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
            notes=row.get("notes", "").strip()))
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
        return "" if v is None else f"{v:g}"
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(COLUMNS)
        for a in method.analytes:
            w.writerow([a.id, a.name, a.type, f(a.quant_q1), f(a.quant_q3), f(a.qual_q1), f(a.qual_q3),
                        f(a.expected_rt), f(a.rt_tol), a.istd, f(a.expected_ratio), f(a.ratio_tol), a.notes])
