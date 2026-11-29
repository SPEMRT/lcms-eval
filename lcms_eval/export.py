"""Sonuçların Excel (xlsx) ve CSV olarak dışa aktarılması."""
from __future__ import annotations

import csv
import datetime as dt
from dataclasses import asdict
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from . import __version__
from .evaluate import SAMPLE_TYPES, AnalyteResult, SampleResult, Settings
from .method import Method

STATUS_FILL = {
    "Uygun": "E6F4EA", "Onaylandı": "D4ECFF", "Onaylandı (uyarılı)": "D4ECFF",
    "Kontrol et": "FFF4D6", "Pik bulunamadı": "FDE2E1", "Pik yok (analist)": "EEEEEE",
}

COLUMNS = ["Numune", "Numune tipi", "Kal. seviyesi", "Dosya", "Analit", "Tip", "Quant geçiş", "Qualifier",
           "Beklenen RT", "RT", "Başlangıç", "Bitiş", "Baz çizgisi", "Quant alan", "Quant yükseklik", "S/N",
           "Tailing (USP)", "Qual apeks RT", "Qual alan", "Qual yükseklik",
           "Oran bazı", "İyon oranı %", "Yükseklik oranı % (kontrol)", "Referans %", "Alt sınır %", "Üst sınır %", "Sapma % (göreli)",
           "İyon oranı kararı", "ISTD", "ISTD alan", "Alan/ISTD",
           "Konsantrasyon", "Birim", "Seyreltme", "Kal. konsantrasyonu", "Kal. doğruluk %",
           "Eklenen kons. (spike)", "Geri kazanım %",
           "Entegrasyon", "Durum", "Uyarılar", "LS RT", "LS başlangıç", "LS bitiş", "LS alan"]


def _r(v, nd=3):
    return None if v is None else round(float(v), nd)


def result_row(sr: SampleResult, r: AnalyteResult, unit: str = "") -> list:
    a, q, l, ls = r.analyte, r.quant, r.qual, r.ls_ref or {}
    absent = r.marked_absent
    qq = None if absent else q
    ll = None if absent else l

    def lsnum(key):
        try:
            return float(ls[key])
        except (KeyError, ValueError, TypeError):
            return None

    j = r.ion if a.qual_q1 is not None else None
    return [
        sr.sample.sample_name, SAMPLE_TYPES.get(sr.sample_type, sr.sample_type), sr.cal_level,
        sr.sample.path.name, a.name, a.type, a.quant_label, a.qual_label,
        a.expected_rt, _r(qq and qq.rt), _r(qq and qq.start), _r(qq and qq.end), qq.baseline_mode if qq else None,
        _r(qq and qq.area, 0), _r(qq and qq.height, 0), _r(qq and qq.sn, 1), _r(qq and qq.tailing, 2),
        _r(ll and ll.rt), _r(ll and ll.area, 0), _r(ll and ll.height, 0),
        r.ratio_basis if a.qual_q1 is not None else None,
        None if absent else _r(r.ratio, 1), None if absent else _r(r.height_ratio, 1), _r(j and j.reference, 1), _r(j and j.low, 1), _r(j and j.high, 1),
        _r(j and j.deviation, 1), r.ion_decision or None, a.istd,
        _r(r.istd_area, 0), None if absent else _r(r.response, 5),
        None if absent else _r(r.conc, 4), unit if r.conc is not None else None,
        sr.dilution if sr.sample_type != "cal" else None, sr.cal_conc if sr.sample_type == "cal" else None,
        _r(r.cal_accuracy, 1),
        sr.spike_conc if sr.sample_type == "qc" else None, _r(r.recovery, 1),
        "Manuel" if r.manual else "Otomatik", r.status,
        " | ".join(f.message for f in r.flags if f.level != "bilgi"),
        lsnum("R. Time"), lsnum("Start Time"), lsnum("End Time"), lsnum("Area"),
    ]


def _autosize(ws):
    for col in ws.columns:
        width = max(len(str(c.value)) if c.value is not None else 0 for c in col)
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(max(10, width + 2), 60)


def _header(ws, cols):
    ws.append(cols)
    for c in ws[1]:
        c.font = Font(bold=True)
    ws.freeze_panes = "A2"


