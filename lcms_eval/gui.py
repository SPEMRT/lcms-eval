"""LCMS Eval masaüstü arayüzü (PySide6 + pyqtgraph)."""
from __future__ import annotations

import sys
from dataclasses import fields
from pathlib import Path

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QListWidget,
    QLineEdit, QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QSplitter, QTableWidget,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)

from . import __version__
from .evaluate import (
    SAMPLE_TYPES, AnalyteResult, SampleResult, Settings, evaluate_sample, refresh_batch,
    reintegrate_auto, set_quant_bounds, update_flags,
)
from .export import STATUS_FILL, export_csv, export_excel
from .method import Method, load_method
from .parser import read_labsolutions_txt

QUANT_COLOR = "#1f6fb4"
QUAL_COLOR = "#e07b00"
APP_DIR = Path(__file__).resolve().parent.parent

RESULT_COLS = ["Analit", "Tip", "Bekl. RT", "RT", "ΔRT", "Quant alan", "Qual alan",
               "İyon oranı %", "Ref. oran %", "Kabul aralığı %", "Sapma %", "Oran kararı", "S/N", "Alan/ISTD", "Ent.", "Durum", "Uyarılar"]

CHOICES = {
    "apex_mode": [("highest", "Penceredeki en yüksek pik"), ("nearest", "Beklenen RT'ye en yakın pik")],
    "baseline_mode": [("linear", "Doğrusal (vadiden vadiye)"), ("zero", "Sıfır")],
    "smoothing_points": [(0, "Kapalı"), (5, "Savitzky–Golay 5 nokta"), (7, "Savitzky–Golay 7 nokta")],
    "ratio_tolerance_mode": [("fixed", "Sabit (göreli ±%)"), ("tiered", "Kademeli (2002/657/EC)")],
    "ratio_basis": [("area", "Alan"), ("height", "Yükseklik")],
    "ratio_reference_mode": [("calibrator_mean", "Serideki kalibratör ortalaması"), ("fixed", "Sabit (metottaki değer)")],
    "qualifier_rule": [("all", "Tüm qualifier'lar PASS"), ("any", "En az biri PASS")],
}


def fmt_int(v):
    return "" if v is None else f"{v:,.0f}".replace(",", " ")


def fmt(v, nd=3):
    return "" if v is None else f"{v:.{nd}f}"


