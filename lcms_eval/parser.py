"""Shimadzu LabSolutions ASCII (TXT) okuyucu.

Desteklenen bölümler:
  [Header]                  -> dosya bilgisi
  [Sample Information]      -> numune adı (varsa)
  [MS Chromatogram]         -> TIC / MIC / MRM kromatogramları (MC çıktısı)
  [MS Quantitative Results] -> LabSolutions kantitatif sonuçları (varsa)

Hatalı bir blok tüm dosyanın okunmasını durdurmaz; dosyanın `warnings`
listesine eklenir.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

_SECTION = re.compile(r"^\s*\[(?P<name>[^\]]+)\]\s*$")
# Örnekler: "17-17MS(D+)m/z 337.1000>105.1000", "1-1MS(D+) TIC", "2-2MS(D+)m/z MIC1"
_LABEL = re.compile(
    r"^(?P<seg>\d+)-(?P<evt>\d+)\s*MS\s*\((?P<pol>[A-Za-z]?[+-])\)\s*(?:m/z\s*)?(?P<rest>.*)$"
)
_TRANSITION = re.compile(r"^(?P<q1>\d+(?:[.,]\d+)?)\s*>\s*(?P<q3>\d+(?:[.,]\d+)?)$")


def parse_number(text: str) -> float:
    """Ondalık virgül/nokta ve boşluk varyasyonlarına toleranslı sayı okuma."""
    s = str(text).strip().replace(" ", "").replace(" ", "")
    if not s:
        raise ValueError("boş değer")
    if "," in s and "." in s:
        # Hangisi sonda ise ondalık ayırıcı odur; diğeri binlik ayırıcıdır.
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    return float(s)


def _split(line: str) -> list[str]:
    if "\t" in line:
        return [p.strip() for p in line.split("\t")]
    return [p.strip() for p in re.split(r"\s{2,}", line.strip())]


@dataclass
class Trace:
    label: str
    kind: str  # "MRM", "TIC", "MIC" veya "OTHER"
    segment: int | None
    event: int | None
    polarity: str | None
    q1: float | None
    q3: float | None
    rt: np.ndarray
    intensity: np.ndarray
    rel_intensity: np.ndarray | None
    declared_points: int | None
    start_min: float | None
    end_min: float | None
    source_line: int

    @property
    def transition(self) -> str:
        if self.q1 is None or self.q3 is None:
            return self.label
        return f"{self.q1:.4f}>{self.q3:.4f}"

    def contains_rt(self, rt: float) -> bool:
        return len(self.rt) > 0 and self.rt[0] <= rt <= self.rt[-1]


@dataclass
class LabSolutionsFile:
    path: Path
    header: dict = field(default_factory=dict)
    sample_info: dict = field(default_factory=dict)
    traces: list[Trace] = field(default_factory=list)
    quant_results: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def sample_name(self) -> str:
        name = self.sample_info.get("Sample Name", "").strip()
        if name:
            return name
        data_file = self.header.get("Data File Name", "").strip()
        if data_file:
            return re.split(r"[\\/]", data_file)[-1].rsplit(".", 1)[0]
        return self.path.stem

    def mrm_traces(self) -> list[Trace]:
        return [t for t in self.traces if t.kind == "MRM"]

    def find_mrm(self, q1: float, q3: float, tol: float = 0.005) -> list[Trace]:
        return [t for t in self.mrm_traces()
                if abs(t.q1 - q1) <= tol and abs(t.q3 - q3) <= tol]


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp1254", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _parse_label(label: str) -> dict:
    out = dict(kind="OTHER", segment=None, event=None, polarity=None, q1=None, q3=None)
    m = _LABEL.match(label.strip())
    if not m:
        if label.strip().upper().endswith("TIC"):
            out["kind"] = "TIC"
        return out
    out.update(segment=int(m["seg"]), event=int(m["evt"]), polarity=m["pol"])
    rest = m["rest"].strip()
    t = _TRANSITION.match(rest)
    if t:
        out.update(kind="MRM", q1=parse_number(t["q1"]), q3=parse_number(t["q3"]))
    elif rest.upper() == "TIC" or rest.upper().endswith(" TIC"):
        out["kind"] = "TIC"
    elif rest.upper().startswith("MIC"):
        out["kind"] = "MIC"
    return out


def _parse_chromatogram(lines: list[tuple[int, str]], start_line: int, warnings: list[str]) -> Trace | None:
    meta: dict[str, str] = {}
    rt, inten, rel = [], [], []
    in_data = False
    bad = 0
    for ln, line in lines:
        if not line.strip():
            continue
        parts = _split(line)
        head = parts[0].lower().replace(" ", "")
        if head.startswith("r.time"):
            in_data = True
            continue
        if not in_data:
            meta[parts[0]] = parts[1] if len(parts) > 1 else ""
            continue
        try:
            rt.append(parse_number(parts[0]))
            inten.append(parse_number(parts[1]))
            rel.append(parse_number(parts[2]) if len(parts) > 2 and parts[2] else np.nan)
        except (ValueError, IndexError):
            bad += 1
    label = meta.get("m/z", "").strip()
    if not label:
        warnings.append(f"Satır {start_line}: kromatogram bloğunda 'm/z' etiketi yok, atlandı.")
        return None
    if not rt:
        warnings.append(f"Satır {start_line}: '{label}' bloğunda veri noktası yok, atlandı.")
        return None
    if bad:
        warnings.append(f"Satır {start_line}: '{label}' bloğunda {bad} satır okunamadı.")

    def _num(key):
        try:
            return parse_number(meta.get(key, ""))
        except ValueError:
            return None

    declared = _num("# of Points")
    if declared is not None and int(declared) != len(rt):
        warnings.append(f"Satır {start_line}: '{label}' bildirilen nokta sayısı {int(declared)}, okunan {len(rt)}.")
    info = _parse_label(label)
    rt_a = np.asarray(rt, float)
    order = np.argsort(rt_a, kind="stable")
    if np.any(np.diff(rt_a) < 0):
        warnings.append(f"Satır {start_line}: '{label}' RT değerleri sıralı değildi, sıralandı.")
    rel_a = np.asarray(rel, float)[order]
    return Trace(
        label=label, rt=rt_a[order], intensity=np.asarray(inten, float)[order],
        rel_intensity=None if np.all(np.isnan(rel_a)) else rel_a,
        declared_points=int(declared) if declared is not None else None,
        start_min=_num("Start Time(min)"), end_min=_num("End Time(min)"),
        source_line=start_line, **info,
    )


def _parse_quant(lines: list[tuple[int, str]]) -> list[dict]:
    header = None
    rows = []
    for _, line in lines:
        parts = line.split("\t")
        if parts and parts[0].strip() == "ID#":
            header = [p.strip() for p in parts]
            continue
        if header and parts and parts[0].strip().isdigit():
            rows.append(dict(zip(header, [p.strip() for p in parts])))
    return rows


def read_labsolutions_txt(path: str | Path) -> LabSolutionsFile:
    path = Path(path)
    result = LabSolutionsFile(path=path)
    text = _read_text(path)
    sections: list[tuple[str, int, list[tuple[int, str]]]] = []
    current = None
    for i, line in enumerate(text.splitlines(), start=1):
        m = _SECTION.match(line)
        if m:
            current = (m["name"].strip(), i, [])
            sections.append(current)
        elif current is not None:
            current[2].append((i, line))
    if not sections:
        result.warnings.append("Dosyada LabSolutions bölüm başlığı ([...]) bulunamadı.")
    for name, start, lines in sections:
        try:
            if name == "MS Chromatogram":
                tr = _parse_chromatogram(lines, start, result.warnings)
                if tr is not None:
                    result.traces.append(tr)
            elif name in ("Header", "Sample Information"):
                target = result.header if name == "Header" else result.sample_info
                for _, line in lines:
                    parts = line.split("\t")
                    if parts[0].strip():
                        target[parts[0].strip()] = parts[1].strip() if len(parts) > 1 else ""
            elif name == "MS Quantitative Results":
                result.quant_results = _parse_quant(lines)
        except Exception as exc:  # bir blok hatası dosyayı durdurmasın
            result.warnings.append(f"Satır {start}: [{name}] bölümü okunamadı: {exc}")
    if not result.mrm_traces():
        result.warnings.append(
            "Dosyada MRM geçişi bulunamadı. LabSolutions ASCII dönüşümünde 'MS Chromatogram (MC)' "
            "seçeneğinin işaretli olduğundan emin olun.")
    return result