def export_excel(samples: list[SampleResult], method: Method, settings: Settings, path: str | Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Sonuçlar"
    _header(ws, COLUMNS)
    status_col = COLUMNS.index("Durum") + 1
    review = []
    for sr in samples:
        for r in sr.results:
            row = result_row(sr, r, settings.conc_unit)
            ws.append(row)
            fill = STATUS_FILL.get(r.status)
            if fill:
                ws.cell(ws.max_row, status_col).fill = PatternFill("solid", fgColor=fill)
            if r.status in ("Kontrol et", "Pik bulunamadı"):
                review.append(row)
    _autosize(ws)

    ws2 = wb.create_sheet("Kontrol listesi")
    _header(ws2, COLUMNS)
    for row in review:
        ws2.append(row)
    _autosize(ws2)

    names = [a.name for a in method.analytes]
    for title, getter in (("Alan matrisi", lambda r: _r(r.quant and r.quant.area, 0)),
                          ("İyon oranı matrisi", lambda r: _r(r.ratio, 1)),
                          ("RT matrisi", lambda r: _r(r.quant and r.quant.rt))):
        wsm = wb.create_sheet(title)
        _header(wsm, ["Numune"] + names)
        for sr in samples:
            vals = []
            for n in names:
                r = sr.get(n)
                vals.append(None if (r is None or r.marked_absent) else getter(r))
            wsm.append([sr.sample.sample_name] + vals)
            for j, n in enumerate(names, start=2):
                r = sr.get(n)
                fill = STATUS_FILL.get(r.status) if r else None
                if fill:
                    wsm.cell(wsm.max_row, j).fill = PatternFill("solid", fgColor=fill)
        _autosize(wsm)

    wsr = wb.create_sheet("İyon oranı referansları")
    _header(wsr, ["Analit", "Qualifier", "Referans modu", "Oran bazı", "Referans %", "n kalibratör",
                  "Kalibratör oranları %", "RSD %", "Tolerans modu", "Tolerans ±% (göreli)", "Hariç seviyeler",
                  "Dışarıda kalanlar"])
    if samples:
        from .evaluate import ratio_config
        for r0 in samples[0].results:
            a = r0.analyte
            if a.qual_q1 is None:
                continue
            ref, cfg = r0.ion_ref, ratio_config(a, settings)
            wsr.append([a.name, a.qual_label, cfg.reference_mode, cfg.ratio_basis, _r(ref and ref.value, 1),
                        ref.n if ref else 0, ", ".join(f"{v:.1f}" for v in ref.values) if ref else "",
                        _r(ref and ref.rsd, 1), cfg.tolerance_mode,
                        "kademeli" if cfg.tolerance_mode == "tiered" else round(cfg.tolerance * 100, 1),
                        "|".join(cfg.exclude_cal_levels), "; ".join(ref.excluded) if ref else ""])
    _autosize(wsr)

    from .evaluate import matrix_summary
    wsm2 = wb.create_sheet("Matriks kontrolü")
    _header(wsm2, ["Analit", "İyon oranı referansı %", "n", "Spike/QC oranları % (karar, sapma)",
                   "Blank quant alanı", "Blank / spike alan %", "Geri kazanım %", "Değerlendirme"])
    for row in matrix_summary(samples):
        if row["is_istd"]:
            continue
        qc = "; ".join(f"{n}: {('%.1f' % v) if v is not None else '—'} ({d or '—'}"
                       f"{(', %+.0f%%' % dv) if dv is not None else ''})" for n, v, d, dv in row["qc"])
        bl = "; ".join(f"{n}: {('%.0f' % ar) if ar is not None else 'pik yok'}" for n, ar, _ in row["blank"])
        rec = "; ".join(f"{n}: {('%.0f' % v) if v is not None else '—'}" for n, v, _ in row["recovery"])
        wsm2.append([row["analyte"], _r(row["reference"], 1), row["ref_n"], qc, bl, _r(row["blank_pct"], 1), rec, row["note"]])
    _autosize(wsm2)

    wsc = wb.create_sheet("Kalibrasyon")
    _header(wsc, ["Analit", "Model", "Ağırlık", "a2", "a1 (eğim)", "a0 (kesişim)", "R²", "n", "Aralık",
                  "Noktalar (kons.: doğruluk %)", "LabSolutions eğrisi (metot)"])
    if samples:
        for r0 in samples[0].results:
            a, c = r0.analyte, r0.curve
            if a.is_istd:
                continue
            ls = (f"{a.ls_curve}: y = {a.ls_curve_a1:g}·x + {a.ls_curve_a0:g}" if a.ls_curve_a1 is not None else "")
            if c is None:
                wsc.append([a.name, None, None, None, None, None, None, 0, None, "eğri yok", ls])
                continue
            pts = "; ".join(f"{x:g}: {('%.0f' % acc) if acc is not None else '—'}{'' if u else ' (çıkarıldı)'}"
                            for _, x, _, u, _, acc in c.points)
            wsc.append([a.name, c.model, c.weighting, _r(c.a2, 8), _r(c.a1, 8), _r(c.a0, 8), _r(c.r2, 5), c.n,
                        f"{c.xmin:g}–{c.xmax:g} {settings.conc_unit}".strip(), pts, ls])
    _autosize(wsc)

    ws3 = wb.create_sheet("Ayarlar")
    ws3.append(["Program", f"LCMS Eval {__version__}"])
    ws3.append(["Tarih", dt.datetime.now().strftime("%Y-%m-%d %H:%M")])
    ws3.append(["Metot dosyası", str(method.path) if method.path else ""])
    ws3.append(["Alan birimi", "intensity x saniye (LabSolutions uyumlu, doğrusal baseline)"])
    ws3.append(["İyon oranı", "Qual / Quant x 100; referans = serideki kalibratörlerin ortalaması (veya sabit); "
                              "göreli tolerans; karar PASS / FAIL / NA"])
    for k, v in asdict(settings).items():
        ws3.append([k, v])
    ws3.append([])
    ws3.append(["Not", "Uyarılar yalnızca analist incelemesini yönlendirir; valide metot veya "
                       "laboratuvar kararının yerine geçmez."])
    _autosize(ws3)
    wb.save(path)


def export_csv(samples: list[SampleResult], path: str | Path) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(COLUMNS)
        for sr in samples:
            for r in sr.results:
                w.writerow(result_row(sr, r))