class SettingsDialog(QDialog):
    LABELS = {
        "search_window_min": "Pik arama penceresi (beklenen RT ±, dk)",
        "apex_mode": "Apeks seçimi",
        "smoothing_points": "Yumuşatma (yalnız sınır tespiti için)",
        "boundary_pct": "Sınır eşiği (gerçek zeminin üstünde, apeks yüksekliğinin %'si)",
        "baseline_region_min": "Zemin tahmini bölgesi (apeks ±, dk)",
        "valley_rise_noise": "Vadi: yeniden yükselme (gürültü σ katı)",
        "baseline_mode": "Baz çizgisi",
        "baseline_avg_points": "Baz uç değeri: ortalanan nokta sayısı",
        "clip_negative": "Baz çizgisi altını alana katma (0'a kırp)",
        "max_tailing": "En fazla USP kuyruklanma faktörü",
        "max_apex_shift_min": "Qual/quant apeks farkı eşiği (dk)",
        "ratio_height_diff_pct": "Alan/yükseklik oranı farkı eşiği (%)",
        "default_rt_tol_min": "Varsayılan RT toleransı (±, dk)",
        "qual_search_min": "Qual arama penceresi (quant RT ±, dk)",
        "qq_rt_tol_min": "Quant/qual RT farkı eşiği (dk)",
        "min_sn_detect": "Pik saptama için en az S/N",
        "min_sn_quant": "Düşük S/N uyarı eşiği",
        "max_width_min": "En fazla FWHM (dk)",
        "max_asymmetry": "En fazla asimetri (%10 yükseklik)",
        "second_peak_frac": "İkinci pik uyarısı (ana pike oranı)",
        "istd_dev_pct": "ISTD alan sapması eşiği (%)",
        "ls_area_dev_pct": "LabSolutions alan farkı eşiği (%)",
        "qual_same_bounds": "Qual'ı quant sınırlarıyla entegre et",
        "ratio_tolerance_pct": "İyon oranı toleransı (göreli ±%)",
        "ratio_tolerance_mode": "Tolerans modu",
        "ratio_basis": "İyon oranı bazı",
        "ratio_reference_mode": "Referans oran",
        "ratio_rsd_warn_pct": "Kalibratör oran RSD uyarı eşiği (%)",
        "qualifier_rule": "Birden fazla qualifier kuralı",
        "max_background_ratio": "Yüksek arka plan eşiği (baseline / pik yüksekliği)",
    }

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Ayarlar")
        self.widgets = {}
        form = QFormLayout(self)
        for f in fields(Settings):
            v = getattr(settings, f.name)
            if isinstance(v, bool):
                w = QCheckBox()
                w.setChecked(v)
            elif f.name in CHOICES:
                w = QComboBox()
                for key, label in CHOICES[f.name]:
                    w.addItem(label, key)
                w.setCurrentIndex(max(0, w.findData(v)))
            else:
                w = QDoubleSpinBox()
                w.setDecimals(3)
                w.setRange(0, 10000)
                w.setSingleStep(0.01 if v < 1 else 1)
                w.setValue(v)
            self.widgets[f.name] = w
            form.addRow(self.LABELS.get(f.name, f.name), w)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def values(self) -> Settings:
        kw = {}
        for name, w in self.widgets.items():
            if isinstance(w, QCheckBox):
                kw[name] = w.isChecked()
            elif isinstance(w, QComboBox):
                kw[name] = w.currentData()
            else:
                kw[name] = int(w.value()) if isinstance(getattr(Settings(), name), int) else w.value()
        return Settings(**kw)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"LCMS Eval {__version__} — LC-MS/MS MRM hızlı değerlendirme")
        self.resize(1500, 920)
        self.settings = Settings()
        self.method: Method | None = None
        self.samples: list[SampleResult] = []
        self.cur_sample: SampleResult | None = None
        self.cur: AnalyteResult | None = None
        self._updating = False
        self.setAcceptDrops(True)
        self._build()
        self._autoload_method()

    # ------------------------------------------------------------------ UI
    def _build(self):
        tb = self.addToolBar("Ana")
        for text, slot, key in (("TXT Aç…", self.open_txt, "Ctrl+O"), ("Metot Aç…", self.open_method, None),
                                ("Excel'e Aktar…", self.export, "Ctrl+S"), ("Ayarlar…", self.edit_settings, None),
                                ("Tümünü yeniden entegre et", self.reintegrate_all, None)):
            act = QAction(text, self)
            act.triggered.connect(slot)
            if key:
                act.setShortcut(QKeySequence(key))
            tb.addAction(act)
        self.method_label = QLabel()
        tb.addSeparator()
        tb.addWidget(self.method_label)

        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)

        # --- İnceleme sekmesi
        review = QSplitter(Qt.Horizontal)
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.addWidget(QLabel("Numuneler"))
        self.sample_list = QListWidget()
        self.sample_list.currentRowChanged.connect(self.select_sample)
        lv.addWidget(self.sample_list)
        sform = QFormLayout()
        self.type_combo = QComboBox()
        for key, label in SAMPLE_TYPES.items():
            self.type_combo.addItem(label, key)
        self.type_combo.currentIndexChanged.connect(self.sample_meta_changed)
        self.level_edit = QLineEdit()
        self.level_edit.setPlaceholderText("ör. 0.05 ppb")
        self.level_edit.editingFinished.connect(self.sample_meta_changed)
        sform.addRow("Numune tipi:", self.type_combo)
        sform.addRow("Kal. seviyesi:", self.level_edit)
        lv.addLayout(sform)
        review.addWidget(left)

        right = QSplitter(Qt.Vertical)
        plot_box = QWidget()
        pv = QVBoxLayout(plot_box)
        pv.setContentsMargins(0, 0, 0, 0)
        pg.setConfigOptions(antialias=True, background="w", foreground="k")
        self.plot = pg.PlotWidget()
        self.plot.setLabel("bottom", "Retansiyon zamanı (dk)")
        self.plot.setLabel("left", "Intensity (ham)")
        self.plot.showGrid(x=True, y=True, alpha=0.2)
        self.legend = self.plot.addLegend(offset=(10, 10))
        pv.addWidget(self.plot, 1)

        ctl = QHBoxLayout()
        self.scale_qual = QCheckBox("Qual'ı quant yüksekliğine ölçekle (görsel)")
        self.scale_qual.toggled.connect(self.redraw)
        ctl.addWidget(self.scale_qual)
        ctl.addStretch(1)
        for text, slot in (("Otomatik entegre et", self.auto_current),
                           ("Pik yok", self.mark_absent),
                           ("Onayla ve sonraki  [Enter]", self.approve_next)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            ctl.addWidget(b)
        pv.addLayout(ctl)
        self.info = QLabel()
        self.info.setTextFormat(Qt.RichText)
        self.info.setWordWrap(True)
        pv.addWidget(self.info)
        right.addWidget(plot_box)

        tbox = QWidget()
        tv = QVBoxLayout(tbox)
        tv.setContentsMargins(0, 0, 0, 0)
        self.only_review = QCheckBox("Yalnız kontrol gerekenleri göster")
        self.only_review.toggled.connect(self.fill_table)
        tv.addWidget(self.only_review)
        self.table = QTableWidget(0, len(RESULT_COLS))
        self.table.setHorizontalHeaderLabels(RESULT_COLS)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self.select_row)
        tv.addWidget(self.table)
        right.addWidget(tbox)
        right.setSizes([560, 360])
        review.addWidget(right)
        review.setSizes([260, 1240])
        self.tabs.addTab(review, "İnceleme")

        # --- Seri özeti sekmesi
        batch = QWidget()
        bv = QVBoxLayout(batch)
        row = QHBoxLayout()
        row.addWidget(QLabel("Gösterilen değer:"))
        self.matrix_mode = QComboBox()
        self.matrix_mode.addItems(["Quant alan", "İyon oranı %", "RT", "Alan/ISTD"])
        self.matrix_mode.currentIndexChanged.connect(self.fill_matrix)
        row.addWidget(self.matrix_mode)
        row.addWidget(QLabel("   Hücreye çift tıklayınca o numune/analit incelemede açılır."))
        row.addStretch(1)
        bv.addLayout(row)
        self.matrix = QTableWidget()
        self.matrix.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.matrix.cellDoubleClicked.connect(self.matrix_jump)
        bv.addWidget(self.matrix)
        self.tabs.addTab(batch, "Seri özeti")

        QShortcut(QKeySequence(Qt.Key_Return), self, self.approve_next)
        QShortcut(QKeySequence(Qt.Key_Enter), self, self.approve_next)
        self.statusBar().showMessage("TXT dosyalarını açın veya pencereye sürükleyip bırakın.")

        # grafik öğeleri
        self.quant_region = pg.LinearRegionItem(brush=pg.mkBrush(31, 111, 180, 35),
                                                pen=pg.mkPen(QUANT_COLOR, width=2))

        self.quant_region.sigRegionChanged.connect(self.quant_dragged)

    # ------------------------------------------------------------- dosyalar
    def _autoload_method(self):
        cands = sorted((APP_DIR / "methods").glob("*.csv"))
        if cands:
            self.set_method(load_method(cands[0]))
        else:
            self.method_label.setText("  Metot yüklenmedi")

    def set_method(self, m: Method):
        self.method = m
        tag = " (TASLAK — analist doğrulaması gerekli)" if "TASLAK" in m.path.name.upper() else ""
        self.method_label.setText(f"  Metot: {m.path.name} — {len(m.analytes)} analit{tag}")
        if m.warnings:
            QMessageBox.warning(self, "Metot uyarıları", "\n".join(m.warnings))
        if self.samples:
            self.samples = [self._reevaluate(sr) for sr in self.samples]
            refresh_batch(self.samples, self.settings)
            self.refresh_all()

    def open_method(self):
        path, _ = QFileDialog.getOpenFileName(self, "Metot CSV dosyası", str(APP_DIR / "methods"),
                                              "CSV (*.csv)")
        if path:
            try:
                self.set_method(load_method(path))
            except Exception as exc:
                QMessageBox.critical(self, "Metot okunamadı", str(exc))

    def open_txt(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "LabSolutions ASCII TXT dosyaları", "",
                                                "TXT (*.txt);;Tüm dosyalar (*)")
        self.load_files(paths)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.load_files([u.toLocalFile() for u in e.mimeData().urls()])

    def load_files(self, paths):
        if not paths:
            return
        if self.method is None:
            QMessageBox.warning(self, "Metot yok", "Önce bir metot (analit/geçiş) CSV dosyası açın.")
            return
        problems = []
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for p in paths:
                try:
                    f = read_labsolutions_txt(p)
                except Exception as exc:
                    problems.append(f"{Path(p).name}: okunamadı ({exc})")
                    continue
                if f.warnings:
                    problems.append(f"{Path(p).name}:\n  " + "\n  ".join(f.warnings[:8]))
                if not f.mrm_traces():
                    continue
                self.samples.append(evaluate_sample(f, self.method, self.settings))
            refresh_batch(self.samples, self.settings)
        finally:
            QApplication.restoreOverrideCursor()
        self.refresh_all()
        if problems:
            QMessageBox.warning(self, "Dosya uyarıları", "\n\n".join(problems))
        if self.sample_list.currentRow() < 0 and self.samples:
            self.sample_list.setCurrentRow(0)

    # ------------------------------------------------------------ tablolar
    def refresh_all(self):
        row = max(self.sample_list.currentRow(), 0)
        self.sample_list.blockSignals(True)
        self.sample_list.clear()
        for sr in self.samples:
            self.sample_list.addItem(QListWidgetItem(self._sample_text(sr)))
        self.sample_list.blockSignals(False)
        if self.samples:
            self.sample_list.setCurrentRow(min(row, len(self.samples) - 1))
            self.select_sample(self.sample_list.currentRow())
        self.fill_matrix()

    def _sample_text(self, sr):
        n = sum(r.status in ("Kontrol et", "Pik bulunamadı") for r in sr.results if not r.analyte.is_istd)
        t = SAMPLE_TYPES.get(sr.sample_type, sr.sample_type)
        name = f"[{t}{' ' + sr.cal_level if sr.sample_type == 'cal' and sr.cal_level else ''}] {sr.sample.sample_name}"
        return f"{name}   [{n} kontrol]" if n else name

    def select_sample(self, row):
        if row < 0 or row >= len(self.samples):
            return
        self.cur_sample = self.samples[row]
        self.type_combo.blockSignals(True)
        self.type_combo.setCurrentIndex(max(0, self.type_combo.findData(self.cur_sample.sample_type)))
        self.type_combo.blockSignals(False)
        self.level_edit.setText(self.cur_sample.cal_level)
        self.fill_table()

    def _reevaluate(self, sr):
        new = evaluate_sample(sr.sample, self.method, self.settings)
        new.sample_type, new.cal_level = sr.sample_type, sr.cal_level
        return new

    def sample_meta_changed(self):
        if self.cur_sample is None:
            return
        self.cur_sample.sample_type = self.type_combo.currentData()
        self.cur_sample.cal_level = self.level_edit.text().strip()
        refresh_batch(self.samples, self.settings)
        self.fill_table()
        self.fill_matrix()
        for i, sr in enumerate(self.samples):
            self.sample_list.item(i).setText(self._sample_text(sr))

    def _visible_results(self):
        if self.cur_sample is None:
            return []
        rs = self.cur_sample.results
        if self.only_review.isChecked():
            rs = [r for r in rs if r.status in ("Kontrol et", "Pik bulunamadı")]
        return rs

    def fill_table(self):
        rs = self._visible_results()
        keep = self.cur.analyte.name if self.cur else None
        self.table.blockSignals(True)
        self.table.setRowCount(len(rs))
        for i, r in enumerate(rs):
            self._fill_row(i, r)
        self.table.blockSignals(False)
        idx = next((i for i, r in enumerate(rs) if r.analyte.name == keep), 0)
        if rs:
            self.table.selectRow(idx)
            self.select_row()

    def _fill_row(self, i, r: AnalyteResult):
        a, q, l = r.analyte, r.quant, r.qual
        absent = r.marked_absent
        q = None if absent else q
        drt = (q.rt - a.expected_rt) if (q and a.expected_rt is not None) else None
        vals = [a.name, a.type, fmt(a.expected_rt), fmt(q and q.rt), fmt(drt),
                fmt_int(q and q.area), fmt_int(None if absent or l is None else l.area),
                fmt(None if absent else r.ratio, 1), fmt(r.ion.reference if r.ion else None, 1),
                (f"{r.ion.low:.1f}–{r.ion.high:.1f} (±{round(r.ion.tolerance * 100)})" if r.ion and r.ion.low is not None else ""),
                (f"{r.ion.deviation:+.1f}" if r.ion and r.ion.deviation is not None else ""),
                r.ion_decision, fmt(q and q.sn, 0),
                fmt(None if absent else r.response, 4), "M" if r.manual else "",
                r.status, "; ".join(f.message for f in r.flags if f.level != "bilgi")]
        color = QColor("#" + STATUS_FILL.get(r.status, "FFFFFF"))
        for j, v in enumerate(vals):
            it = QTableWidgetItem(v)
            it.setBackground(color)
            if 2 <= j <= 14 and j != 11:
                it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(i, j, it)

    def _refresh_current_row(self):
        rs = self._visible_results()
        for i, r in enumerate(rs):
            if r is self.cur:
                self.table.blockSignals(True)
                self._fill_row(i, r)
                self.table.blockSignals(False)
        if self.cur_sample:
            item = self.sample_list.item(self.samples.index(self.cur_sample))
            if item:
                item.setText(self._sample_text(self.cur_sample))

    def select_row(self):
        rows = self.table.selectionModel().selectedRows()
        rs = self._visible_results()
        if not rows or rows[0].row() >= len(rs):
            return
        self.cur = rs[rows[0].row()]
        self.redraw(reset_view=True)

    def fill_matrix(self):
        if not self.method:
            return
        names = [a.name for a in self.method.analytes]
        self.matrix.clear()
        self.matrix.setRowCount(len(self.samples))
        self.matrix.setColumnCount(len(names))
        self.matrix.setHorizontalHeaderLabels(names)
        self.matrix.setVerticalHeaderLabels([sr.sample.sample_name for sr in self.samples])
        mode = self.matrix_mode.currentText()
        for i, sr in enumerate(self.samples):
            for j, n in enumerate(names):
                r = sr.get(n)
                if r is None:
                    continue
                q = None if r.marked_absent else r.quant
                if mode == "Quant alan":
                    v = fmt_int(q and q.area)
                elif mode == "İyon oranı %":
                    v = fmt(None if r.marked_absent else r.ratio, 1)
                elif mode == "RT":
                    v = fmt(q and q.rt)
                else:
                    v = fmt(None if r.marked_absent else r.response, 4)
                it = QTableWidgetItem(v)
                it.setBackground(QColor("#" + STATUS_FILL.get(r.status, "FFFFFF")))
                it.setToolTip(f"{r.status}\n" + "\n".join(f.message for f in r.flags))
                self.matrix.setItem(i, j, it)
        self.matrix.resizeColumnsToContents()

    def matrix_jump(self, row, col):
        self.tabs.setCurrentIndex(0)
        self.only_review.setChecked(False)
        self.sample_list.setCurrentRow(row)
        name = self.method.analytes[col].name
        for i, r in enumerate(self._visible_results()):
            if r.analyte.name == name:
                self.table.selectRow(i)
                break

    # --------------------------------------------------------------- grafik
    def redraw(self, reset_view=False):
        r = self.cur
        self.plot.clear()
        self.legend.clear()
        if r is None or r.quant_trace is None:
            self.info.setText("Bu analit için quant geçişi dosyada yok." if r else "")
            return
        a, qt, lt = r.analyte, r.quant_trace, r.qual_trace
        self.plot.setTitle(f"{self.cur_sample.sample.sample_name} — {a.name}")
        self.plot.plot(qt.rt, qt.intensity, pen=pg.mkPen(QUANT_COLOR, width=2),
                       name=f"Quant {a.quant_label} (event {qt.event})")
        scale = 1.0
        if lt is not None:
            if self.scale_qual.isChecked() and r.quant and r.qual and r.qual.height > 0:
                scale = r.quant.height / r.qual.height
            nm = f"Qual {a.qual_label}" + (f" ×{scale:.2f}" if scale != 1.0 else "")
            self.plot.plot(lt.rt, lt.intensity * scale, pen=pg.mkPen(QUAL_COLOR, width=2), name=nm)
        if a.expected_rt is not None:
            self.plot.addItem(pg.InfiniteLine(a.expected_rt, angle=90,
                                              pen=pg.mkPen("#888", width=1, style=Qt.DotLine)))
        if r.ls_ref and r.ls_ref.get("Start Time"):
            try:
                for key in ("Start Time", "End Time"):
                    self.plot.addItem(pg.InfiniteLine(float(r.ls_ref[key]), angle=90,
                                                      pen=pg.mkPen("#7b2cbf", width=1, style=Qt.DashLine)))
            except ValueError:
                pass
        self._draw_peak(qt, r.quant, QUANT_COLOR, (31, 111, 180, 70), 1.0)
        if lt is not None:
            pass  # ikincil iyon yalnız doğrulama için çizilir; integrasyon gösterimi yok (alanı aynı pencerede ölçülür)
        self._updating = True
        if r.quant and not r.marked_absent:
            self.quant_region.setRegion((r.quant.start, r.quant.end))
            self.plot.addItem(self.quant_region)
        self._updating = False
        if reset_view:
            c = r.quant.rt if r.quant else (a.expected_rt or float(qt.rt[np.argmax(qt.intensity)]))
            lo, hi = max(qt.rt[0], c - 0.35), min(qt.rt[-1], c + 0.35)
            m = (qt.rt >= lo) & (qt.rt <= hi)
            ymax = float(qt.intensity[m].max()) if m.any() else 1.0
            if lt is not None:
                ml = (lt.rt >= lo) & (lt.rt <= hi)
                if ml.any():
                    ymax = max(ymax, float(lt.intensity[ml].max()) * scale)
            self.plot.setXRange(lo, hi, padding=0.02)
            self.plot.setYRange(0, ymax * 1.1, padding=0)
        self.update_info()

    def _draw_peak(self, trace, pk, color, brush, scale):
        if pk is None or self.cur.marked_absent:
            return
        m = (trace.rt > pk.start) & (trace.rt < pk.end)
        xx = np.r_[pk.start, trace.rt[m], pk.end]
        yy = np.r_[np.interp(pk.start, trace.rt, trace.intensity), trace.intensity[m],
                   np.interp(pk.end, trace.rt, trace.intensity)]
        base = np.interp(xx, [pk.start, pk.end], [pk.base_start, pk.base_end])
        c1 = pg.PlotDataItem(xx, yy * scale, pen=None)
        c2 = pg.PlotDataItem(xx, base * scale, pen=pg.mkPen(color, width=1))
        self.plot.addItem(c1)
        self.plot.addItem(c2)
        self.plot.addItem(pg.FillBetweenItem(c1, c2, brush=pg.mkBrush(*brush)))

    def update_info(self):
        r = self.cur
        if r is None:
            return

        def line(name, color, p):
            if p is None or r.marked_absent:
                return f"<b style='color:{color}'>{name}:</b> pik yok"
            return (f"<b style='color:{color}'>{name}:</b> RT {p.rt:.3f} | {p.start:.3f}–{p.end:.3f} dk | "
                    f"alan {fmt_int(p.area)} | yükseklik {fmt_int(p.height)} | S/N {fmt(p.sn, 0)} | "
                    f"FWHM {fmt(p.width_min)} | USP T {fmt(p.tailing, 2)} | baz: {p.baseline_mode} | {p.mode}")
        parts = [line("Quant", QUANT_COLOR, r.quant)]
        if r.qual_trace is not None:
            parts.append(line("Qual (doğrulama, ana iyon penceresinde)", QUAL_COLOR, r.qual))
            j = r.ion
            if j and j.reference is not None and j.low is not None:
                exp = (f" — referans %{j.reference:.1f} (n={r.ion_ref.n if r.ion_ref else 0}), aralık "
                       f"%{j.low:.1f}–%{j.high:.1f}, sapma {j.deviation:+.0f}% → <b>{j.decision}</b>")
            elif j and j.reference is not None:
                exp = f" — referans %{j.reference:.1f} → <b>NA</b>"
            else:
                exp = " — referans yok (seride geçerli kalibratör yok) → <b>NA</b>"
            parts.append(f"<b>İyon oranı ({r.ratio_basis}):</b> {fmt(None if r.marked_absent else r.ratio, 1)} %{exp}"
                         f" | yükseklik oranı (kontrol) %{fmt(None if r.marked_absent else r.height_ratio, 1)}")
        if r.ls_ref:
            ls = r.ls_ref
            parts.append(f"<b style='color:#7b2cbf'>LabSolutions:</b> RT {ls.get('R. Time')} | "
                         f"{ls.get('Start Time')}–{ls.get('End Time')} | alan {ls.get('Area')} | {ls.get('Mode')}")
        fl = [f"<span style='color:{'#b00020' if f.level == 'hata' else '#8a5a00' if f.level == 'uyarı' else '#555'}'>"
              f"• {f.message}</span>" for f in r.flags]
        parts.append(f"<b>Durum:</b> {r.status}  " + " ".join(fl))
        if r.analyte.notes:
            parts.append(f"<i>Metot notu: {r.analyte.notes}</i>")
        self.info.setText("<br>".join(parts))

    # -------------------------------------------------------- etkileşimler
    def _after_edit(self, redraw=True):
        if self.cur_sample:
            refresh_batch(self.samples, self.settings)
            if self.cur and (self.cur.analyte.is_istd or self.cur_sample.sample_type == "cal"):
                self.fill_table()
        self._refresh_current_row()
        if redraw:
            self.redraw()
        else:
            self.update_info()

    def quant_dragged(self):
        if self._updating or self.cur is None:
            return
        s, e = self.quant_region.getRegion()
        set_quant_bounds(self.cur, s, e, self.settings)   # qualifier'lara da aynı pencere uygulanır
        self._redraw_keep_view()

    def _redraw_keep_view(self):
        vr = self.plot.viewRange()
        self._after_edit()
        self.plot.setXRange(*vr[0], padding=0)
        self.plot.setYRange(*vr[1], padding=0)

    def auto_current(self):
        if self.cur:
            reintegrate_auto(self.cur, self.settings)
            self._after_edit()

    def mark_absent(self):
        if self.cur:
            self.cur.marked_absent = not self.cur.marked_absent
            self._after_edit()

    def approve_next(self):
        if self.cur is None or self.tabs.currentIndex() != 0:
            return
        self.cur.reviewed = True
        self._refresh_current_row()
        row = self.table.currentRow()
        if self.only_review.isChecked():
            self.fill_table()
            self.table.selectRow(min(row, self.table.rowCount() - 1))
        elif row + 1 < self.table.rowCount():
            self.table.selectRow(row + 1)
        else:
            self.update_info()
        self.fill_matrix()

    def reintegrate_all(self):
        if not self.samples:
            return
        if QMessageBox.question(self, "Yeniden entegre et",
                                "Tüm numunelerde otomatik entegrasyon yeniden yapılacak; manuel düzeltmeler "
                                "ve onaylar silinecek. Devam edilsin mi?") != QMessageBox.Yes:
            return
        self.samples = [self._reevaluate(sr) for sr in self.samples]
        refresh_batch(self.samples, self.settings)
        self.cur = None
        self.refresh_all()

    def edit_settings(self):
        dlg = SettingsDialog(self.settings, self)
        if dlg.exec() == QDialog.Accepted:
            self.settings = dlg.values()
            for sr in self.samples:
                for r in sr.results:
                    update_flags(r, self.settings)
            refresh_batch(self.samples, self.settings)
            self.refresh_all()
            self.statusBar().showMessage("Ayarlar uygulandı; uyarılar güncellendi. Pik arama ayarlarının "
                                         "etkisi için 'Tümünü yeniden entegre et'.", 8000)

    def export(self):
        if not self.samples:
            return
        path, flt = QFileDialog.getSaveFileName(self, "Sonuçları kaydet", "LCMS_sonuclar.xlsx",
                                                "Excel (*.xlsx);;CSV (*.csv)")
        if not path:
            return
        try:
            if path.lower().endswith(".csv"):
                export_csv(self.samples, path)
            else:
                export_excel(self.samples, self.method, self.settings, path)
            self.statusBar().showMessage(f"Kaydedildi: {path}", 8000)
        except Exception as exc:
            QMessageBox.critical(self, "Kaydedilemedi", str(exc))


def main(argv=None):
    app = QApplication(sys.argv if argv is None else argv)
    w = MainWindow()
    w.show()
    files = [a for a in (sys.argv[1:] if argv is None else argv[1:]) if a.lower().endswith(".txt")]
    if files:
        w.load_files(files)
    sys.exit(app.exec())
