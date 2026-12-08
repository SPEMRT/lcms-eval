/* LCMS Eval — hesaplama çekirdeği (Python lcms_eval paketinin birebir JavaScript karşılığı).
 * Tarayıcıda global `LCMSCore`, Node'da module.exports olarak kullanılır.
 * Alan: doğrusal baseline + trapez, intensity x saniye (LabSolutions uyumlu).
 */
(function (root) {
  "use strict";

  // ------------------------------------------------------------ yardımcılar
  function parseNumber(text) {
    let s = String(text).trim().replace(/ /g, "").replace(/ /g, "");
    if (!s) throw new Error("boş değer");
    if (s.includes(",") && s.includes(".")) {
      if (s.lastIndexOf(",") > s.lastIndexOf(".")) s = s.replace(/\./g, "").replace(",", ".");
      else s = s.replace(/,/g, "");
    } else if (s.includes(",")) s = s.replace(",", ".");
    if (!/^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/.test(s)) throw new Error("sayı değil: " + text);
    return parseFloat(s);
  }
  const median = (a) => {
    const b = Float64Array.from(a).sort();
    const n = b.length;
    return n % 2 ? b[(n - 1) / 2] : (b[n / 2 - 1] + b[n / 2]) / 2;
  };
  function percentile(a, p) { // numpy 'linear'
    const b = Float64Array.from(a).sort();
    const pos = (b.length - 1) * p / 100, lo = Math.floor(pos), hi = Math.ceil(pos);
    return b[lo] + (b[hi] - b[lo]) * (pos - lo);
  }
  function interp(x, xs, ys) {
    const n = xs.length;
    if (x <= xs[0]) return ys[0];
    if (x >= xs[n - 1]) return ys[n - 1];
    let lo = 0, hi = n - 1;
    while (hi - lo > 1) { const m = (lo + hi) >> 1; if (xs[m] <= x) lo = m; else hi = m; }
    // numpy.interp: tekrar eden x'lerde sağdaki aralık
    if (xs[hi] === xs[lo]) return ys[hi];
    return ys[lo] + (ys[hi] - ys[lo]) * (x - xs[lo]) / (xs[hi] - xs[lo]);
  }
  const fx = (v) => v.toFixed(4);

  // ---------------------------------------------------------------- parser
  const SECTION = /^\s*\[([^\]]+)\]\s*$/;
  const LABEL = /^(\d+)-(\d+)\s*MS\s*\(([A-Za-z]?[+-])\)\s*(?:m\/z\s*)?(.*)$/;
  const TRANSITION = /^(\d+(?:[.,]\d+)?)\s*>\s*(\d+(?:[.,]\d+)?)$/;
  const SIMPLE_NUM = /^-?\d+(?:\.\d+)?$/;   // parseNumber ile aynı sonucu veren sade sayı
  const split = (line) => line.includes("\t") ? line.split("\t").map((p) => p.trim())
    : line.trim().split(/\s{2,}/).map((p) => p.trim());

  function parseLabel(label) {
    const out = { kind: "OTHER", segment: null, event: null, polarity: null, q1: null, q3: null };
    const m = LABEL.exec(label.trim());
    if (!m) { if (label.trim().toUpperCase().endsWith("TIC")) out.kind = "TIC"; return out; }
    out.segment = +m[1]; out.event = +m[2]; out.polarity = m[3];
    const rest = m[4].trim(), t = TRANSITION.exec(rest);
    if (t) { out.kind = "MRM"; out.q1 = parseNumber(t[1]); out.q3 = parseNumber(t[2]); }
    else if (rest.toUpperCase() === "TIC" || rest.toUpperCase().endsWith(" TIC")) out.kind = "TIC";
    else if (rest.toUpperCase().startsWith("MIC")) out.kind = "MIC";
    return out;
  }

  function parseChromatogram(lines, start, warnings) {
    const meta = {}; const rt = [], inten = []; let inData = false, bad = 0;
    for (const line of lines) {
      if (inData) {
        // hızlı yol (100+ dosyada okuma süresinin çoğu burada): "4.1234<TAB>5678<TAB>..." gibi sade satırlar
        const t1 = line.indexOf("\t"), t2 = t1 < 0 ? -1 : line.indexOf("\t", t1 + 1);
        if (t1 > 0) {
          const a = line.slice(0, t1), b = t2 < 0 ? line.slice(t1 + 1) : line.slice(t1 + 1, t2);
          if (SIMPLE_NUM.test(a) && SIMPLE_NUM.test(b)) { rt.push(+a); inten.push(+b); continue; }
        }
      }
      if (!line.trim()) continue;
      const parts = split(line);
      const head = parts[0].toLowerCase().replace(/ /g, "");
      if (head.startsWith("r.time")) { inData = true; continue; }
      if (!inData) { meta[parts[0]] = parts.length > 1 ? parts[1] : ""; continue; }
      try { const r = parseNumber(parts[0]), y = parseNumber(parts[1]); rt.push(r); inten.push(y); }
      catch (e) { bad++; }
    }
    const label = (meta["m/z"] || "").trim();
    if (!label) { warnings.push(`Satır ${start}: kromatogram bloğunda 'm/z' etiketi yok, atlandı.`); return null; }
    if (!rt.length) { warnings.push(`Satır ${start}: '${label}' bloğunda veri noktası yok, atlandı.`); return null; }
    if (bad) warnings.push(`Satır ${start}: '${label}' bloğunda ${bad} satır okunamadı.`);
    const num = (k) => { try { return parseNumber(meta[k] || ""); } catch (e) { return null; } };
    const declared = num("# of Points");
    if (declared !== null && Math.round(declared) !== rt.length)
      warnings.push(`Satır ${start}: '${label}' bildirilen nokta sayısı ${Math.round(declared)}, okunan ${rt.length}.`);
    let sorted = true;
    for (let i = 1; i < rt.length; i++) if (rt[i] < rt[i - 1]) { sorted = false; break; }
    let order = rt.map((_, i) => i);
    if (!sorted) {
      warnings.push(`Satır ${start}: '${label}' RT değerleri sıralı değildi, sıralandı.`);
      order.sort((a, b) => rt[a] - rt[b] || a - b);
    }
    const info = parseLabel(label);
    return Object.assign({
      label, rt: Float64Array.from(order, (i) => rt[i]), intensity: Float64Array.from(order, (i) => inten[i]),
      declaredPoints: declared !== null ? Math.round(declared) : null,
      startMin: num("Start Time(min)"), endMin: num("End Time(min)"), sourceLine: start,
    }, info);
  }

  function parseQuant(lines) {
    let header = null; const rows = [];
    for (const line of lines) {
      const parts = line.split("\t");
      if (parts[0].trim() === "ID#") { header = parts.map((p) => p.trim()); continue; }
      if (header && /^\d+$/.test(parts[0].trim())) {
        const r = {}; header.forEach((h, i) => { r[h] = (parts[i] || "").trim(); }); rows.push(r);
      }
    }
    return rows;
  }

  function readLabSolutions(text, fileName) {
    if (text.charCodeAt(0) === 0xfeff) text = text.slice(1);
    const res = { fileName, header: {}, sampleInfo: {}, traces: [], quantResults: [], warnings: [] };
    const sections = []; let cur = null;
    text.split(/\r\n|\n|\r/).forEach((line, i) => {
      const m = SECTION.exec(line);
      if (m) { cur = [m[1].trim(), i + 1, []]; sections.push(cur); }
      else if (cur) cur[2].push(line);
    });
    if (!sections.length) res.warnings.push("Dosyada LabSolutions bölüm başlığı ([...]) bulunamadı.");
    for (const [name, start, lines] of sections) {
      try {
        if (name === "MS Chromatogram") {
          const tr = parseChromatogram(lines, start, res.warnings); if (tr) res.traces.push(tr);
        } else if (name === "Header" || name === "Sample Information") {
          const target = name === "Header" ? res.header : res.sampleInfo;
          for (const line of lines) {
            const p = line.split("\t");
            if (p[0].trim()) target[p[0].trim()] = p.length > 1 ? p[1].trim() : "";
          }
        } else if (name === "MS Quantitative Results") res.quantResults = parseQuant(lines);
      } catch (e) { res.warnings.push(`Satır ${start}: [${name}] bölümü okunamadı: ${e.message}`); }
    }
    if (!res.traces.some((t) => t.kind === "MRM"))
      res.warnings.push("Dosyada MRM geçişi bulunamadı. LabSolutions ASCII dönüşümünde 'MS Chromatogram (MC)' seçeneğinin işaretli olduğundan emin olun.");
    const sn = (res.sampleInfo["Sample Name"] || "").trim();
    const df = (res.header["Data File Name"] || "").trim();
    res.sampleName = sn || (df ? df.split(/[\\/]/).pop().replace(/\.[^.]*$/, "") : fileName.replace(/\.[^.]*$/, ""));
    return res;
  }

  const findMrm = (file, q1, q3, tol = 0.005) => file.traces.filter((t) => t.kind === "MRM" &&
    Math.abs(t.q1 - q1) <= tol && Math.abs(t.q3 - q3) <= tol);
  const transitionOf = (t) => t.q1 === null ? t.label : `${fx(t.q1)}>${fx(t.q3)}`;

  // ------------------------------------------------------------ entegrasyon
  // Tek pencere (tek_pencere_entegrasyon_spesifikasyonu.md) — Python lcms_eval/integration.py ile aynı
  const SG = { 5: [-3, 12, 17, 12, -3].map((v) => v / 35), 7: [-2, 3, 6, 7, 6, 3, -2].map((v) => v / 21) };
  const INT_DEFAULTS = { search_window_min: 0.20, apex_mode: "highest", smoothing_points: 5, boundary_pct: 5.0, baseline_region_min: 0.5,
    valley_rise_noise: 2.0, tail_slope_pct: 8.0, tail_level_pct: 40.0, baseline_mode: "linear", baseline_avg_points: 3, clip_negative: true };
  const LS_COMPAT = Object.assign({}, INT_DEFAULTS, { baseline_avg_points: 1, clip_negative: false });
  function smooth(y, points) {
    const k = SG[points | 0], out = Float64Array.from(y);
    if (!k || y.length < k.length) return out;
    const h = (k.length - 1) / 2;
    for (let i = h; i < y.length - h; i++) { let v = 0; for (let m = 0; m < k.length; m++) v += k[m] * y[i + m - h]; out[i] = v; }
    return out;
  }
  function robustSigma(y) {
    if (y.length < 4) return 0;
    const d = new Float64Array(y.length - 1);
    for (let i = 1; i < y.length; i++) d[i - 1] = y[i] - y[i - 1];
    const md = median(d);
    return 1.4826 * median(d.map((v) => Math.abs(v - md))) / Math.SQRT2;
  }
  const estimateNoise = (y) => Math.max(robustSigma(y), 1);
  function noiseOutside(rt, y, start, end, margin = 0.5) {
    const sel = [];
    for (let i = 0; i < rt.length; i++) if ((rt[i] >= start - margin && rt[i] < start) || (rt[i] > end && rt[i] <= end + margin)) sel.push(y[i]);
    return Math.max(sel.length >= 6 ? robustSigma(sel) : robustSigma(y), 1);
  }
  function medianDt(rt) {
    const d = []; for (let i = 1; i < rt.length; i++) if (rt[i] - rt[i - 1] > 0) d.push(rt[i] - rt[i - 1]);
    return d.length ? median(d) : 0;
  }
  function endpoint(rt, y, x, n) {
    if (n <= 1) return interp(x, rt, y);
    const dt = medianDt(rt), k = Math.floor(n / 2); let s = 0;
    for (let i = -k; i <= k; i++) s += interp(x + i * dt, rt, y);
    return s / (2 * k + 1);
  }
  function cross(xx, c, i, level, dir) {
    let j = i;
    while (j > 0 && j < c.length - 1 && c[j] > level) j += dir;
    if (c[j] > level) return null;
    const k = j - dir;
    if (c[k] === c[j]) return xx[j];
    return xx[j] + (level - c[j]) * (xx[k] - xx[j]) / (c[k] - c[j]);
  }
  function widthAt(xx, c, i, frac) {
    if (c[i] <= 0) return null;
    const l = cross(xx, c, i, c[i] * frac, -1), r = cross(xx, c, i, c[i] * frac, 1);
    return l === null || r === null ? null : r - l;
  }
  function uspTailing(xx, c, i) {
    if (c[i] <= 0) return null;
    const l = cross(xx, c, i, c[i] * 0.05, -1), r = cross(xx, c, i, c[i] * 0.05, 1);
    if (l === null || r === null) return null;
    const a = xx[i] - l, b = r - xx[i];
    return a <= 0 ? null : (a + b) / (2 * a);
  }
  const argmax = (a) => { let k = 0; for (let i = 1; i < a.length; i++) if (a[i] > a[k]) k = i; return k; };
  const argmin = (a) => { let k = 0; for (let i = 1; i < a.length; i++) if (a[i] < a[k]) k = i; return k; };
  function shoulder(rt, corr, inner, height, noise) {
    if (inner.length < 7 || height <= 0 || height < 20 * noise) return null;
    const s = inner.map((i) => corr[i]), k = argmax(s), tol = Math.max(3 * noise, 0.03 * height);
    for (const side of [1, -1]) {
      const seq = side > 0 ? s.slice(k) : s.slice(0, k + 1).reverse();
      const idx = side > 0 ? inner.slice(k) : inner.slice(0, k + 1).reverse();
      if (seq.length < 5) continue;
      let rmin = Infinity, jj = -1;
      for (let i = 0; i < seq.length; i++) { rmin = Math.min(rmin, seq[i]); if (seq[i] - rmin > tol && seq[i] > 0.10 * height) { jj = i; break; } }
      if (jj >= 0) {
        const m = argmin(seq.slice(0, jj + 1));
        const a = rt[idx[m]], b = rt[idx[Math.min(jj + 2, idx.length - 1)]];
        return [Math.min(a, b), Math.max(a, b)];
      }
      const d = []; for (let i = 0; i < seq.length - 1; i++) d.push(seq[i] - seq[i + 1]);
      if (d.length < 4) continue;
      const dmax = Math.max(...d); if (dmax <= 0) continue;
      for (let i = 1; i < d.length - 1; i++) {
        if (!(d[i] <= d[i - 1] && d[i] <= d[i + 1] && seq[i] > 0.15 * height)) continue;
        const before = Math.max(...d.slice(0, i)), later = Math.max(...d.slice(i + 1));
        if (before - d[i] > Math.max(0.03 * dmax, noise) && later - d[i] > Math.max(0.12 * dmax, 4 * noise)) {
          const e = i + 1 + argmax(d.slice(i + 1));
          const a = rt[idx[i]], b = rt[idx[e]];
          return [Math.min(a, b), Math.max(a, b)];
        }
      }
    }
    return null;
  }
  function integrateWindow(rt, y, start, end, p = INT_DEFAULTS, mode = "Manuel", noise = null) {
    if (end < start) [start, end] = [end, start];
    start = Math.max(start, rt[0]); end = Math.min(end, rt[rt.length - 1]);
    let bs, be;
    if (p.baseline_mode === "zero") { bs = 0; be = 0; }
    else { const n = Math.max(1, p.baseline_avg_points | 0); bs = endpoint(rt, y, start, n); be = endpoint(rt, y, end, n); }
    const base0 = { start, end, rt: start, area: 0, height: 0, baseStart: bs, baseEnd: be, sn: null, widthMin: null, tailing: null,
      shoulder: null, edge: "", mode, baselineMode: p.baseline_mode, secondPeakRatio: null };
    if (end - start <= 0) return base0;
    const xx = [start], yy = [interp(start, rt, y)], inner = [];
    for (let i = 0; i < rt.length; i++) if (rt[i] > start && rt[i] < end) { xx.push(rt[i]); yy.push(y[i]); inner.push(i); }
    xx.push(end); yy.push(interp(end, rt, y));
    let c = yy.map((v, i) => v - (bs + (be - bs) * (xx[i] - start) / (end - start)));
    if (p.clip_negative) c = c.map((v) => Math.max(v, 0));
    let area = 0;
    for (let i = 1; i < xx.length; i++) area += (xx[i] * 60 - xx[i - 1] * 60) * (c[i] + c[i - 1]) / 2;
    const im = argmax(c);
    let height = c[im];
    if (Math.abs(area) < 1e-9) area = 0;          // kayan nokta artığı
    if (Math.abs(height) < 1e-9) height = 0;
    if (noise === null) noise = noiseOutside(rt, y, start, end);
    const ys = smooth(y, p.smoothing_points);
    const corr = Array.from(ys, (v, i) => v - (bs + (be - bs) * (rt[i] - start) / (end - start)));
    return Object.assign(base0, { rt: xx[im], area, height, sn: noise > 0 ? height / noise : null,
      widthMin: widthAt(xx, c, im, 0.5), tailing: uspTailing(xx, c, im), shoulder: shoulder(rt, corr, inner, height, noise) });
  }
  // Pikin iki yanında gerçek zemin: çekirdek (apeks ± 2×FWHM) dışında medyan; o taraftaki sinyalin alt çeyreğiyle sınırlı
  function localBaseline(rt, ys, apex, floor, amp, regionMin = 0.5) {
    const half = floor + 0.5 * amp;
    let hl = apex; while (hl > 0 && ys[hl] >= half) hl--;
    let hr = apex; while (hr < ys.length - 1 && ys[hr] >= half) hr++;
    const fwhm = Math.max(rt[hr] - rt[hl], 1e-6), out = {};
    for (const d of [-1, 1]) {
      const core = [], side = [];
      for (let i = 0; i < rt.length; i++) {
        if (d < 0) { if (rt[i] >= rt[apex] - regionMin && rt[i] <= rt[apex] - 2 * fwhm) core.push(ys[i]); if (rt[i] >= rt[apex] - regionMin && rt[i] <= rt[apex]) side.push(ys[i]); }
        else { if (rt[i] <= rt[apex] + regionMin && rt[i] >= rt[apex] + 2 * fwhm) core.push(ys[i]); if (rt[i] <= rt[apex] + regionMin && rt[i] >= rt[apex]) side.push(ys[i]); }
      }
      let b = core.length >= 5 ? median(core) : floor;
      if (side.length >= 5) b = Math.min(b, percentile(side, 25));
      out[d] = b < ys[apex] ? b : floor;
    }
    return out;
  }
  function findQuantWindow(rt, y, center, p = INT_DEFAULTS) {
    const n = rt.length; if (n < 5) return null;
    const ys = smooth(y, p.smoothing_points), noise = estimateNoise(y);
    const win = []; for (let i = 0; i < n; i++) if (Math.abs(rt[i] - center) <= p.search_window_min) win.push(i);
    if (win.length < 3) return null;
    const w0 = win[0], w1 = win[win.length - 1];
    const locmax = win.filter((i) => i > w0 && i < w1 && ys[i] >= ys[i - 1] && ys[i] >= ys[i + 1]);
    if (!locmax.length) return null;
    let apex = locmax[0];
    if (p.apex_mode === "nearest") {
      for (const i of locmax) { const d = Math.abs(rt[i] - center), d0 = Math.abs(rt[apex] - center); if (d < d0 || (d === d0 && ys[i] > ys[apex])) apex = i; }
    } else for (const i of locmax) if (ys[i] > ys[apex]) apex = i;
    let floor = Infinity; for (const i of win) floor = Math.min(floor, ys[i]);
    const amp = ys[apex] - floor; if (amp <= 0) return null;
    const sb = localBaseline(rt, ys, apex, floor, amp, p.baseline_region_min || 0.5);
    const thr = { "-1": sb[-1] + p.boundary_pct / 100 * (ys[apex] - sb[-1]), "1": sb[1] + p.boundary_pct / 100 * (ys[apex] - sb[1]) };
    const rise = p.valley_rise_noise * noise;
    function walk(dir) {
      let iMin = apex, j = apex, dmax = 0;
      const b = sb[dir], top = ys[apex] - b;
      for (;;) {
        j += dir;
        if (j < w0 || j > w1) return [j - dir, true];
        if (ys[j] < thr[dir]) return [j, false];
        // kuyruk / omuz: ana pikin dik düşüşü bitti (Python find_quant_window ile aynı)
        const d = ys[j - dir] - ys[j];
        dmax = Math.max(dmax, d);
        if (p.tail_slope_pct > 0 && dmax > 0 && ys[j] - b < p.tail_level_pct / 100 * top) {
          const lim = p.tail_slope_pct / 100 * dmax, k = j + dir;
          if (d < lim && k >= w0 && k <= w1 && ys[j] - ys[k] < lim) return [j, false];
        }
        if (ys[j] < ys[iMin]) iMin = j;
        else if (ys[j] > ys[iMin] + rise) return [iMin, false];
      }
    }
    const [left, le] = walk(-1), [right, re] = walk(1);
    const edge = [["başlangıç", le], ["bitiş", re]].filter(([, f]) => f).map(([x]) => x).join(" ve ");
    const others = locmax.filter((i) => rt[i] < rt[left] || rt[i] > rt[right]).map((i) => ys[i] - floor);
    return { start: rt[left], end: rt[right], apexRt: rt[apex], edge, secondPeakRatio: others.length ? Math.max(...others) / amp : null };
  }
  function integrateQuantifier(rt, y, center, p = INT_DEFAULTS) {
    const w = findQuantWindow(rt, y, center, p); if (!w) return null;
    const pk = integrateWindow(rt, y, w.start, w.end, p, "Otomatik");
    pk.edge = w.edge; pk.secondPeakRatio = w.secondPeakRatio;
    return pk;
  }
  // eski API (LabSolutions uyumlu)
  const integrate = (rt, y, start, end, mode = "Manuel", noise = null) => integrateWindow(rt, y, start, end, LS_COMPAT, mode, noise);

  // ----------------------------------------------------------------- metot
  const METHOD_COLUMNS = ["id", "analyte", "type", "quant_q1", "quant_q3", "qual_q1", "qual_q3",
    "expected_rt_min", "rt_tolerance_min", "internal_standard", "expected_ion_ratio_pct",
    "ion_ratio_tolerance_pct", "notes", "ion_ratio_reference_mode", "ion_ratio_basis", "ion_ratio_tolerance_mode",
    "exclude_cal_levels", "search_window_min", "boundary_pct", "smoothing_points", "baseline_mode",
    "ls_curve", "ls_curve_a2", "ls_curve_a1", "ls_curve_a0", "conc_factor"];

  function parseCsv(text, delim) {
    const rows = []; let row = [], f = "", q = false;
    for (let i = 0; i < text.length; i++) {
      const ch = text[i];
      if (q) {
        if (ch === '"') { if (text[i + 1] === '"') { f += '"'; i++; } else q = false; }
        else f += ch;
      } else if (ch === '"') q = true;
      else if (ch === delim) { row.push(f); f = ""; }
      else if (ch === "\n" || ch === "\r") {
        if (ch === "\r" && text[i + 1] === "\n") i++;
        row.push(f); rows.push(row); row = []; f = "";
      } else f += ch;
    }
    if (f || row.length) { row.push(f); rows.push(row); }
    return rows.filter((r) => r.some((c) => c.trim()));
  }
  const opt = (v) => { v = (v || "").trim(); if (!v) return null; try { return parseNumber(v); } catch (e) { return null; } };

  function loadMethod(text, name = "metot.csv") {
    if (text.charCodeAt(0) === 0xfeff) text = text.slice(1);
    const sample = text.slice(0, 2000);
    const delim = (sample.split(";").length > sample.split(",").length) ? ";" : ",";
    const rows = parseCsv(text, delim);
    const m = { name, analytes: [], warnings: [] };
    if (!rows.length) { m.warnings.push("Metot dosyası boş."); return m; }
    const hdr = rows[0].map((h) => h.trim());
    rows.slice(1).forEach((cells, k) => {
      const r = {}; hdr.forEach((h, i) => { r[h] = (cells[i] || ""); });
      const nm = (r.analyte || "").trim(); if (!nm) return;
      const q1 = opt(r.quant_q1), q3 = opt(r.quant_q3);
      if (q1 === null || q3 === null) { m.warnings.push(`Satır ${k + 2}: '${nm}' için quantifier Q1/Q3 eksik, atlandı.`); return; }
      m.analytes.push({
        id: (r.id || "").trim() || String(m.analytes.length + 1), name: nm, type: (r.type || "Target").trim() || "Target",
        quantQ1: q1, quantQ3: q3, qualQ1: opt(r.qual_q1), qualQ3: opt(r.qual_q3),
        expectedRt: opt(r.expected_rt_min), rtTol: opt(r.rt_tolerance_min), istd: (r.internal_standard || "").trim(),
        expectedRatio: opt(r.expected_ion_ratio_pct), ratioTol: opt(r.ion_ratio_tolerance_pct), notes: (r.notes || "").trim(),
        ratioRefMode: (r.ion_ratio_reference_mode || "").trim().toLowerCase(), ratioBasis: (r.ion_ratio_basis || "").trim().toLowerCase(),
        ratioTolMode: (r.ion_ratio_tolerance_mode || "").trim().toLowerCase(),
        excludeCalLevels: (r.exclude_cal_levels || "").split("|").map((x) => x.trim()).filter(Boolean),
        searchWindowMin: opt(r.search_window_min), boundaryPct: opt(r.boundary_pct),
        smoothingPoints: opt(r.smoothing_points) === null ? null : opt(r.smoothing_points) | 0,
        baselineMode: (r.baseline_mode || "").trim().toLowerCase(),
        lsCurve: (r.ls_curve || "").trim(), lsCurveA2: opt(r.ls_curve_a2), lsCurveA1: opt(r.ls_curve_a1), lsCurveA0: opt(r.ls_curve_a0),
        concFactor: opt(r.conc_factor),
      });
    });
    const istds = new Set(m.analytes.filter(isIstd).map((a) => a.name));
    m.analytes.forEach((a) => {
      if (a.istd && !isIstd(a) && !istds.has(a.istd)) m.warnings.push(`'${a.name}' için iç standart '${a.istd}' metotta ISTD olarak tanımlı değil.`);
    });
    const names = m.analytes.map((a) => a.name);
    [...new Set(names.filter((x, i) => names.indexOf(x) !== i))].forEach((d) =>
      m.warnings.push(`'${d}' adı metotta birden fazla kez geçiyor; adlar benzersiz olmalı.`));
    return m;
  }
  function methodToCsv(m) {
    const f = (v) => (v === null || v === undefined ? "" : String(+v.toPrecision(10)));
    const esc = (s) => (/[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s);
    const lines = [METHOD_COLUMNS.join(",")];
    for (const a of m.analytes) lines.push([a.id, a.name, a.type, f(a.quantQ1), f(a.quantQ3), f(a.qualQ1), f(a.qualQ3),
      f(a.expectedRt), f(a.rtTol), a.istd, f(a.expectedRatio), f(a.ratioTol), a.notes, a.ratioRefMode || "", a.ratioBasis || "",
      a.ratioTolMode || "", (a.excludeCalLevels || []).join("|"), f(a.searchWindowMin), f(a.boundaryPct),
      a.smoothingPoints === null || a.smoothingPoints === undefined ? "" : String(a.smoothingPoints), a.baselineMode || "",
      a.lsCurve || "", f(a.lsCurveA2), f(a.lsCurveA1), f(a.lsCurveA0), f(a.concFactor)].map((v) => esc(String(v))).join(","));
    return "﻿" + lines.join("\r\n") + "\r\n";
  }
  const isIstd = (a) => a.type.trim().toUpperCase() === "ISTD";
  const concFactor = (a) => (a && a.concFactor ? a.concFactor : 1);   // kalibratör/spike kons. = girilen × katsayı
  // Kalibratörde/spike'ta bu maddenin konsantrasyonu: madde başına girilen değer, yoksa numune kons. × katsayı (Python SampleResult.nominal)
  function nominal(sr, a) {
    const v = sr.concByAnalyte ? sr.concByAnalyte[a.name] : undefined;
    if (v !== undefined && v !== null) return v;
    const base = sr.sampleType === "cal" ? sr.calConc : sr.sampleType === "qc" ? sr.spikeConc : null;
    return base !== null && base !== undefined ? base * concFactor(a) : null;
  }
  const quantLabel = (a) => `${a.quantQ1.toFixed(1)}>${a.quantQ3.toFixed(1)}`;
  const qualLabel = (a) => (a.qualQ1 === null ? "" : `${a.qualQ1.toFixed(1)}>${a.qualQ3.toFixed(1)}`);

  // ------------------------------------------------------------ değerlendirme
  const DEFAULT_SETTINGS = Object.assign({}, INT_DEFAULTS, {
    default_rt_tol_min: 0.10, min_sn_detect: 3, min_sn_quant: 10, max_width_min: 0.30, max_tailing: 2.0,
    max_apex_shift_min: 0.02, ratio_height_diff_pct: 25, second_peak_frac: 0.5, istd_dev_pct: 50, ls_area_dev_pct: 5,
    max_background_ratio: 1.0,
    ratio_tolerance_pct: 30, ratio_tolerance_mode: "fixed", ratio_basis: "area", ratio_reference_mode: "calibrator_mean",
    ratio_rsd_warn_pct: 20, qualifier_rule: "all",
    cal_model: "linear", cal_weighting: "none", cal_accuracy_pct: 15, cal_accuracy_lloq_pct: 20, cal_min_r2: 0.98,
    cal_min_points: 5, conc_unit: "", recovery_min_pct: 70, recovery_max_pct: 120, recovery_subtract_blank: true,
  });
  function integrationParams(a, s) {
    const pick = (k, ak) => (a && a[ak] !== null && a[ak] !== undefined && a[ak] !== "" ? a[ak] : s[k]);
    return { search_window_min: pick("search_window_min", "searchWindowMin"), apex_mode: s.apex_mode,
      smoothing_points: pick("smoothing_points", "smoothingPoints") | 0, boundary_pct: pick("boundary_pct", "boundaryPct"),
      valley_rise_noise: s.valley_rise_noise, tail_slope_pct: s.tail_slope_pct ?? 8.0, tail_level_pct: s.tail_level_pct ?? 40.0, baseline_mode: pick("baseline_mode", "baselineMode"), baseline_region_min: s.baseline_region_min,
      baseline_avg_points: s.baseline_avg_points | 0, clip_negative: !!s.clip_negative };
  }
  const INFO = "bilgi", WARN = "uyarı", ERROR = "hata";

  function ratio(r) {
    if (!r.quant || !r.qual || r.markedAbsent) return null;
    if (r.ratioBasis === "height") return r.qual.height > 0 ? IR.computeRatio(r.quant.height, r.qual.height) : null;
    return r.qual.area > 0 ? IR.computeRatio(r.quant.area, r.qual.area) : null;
  }
  const areaRatio = (r) => (!r.quant || !r.qual || r.markedAbsent || r.qual.area <= 0 ? null : IR.computeRatio(r.quant.area, r.qual.area));
  const heightRatio = (r) => (!r.quant || !r.qual || r.markedAbsent || r.qual.height <= 0 ? null : IR.computeRatio(r.quant.height, r.qual.height));
  const ionDecision = (r) => (r.analyte.qualQ1 === null ? "" : (r.ion ? r.ion.decision : "NA"));
  const response = (r) => (!r.quant || !r.istdArea ? null : r.quant.area / r.istdArea);
  const isManual = (r) => [r.quant, r.qual].some((p) => p && p.mode === "Manuel");
  function status(r) {
    if (r.markedAbsent) return "Pik yok (analist)";
    if (r.flags.some((f) => f.level === ERROR)) return "Pik bulunamadı";
    if (r.flags.some((f) => f.level === WARN)) return r.reviewed ? "Onaylandı (uyarılı)" : "Kontrol et";
    return r.reviewed ? "Onaylandı" : "Uygun";
  }

  function pickTrace(file, q1, q3, expRt) {
    if (q1 === null || q3 === null) return null;
    const hits = findMrm(file, q1, q3);
    if (!hits.length) return null;
    if (expRt === null) return hits[0];
    let inside = hits.filter((t) => t.rt[0] <= expRt && expRt <= t.rt[t.rt.length - 1]);
    if (!inside.length) inside = hits;
    return inside.reduce((best, t) => {
      const d = Math.abs((t.rt[0] + t.rt[t.rt.length - 1]) / 2 - expRt);
      return best === null || d < best[1] ? [t, d] : best;
    }, null)[0];
  }
  function lsRow(file, a) {
    const key = `${fx(a.quantQ1)}>${fx(a.quantQ3)}`;
    const rows = file.quantResults.filter((r) => r["m/z"] === key);
    const named = rows.filter((r) => (r.Name || "").trim() === a.name);
    return (named[0] || rows[0] || null);
  }
  function autoIntegrate(r, s) {
    const a = r.analyte, t = r.quantTrace, p = integrationParams(a, s);
    let center = a.expectedRt;
    if (center === null) center = t.rt[argmax(t.intensity)];
    r.quant = integrateQuantifier(t.rt, t.intensity, center, p);
    r.qual = applyWindow(r, p, "Otomatik");
  }
  function applyWindow(r, p, mode) {
    if (!r.quant || !r.qualTrace) return null;
    const t = r.qualTrace;
    return integrateWindow(t.rt, t.intensity, r.quant.start, r.quant.end, p, mode);
  }
  function evaluateAnalyte(file, a, s) {
    const qt = pickTrace(file, a.quantQ1, a.quantQ3, a.expectedRt);
    const ql = pickTrace(file, a.qualQ1, a.qualQ3, a.expectedRt);
    const r = { analyte: a, quantTrace: qt, qualTrace: ql, quant: null, qual: null, flags: [],
      reviewed: false, markedAbsent: false, lsRef: lsRow(file, a), istdArea: null, ratioBasis: "area", ion: null, ionRef: null,
      conc: null, curve: null, calAccuracy: null, calExcluded: false, recovery: null };
    if (qt) autoIntegrate(r, s);
    updateFlags(r, s);
    return r;
  }
  // Manuel sınır: quantifier ve qualifier'lara aynı pencere
  function setQuantBounds(r, start, end, s) {
    const t = r.quantTrace, p = integrationParams(r.analyte, s);
    r.quant = integrateWindow(t.rt, t.intensity, start, end, p, "Manuel");
    r.qual = applyWindow(r, p, "Manuel");
    r.reviewed = false; updateFlags(r, s);
  }
  function reintegrateAuto(r, s) {
    if (!r.quantTrace) return;
    autoIntegrate(r, s); r.reviewed = false; r.markedAbsent = false;
    updateFlags(r, s);
  }

  function updateFlags(r, s) {
    const a = r.analyte, q = r.quant, ql = r.qual, F = (r.flags = []);
    const add = (level, code, message) => F.push({ level, code, message });
    if (!r.quantTrace) { add(ERROR, "NO_TRACE", `Quant geçişi ${quantLabel(a)} dosyada yok.`); return; }
    if (!q || (q.sn !== null && q.sn < s.min_sn_detect) || q.area <= 0) {
      add(ERROR, "QUANT_NOT_FOUND", `Quant piki tespit sınırının altında (S/N < ${s.min_sn_detect}).`); return;
    }
    const tol = a.rtTol !== null ? a.rtTol : s.default_rt_tol_min;
    if (a.expectedRt !== null && Math.abs(q.rt - a.expectedRt) > tol)
      add(WARN, "RT_SHIFT", `RT sapması ${sgn(q.rt - a.expectedRt, 3)} dk (tolerans ±${tol}).`);
    if (q.sn !== null && q.sn < s.min_sn_quant) add(WARN, "LOW_SN", `LOQ altında: S/N ${q.sn.toFixed(1)} (< ${s.min_sn_quant}).`);
    if (q.widthMin !== null && q.widthMin > s.max_width_min) add(WARN, "WIDE", `Geniş pik: FWHM ${q.widthMin.toFixed(3)} dk.`);
    if (q.tailing !== null && q.tailing > s.max_tailing) add(WARN, "TAILING", `Kuyruklanma: USP T = ${q.tailing.toFixed(2)} (> ${s.max_tailing}).`);
    if (q.shoulder) add(WARN, "SHOULDER", `Omuz olası: ${q.shoulder[0].toFixed(3)}–${q.shoulder[1].toFixed(3)} dk.`);
    if (q.edge) add(WARN, "WINDOW_EDGE", `Pik penceresi kesilmiş olabilir: ${q.edge} arama penceresinin kenarında.`);
    if (q.secondPeakRatio !== null && q.secondPeakRatio >= s.second_peak_frac)
      add(WARN, "SECOND_PEAK", `Arama penceresinde ikinci pik (%${Math.round(100 * q.secondPeakRatio)}): olası interferans/izomer.`);
    backgroundFlag(add, "Quant", q, s);
    if (a.qualQ1 !== null) {
      if (!r.qualTrace) add(WARN, "NO_QUAL_TRACE", `Qual geçişi ${qualLabel(a)} dosyada yok.`);
      else if (!ql || ql.area <= 0 || (ql.sn !== null && ql.sn < s.min_sn_detect)) add(WARN, "QUAL_NOT_FOUND", "Qual piki quant penceresinde tespit sınırının altında.");
      else {
        backgroundFlag(add, "Qual", ql, s);
        if (Math.abs(ql.rt - q.rt) > s.max_apex_shift_min) add(WARN, "APEX_SHIFT", `Qual apeksi quant apeksinden ${sgn(ql.rt - q.rt, 3)} dk farklı (> ${s.max_apex_shift_min}).`);
        const ar = areaRatio(r), hr = heightRatio(r);
        if (ar !== null && hr !== null && ar + hr > 0) {
          const diff = 100 * Math.abs(ar - hr) / ((ar + hr) / 2);
          if (diff > s.ratio_height_diff_pct) add(WARN, "RATIO_HEIGHT_DIFF", `Olası girişim/omuz: alan oranı %${ar.toFixed(1)}, yükseklik oranı %${hr.toFixed(1)} (göreli fark %${Math.round(diff)} > %${s.ratio_height_diff_pct}).`);
        }
      }
    }
    if (r.lsRef) compareLs(r, s, add);
  }
  const sgn = (v, d) => (v >= 0 ? "+" : "") + v.toFixed(d);

  function backgroundFlag(add, name, p, s) {
    if (!p || p.height <= 0) return;
    const bg = (p.baseStart + p.baseEnd) / 2;
    if (bg / p.height > s.max_background_ratio)
      add(WARN, "HIGH_BACKGROUND", `${name} pikinde yüksek arka plan: baseline pik yüksekliğinin ${(bg / p.height).toFixed(1)} katı; alan ve iyon oranı integrasyon sınırlarına duyarlı.`);
  }
  function compareLs(r, s, add) {
    const ls = r.lsRef; const lsA = parseFloat(ls.Area), st = parseFloat(ls["Start Time"]), en = parseFloat(ls["End Time"]);
    if (!isFinite(lsA) || !isFinite(st) || !isFinite(en)) return;
    const t = r.quantTrace, same = integrate(t.rt, t.intensity, st, en, "LS sınırları");
    r.lsSameBoundsArea = same.area;
    if (lsA > 0) {
      const dev = 100 * (same.area - lsA) / lsA;
      if (Math.abs(dev) > s.ls_area_dev_pct) add(WARN, "LS_AREA", `LabSolutions sınırlarıyla alan farkı ${sgn(dev, 1)}%.`);
    }
    if (Math.abs(r.quant.start - st) > 0.02 || Math.abs(r.quant.end - en) > 0.02)
      add(INFO, "LS_BOUNDS", `Sınırlar LabSolutions'tan farklı (LS ${st.toFixed(3)}–${en.toFixed(3)}).`);
  }

  function linkIstd(sr) {
    for (const r of sr.results) {
      r.istdArea = null; r.istdResult = null;
      r.flags = r.flags.filter((f) => f.code !== "ISTD_MISSING");
      if (!r.analyte.istd || isIstd(r.analyte)) continue;
      const ir = sr.results.find((x) => x.analyte.name === r.analyte.istd) || null;
      r.istdResult = ir;
      if (ir && ir.quant && !ir.markedAbsent && ir.quant.area > 0 && !ir.flags.some((f) => f.level === ERROR)) r.istdArea = ir.quant.area;
      else if (r.quant && !r.markedAbsent && !r.flags.some((f) => f.level === ERROR))
        r.flags.push({ level: WARN, code: "ISTD_MISSING", message: ir ? `İç standart (${r.analyte.istd}) piki yok; Alan/ISTD hesaplanamadı.` : `İç standart '${r.analyte.istd}' metotta bulunamadı.` });
    }
  }
  function evaluateSample(file, method, s) {
    const sr = { file, results: method.analytes.map((a) => evaluateAnalyte(file, a, s)),
      sampleType: lsAwareType(file), calLevel: guessLevel(file.sampleName), calConc: null, dilution: 1, spikeConc: null, concByAnalyte: {} };
    if (sr.sampleType === "cal" && sr.calLevel) { const mm = /^\s*(\d+(?:[.,]\d+)?)/.exec(sr.calLevel); sr.calConc = mm ? parseFloat(mm[1].replace(",", ".")) : null; }
    if (sr.sampleType === "qc" && sr.calLevel) { const mm = /^\s*(\d+(?:[.,]\d+)?)/.exec(sr.calLevel); sr.spikeConc = mm ? parseFloat(mm[1].replace(",", ".")) : null; }
    linkIstd(sr);
    return sr;
  }
  function batchIstdCheck(samples, s) {
    if (samples.length < 3) return;
    const names = new Set();
    samples.forEach((sr) => sr.results.forEach((r) => { if (isIstd(r.analyte)) names.add(r.analyte.name); }));
    for (const name of names) {
      const rs = samples.map((sr) => sr.results.find((r) => r.analyte.name === name));
      const areas = rs.filter((r) => r && r.quant && r.quant.area > 0).map((r) => r.quant.area);
      if (areas.length < 3) continue;
      const med = median(areas);
      for (const r of rs) {
        if (!r || !r.quant) continue;
        r.flags = r.flags.filter((f) => f.code !== "ISTD_DEV");
        const dev = 100 * (r.quant.area - med) / med;
        if (Math.abs(dev) > s.istd_dev_pct) r.flags.push({ level: WARN, code: "ISTD_DEV", message: `ISTD alanı seri medyanından ${sgn(dev, 0)}% sapmış.` });
      }
    }
  }


  // ------------------------------------------------------------- iyon oranı
  // iyon_orani_spesifikasyonu.md — Python lcms_eval/ion_ratio.py ile aynı
  const IR = (function () {
    const valid = (v) => typeof v === "number" && isFinite(v) && v >= 0;
    function computeRatio(quant, qual) { return !valid(quant) || !valid(qual) || quant <= 0 ? null : 100 * qual / quant; }
    function tieredTolerance(ref) { return ref > 50 ? 0.20 : ref > 20 ? 0.25 : ref > 10 ? 0.30 : 0.50; }
    const effTol = (cfg, ref) => (cfg.toleranceMode === "tiered" ? tieredTolerance(ref) : cfg.tolerance);
    const normLevel = (l) => String(l || "").replace(/,/g, ".").toLowerCase().split(/\s+/).filter(Boolean).join(" ");
    function computeReference(cals, cfg) {
      if (cfg.referenceMode === "fixed") {
        const v = valid(cfg.fixedReference) && cfg.fixedReference > 0 ? cfg.fixedReference : null;
        return { value: v, n: 0, values: [], rsd: null, excluded: [], mode: "fixed" };
      }
      const excl = new Set((cfg.excludeCalLevels || []).filter((x) => String(x).trim()).map(normLevel));
      const used = [], skipped = [];
      for (const [name, level, ratio] of cals) {
        if (level && excl.has(normLevel(level))) skipped.push(`${name} (seviye hariç: ${level})`);
        else if (ratio === null || !isFinite(ratio) || ratio < 0) skipped.push(`${name} (oran yok / integrasyon başarısız)`);
        else used.push(ratio);
      }
      if (!used.length) return { value: null, n: 0, values: [], rsd: null, excluded: skipped, mode: cfg.referenceMode };
      const mean = used.reduce((a, b) => a + b, 0) / used.length;
      let rsd = null;
      if (used.length > 1 && mean > 0) rsd = 100 * Math.sqrt(used.reduce((a, b) => a + (b - mean) ** 2, 0) / (used.length - 1)) / mean;
      return { value: mean, n: used.length, values: used, rsd, excluded: skipped, mode: cfg.referenceMode };
    }
    function judge(ratio, ref, cfg) {
      if (ratio === null) return { decision: "NA", ratio: null, reference: ref, low: null, high: null, deviation: null, tolerance: null, reason: "oran hesaplanamadı" };
      if (ref === null || ref <= 0) return { decision: "NA", ratio, reference: null, low: null, high: null, deviation: null, tolerance: null, reason: "referans oran yok" };
      const tol = effTol(cfg, ref), low = ref * (1 - tol), high = ref * (1 + tol), dev = 100 * (ratio - ref) / ref;
      const eps = 1e-9 * Math.max(1, ref);
      return { decision: low - eps <= ratio && ratio <= high + eps ? "PASS" : "FAIL", ratio, reference: ref, low, high, deviation: dev, tolerance: tol, reason: "" };
    }
    function combine(ds, rule = "all") {
      if (!ds.length) return "NA";
      if (rule === "any") return ds.includes("PASS") ? "PASS" : ds.includes("FAIL") ? "FAIL" : "NA";
      if (ds.includes("FAIL")) return "FAIL";
      return ds.every((d) => d === "PASS") ? "PASS" : "NA";
    }
    return { computeRatio, tieredTolerance, computeReference, judge, combine, normLevel };
  })();

  const SAMPLE_TYPES = { cal: "Kalibratör", qc: "QC / Spike", sample: "Numune", blank: "Blank", zero: "Sıfır kalibratör" };
  function guessSampleType(name) {
    const n = name.toLowerCase();
    if (/blank|\bblk|bo[sş](\b|_)|matriks bo/.test(n)) return "blank";
    if (/zero|s[iı]f[iı]r|\b0 ?ppb/.test(n)) return "zero";
    if (/\bqc|spike|\bspk|fortif|katk[iı]l/.test(n)) return "qc";
    if (/kal[ib]|kalib|\bcal|std|standart/.test(n)) return "cal";
    return "sample";
  }
  // LabSolutions'ta "Unknown" kaydedilmiş dosya adında "kalb" geçse de kalibratör sayılmaz (Python SampleResult ile aynı)
  function lsAwareType(file) {
    const t = guessSampleType(file.sampleName), ls = String((file.sampleInfo || {})["Sample Type"] || "").trim();
    return t === "cal" && ls.startsWith("0") ? "sample" : t;
  }
  function guessLevel(name) {
    const m = /(\d+(?:[.,]\d+)?)\s*(ppb|ppt|ng\/ml|µg\/l|ug\/l)/i.exec(name);
    return m ? `${m[1].replace(",", ".")} ${m[2].toLowerCase()}` : "";
  }
  function ratioConfig(a, s) {
    const tol = a.ratioTol !== null ? a.ratioTol : s.ratio_tolerance_pct;
    return { ratioBasis: a.ratioBasis || s.ratio_basis, referenceMode: a.ratioRefMode || s.ratio_reference_mode,
      fixedReference: a.expectedRatio, excludeCalLevels: (a.excludeCalLevels || []).slice(),
      toleranceMode: a.ratioTolMode || s.ratio_tolerance_mode, tolerance: tol / 100, qualifierRule: s.qualifier_rule };
  }
  const ION_CODES = ["ION_RATIO_FAIL", "ION_RATIO_NO_REF", "ION_RATIO_RSD", "ION_RATIO_NO_QUAL", "ION_RATIO_FEW_CAL", "ION_RATIO_MATRIX", "BLANK_SIGNAL"];
  const usableForRef = (r) => !r.markedAbsent && r.quant && r.qual && !r.flags.some((f) => f.level === ERROR) &&
    !r.flags.some((f) => f.code === "QUAL_NOT_FOUND" || f.code === "NO_QUAL_TRACE");
  function applyIonRatio(samples, s) {
    const refs = {};
    if (!samples.length) return refs;
    for (const a of samples[0].results.map((r) => r.analyte)) {
      const rs = samples.map((sr) => [sr, sr.results.find((r) => r.analyte.name === a.name)]);
      const cfg = ratioConfig(a, s);
      for (const [, r] of rs) { if (!r) continue; r.ratioBasis = cfg.ratioBasis; r.flags = r.flags.filter((f) => !ION_CODES.includes(f.code)); r.ion = null; r.ionRef = null; }
      if (a.qualQ1 === null) continue;
      const refType = cfg.referenceMode === "spike_mean" ? "qc" : "cal";
      const cals = rs.filter(([sr, r]) => r && sr.sampleType === refType).map(([sr, r]) => [sr.file.sampleName, sr.calLevel, usableForRef(r) ? ratio(r) : null]);
      const ref = IR.computeReference(cals, cfg);
      refs[a.name] = ref;
      for (const [sr, r] of rs) {
        if (!r) continue;
        r.ionRef = ref; r.ion = IR.judge(ratio(r), ref.value, cfg);
        const found = r.quant && !r.markedAbsent && !r.flags.some((f) => f.level === ERROR);
        if (!found) continue;
        const j = r.ion;
        if (j.decision === "FAIL")
          r.flags.push({ level: WARN, code: "ION_RATIO_FAIL", message: `İyon oranı uyumsuz, doğrulanamadı: %${j.ratio.toFixed(1)} (referans %${j.reference.toFixed(1)}, aralık %${j.low.toFixed(1)}–%${j.high.toFixed(1)}, sapma ${sgn(j.deviation, 0)}%).` });
        else if (j.decision === "NA" && j.ratio !== null && ref.value === null)
          r.flags.push({ level: WARN, code: "ION_RATIO_NO_REF", message: `Referans iyon oranı hesaplanamadı (${cfg.referenceMode === "fixed" ? "sabit referans oran metotta girilmemiş" : refType === "qc" ? "seride geçerli spike/QC numunesi yok" : "seride geçerli kalibratör yok"}); karar NA.` });
        if (ref.mode !== "fixed" && ref.n === 1) {
          const own = sr.sampleType === refType && j.ratio !== null && j.reference !== null && Math.abs(j.ratio - j.reference) < 1e-9;
          r.flags.push({ level: INFO, code: "ION_RATIO_FEW_CAL", message: (refType === "qc" ? "Referans yalnız 1 spike numunesinden hesaplandı" : "Referans yalnız 1 kalibratörden hesaplandı") + (own ? " (bu numunenin kendisi); karar anlamlı değil." : "; karar sınırlı güvenilir.") });
        }
        if (ref.rsd !== null && ref.rsd > s.ratio_rsd_warn_pct)
          r.flags.push({ level: sr.sampleType === refType ? WARN : INFO, code: "ION_RATIO_RSD", message: `${refType === "qc" ? "Spike" : "Kalibratör"} oranlarının RSD'si %${Math.round(ref.rsd)} (> %${s.ratio_rsd_warn_pct}).` });
      }
    }
    return refs;
  }
  const foundPeak = (r) => r.quant && !r.markedAbsent && !r.flags.some((f) => f.level === ERROR);
  function matrixSummary(samples) {
    const rows = []; if (!samples.length) return rows;
    const qcs = samples.filter((sr) => sr.sampleType === "qc"), blanks = samples.filter((sr) => sr.sampleType === "blank");
    const get = (sr, n) => sr.results.find((r) => r.analyte.name === n);
    for (const r0 of samples[0].results) {
      const a = r0.analyte;
      const qcRes = qcs.map((sr) => [sr, get(sr, a.name)]), blRes = blanks.map((sr) => [sr, get(sr, a.name)]);
      const qcArea = qcRes.filter(([, r]) => r && foundPeak(r)).map(([, r]) => r.quant.area);
      const blArea = blRes.filter(([, r]) => r && foundPeak(r)).map(([, r]) => r.quant.area);
      const decisions = qcRes.filter(([, r]) => r && ionDecision(r)).map(([, r]) => ionDecision(r));
      const blankPct = blArea.length && qcArea.length ? 100 * Math.max(...blArea) / (qcArea.reduce((x, y) => x + y, 0) / qcArea.length) : null;
      const notes = [];
      if (a.qualQ1 !== null && decisions.includes("FAIL")) notes.push("spike'ta iyon oranı FAIL: matriks oranı etkiliyor");
      else if (a.qualQ1 !== null && qcArea.length && decisions.includes("NA")) notes.push("spike'ta iyon oranı değerlendirilemedi (NA)");
      if (qcs.length && !qcArea.length) notes.push("spike'ta pik bulunamadı");
      if (blArea.length) notes.push("blank'ta sinyal" + (blankPct !== null ? ` (spike alanının %${Math.round(blankPct)}'i)` : ""));
      if (!notes.length && qcs.length) notes.push("uygun");
      rows.push({ analyte: a.name, isIstd: isIstd(a), hasQual: a.qualQ1 !== null,
        reference: r0.ionRef ? r0.ionRef.value : null, refN: r0.ionRef ? r0.ionRef.n : 0,
        qc: qcRes.map(([sr, r]) => [sr.file.sampleName, r ? ratio(r) : null, r ? ionDecision(r) : "", r && r.ion ? r.ion.deviation : null]),
        blank: blRes.map(([sr, r]) => [sr.file.sampleName, r && foundPeak(r) ? r.quant.area : null, r && foundPeak(r) ? r.quant.sn : null]),
        blankPct, matrixFail: decisions.includes("FAIL"), note: notes.join("; "),
        recovery: qcRes.map(([sr, r]) => [sr.file.sampleName, r ? r.recovery : null, sr.spikeConc]) });
    }
    return rows;
  }
  function applyMatrixChecks(samples) {
    const rows = {}; matrixSummary(samples).forEach((row) => { rows[row.analyte] = row; });
    for (const sr of samples) for (const r of sr.results) {
      const row = rows[r.analyte.name]; if (!row) continue;
      if (sr.sampleType === "blank" && foundPeak(r) && !isIstd(r.analyte))
        r.flags.push({ level: WARN, code: "BLANK_SIGNAL", message: `Blank'ta pik: alan ${Math.round(r.quant.area).toLocaleString("en-US").replace(/,/g, " ")}, S/N ${(r.quant.sn || 0).toFixed(0)} (matriks interferansı veya taşınma olabilir).` });
      if (sr.sampleType === "sample" && row.matrixFail && ionDecision(r) === "FAIL")
        r.flags.push({ level: INFO, code: "ION_RATIO_MATRIX", message: "Bu analit spike'lı matrikste de iyon oranı FAIL verdi; FAIL matriks etkisinden kaynaklanıyor olabilir (Seri özeti → Matriks kontrolü)." });
    }
  }
  const REC_CODES = ["RECOVERY_OUT", "RECOVERY_INFO", "RECOVERY_NO_SPIKE"];
  function applyRecovery(samples, s) {
    if (!samples.length) return;
    const blanks = samples.filter((sr) => sr.sampleType === "blank");
    const get = (sr, n) => sr.results.find((r) => r.analyte.name === n);
    for (const a of samples[0].results.map((r) => r.analyte)) {
      const blc = blanks.map((sr) => get(sr, a.name)).filter((r) => r && foundPeak(r) && r.conc !== null).map((r) => r.conc);
      const blankMean = s.recovery_subtract_blank && blc.length ? blc.reduce((x, y) => x + y, 0) / blc.length : 0;
      for (const sr of samples) {
        const r = get(sr, a.name); if (!r) continue;
        r.flags = r.flags.filter((f) => !REC_CODES.includes(f.code)); r.recovery = null;
        if (sr.sampleType !== "qc" || isIstd(a) || r.conc === null || !foundPeak(r)) continue;
        if (!sr.spikeConc) { r.flags.push({ level: INFO, code: "RECOVERY_NO_SPIKE", message: "Geri kazanım için eklenen konsantrasyonu girin." }); continue; }
        const nom = nominal(sr, a);
        if (!nom) { r.flags.push({ level: INFO, code: "RECOVERY_NO_SPIKE", message: "Geri kazanım için eklenen konsantrasyonu girin." }); continue; }
        r.recovery = 100 * (r.conc - blankMean) / nom;
        const blTxt = blankMean ? `, blank ortalaması ${+blankMean.toPrecision(4)} çıkarıldı` : "";
        if (!(s.recovery_min_pct <= r.recovery && r.recovery <= s.recovery_max_pct))
          r.flags.push({ level: WARN, code: "RECOVERY_OUT", message: `Geri kazanım %${Math.round(r.recovery)} (kabul %${s.recovery_min_pct}–%${s.recovery_max_pct}${blTxt}).` });
        else r.flags.push({ level: INFO, code: "RECOVERY_INFO", message: `Geri kazanım %${Math.round(r.recovery)}${blTxt}.` });
      }
    }
  }
  const NICE_FACTORS = [0.001, 0.002, 0.0025, 0.005, 0.01, 0.02, 0.025, 0.05, 0.1, 0.2, 0.25, 0.5, 1,
    2, 2.5, 4, 5, 10, 20, 25, 50, 100, 1000];
  // Python suggest_conc_factors ile aynı: LabSolutions Conc. / kalibratör kons. oranından madde başına katsayı önerisi
  function suggestConcFactors(samples) {
    const cals = samples.filter((sr) => sr.sampleType === "cal" && sr.calConc);
    if (!cals.length) return [];
    const out = [];
    for (const a of cals[0].results.map((r) => r.analyte).filter((x) => !isIstd(x))) {
      const ratios = [];
      for (const sr of cals) {
        const r = sr.results.find((x) => x.analyte.name === a.name), ls = r ? r.lsRef : null;
        const c = ls ? parseFloat(ls["Conc."]) : NaN;
        if (isFinite(c) && c > 0) ratios.push(c / sr.calConc);
      }
      if (ratios.length < 3) continue;
      const srt = ratios.slice().sort((x, y) => x - y), k = srt.length;
      const med = k % 2 ? srt[(k - 1) / 2] : (srt[k / 2 - 1] + srt[k / 2]) / 2;
      const agree = (f) => ratios.filter((x) => Math.abs(x / f - 1) <= 0.35).length;
      let nice = NICE_FACTORS[0];
      for (const f of NICE_FACTORS) {
        const d = agree(f) - agree(nice);
        if (d > 0 || (d === 0 && Math.abs(Math.log(med / f)) < Math.abs(Math.log(med / nice)))) nice = f;
      }
      const nAgree = agree(nice);
      if (nAgree < 0.4 * ratios.length) continue;
      if (Math.abs(nice - concFactor(a)) > 1e-12) out.push({ analyte: a.name, factor: nice, current: concFactor(a), median: med, n: ratios.length, agree: nAgree });
    }
    return out;
  }
  function refreshBatch(samples, s) {
    samples.forEach(linkIstd);
    batchIstdCheck(samples, s);
    const refs = applyIonRatio(samples, s);
    applyMatrixChecks(samples);
    applyCalibration(samples, s);
    applyRecovery(samples, s);
    return refs;
  }

  // ------------------------------------------------------------ kalibrasyon
  // Python lcms_eval/calibration.py ile aynı. Yanıt = alan / iç standart alanı (yoksa alan).
  const CAL = (function () {
    function weights(xs, w) { return xs.map((x) => (w === "1/x" ? (x > 0 ? 1 / x : 0) : w === "1/x2" ? (x > 0 ? 1 / (x * x) : 0) : 1)); }
    function solve(A, b) {
      const n = b.length, M = A.map((row, i) => row.concat([b[i]]));
      for (let c = 0; c < n; c++) {
        let p = c; for (let r = c + 1; r < n; r++) if (Math.abs(M[r][c]) > Math.abs(M[p][c])) p = r;
        if (Math.abs(M[p][c]) < 1e-300) return null;
        [M[c], M[p]] = [M[p], M[c]];
        for (let r = 0; r < n; r++) if (r !== c) { const f = M[r][c] / M[c][c]; for (let k = c; k <= n; k++) M[r][k] -= f * M[c][k]; }
      }
      return M.map((row, i) => row[n] / row[i]);
    }
    function fit(xs, ys, model = "linear", weighting = "none") {
      const pts = xs.map((x, i) => [x, ys[i]]).filter(([x, y]) => x !== null && y !== null && isFinite(x) && isFinite(y) && x >= 0);
      const deg = model === "quadratic" ? 2 : 1;
      if (pts.length < deg + 1 || new Set(pts.map((p) => p[0])).size < deg + 1) return null;
      const X = pts.map((p) => p[0]), Y = pts.map((p) => p[1]), W = weights(X, weighting), m = deg + 1;
      const pw = (x, k) => Math.pow(x, k);
      const A = [], b = [];
      for (let i = 0; i < m; i++) {
        A.push([]); for (let j = 0; j < m; j++) { let sAcc = 0; for (let k = 0; k < X.length; k++) sAcc += W[k] * pw(X[k], i + j); A[i].push(sAcc); }
        let sb = 0; for (let k = 0; k < X.length; k++) sb += W[k] * Y[k] * pw(X[k], i); b.push(sb);
      }
      const c = solve(A, b); if (!c) return null;
      const a0 = c[0], a1 = c[1], a2 = deg === 2 ? c[2] : 0;
      const yh = X.map((x) => a2 * x * x + a1 * x + a0);
      const sw = W.reduce((x, y) => x + y, 0), ybar = sw > 0 ? W.reduce((acc, w, k) => acc + w * Y[k], 0) / sw : 0;
      let ssr = 0, sst = 0; for (let k = 0; k < X.length; k++) { ssr += W[k] * (Y[k] - yh[k]) ** 2; sst += W[k] * (Y[k] - ybar) ** 2; }
      return { model, weighting, a2, a1, a0, r2: sst > 0 ? 1 - ssr / sst : null, n: pts.length, xmin: Math.min(...X), xmax: Math.max(...X), points: [] };
    }
    function inverse(c, y) {
      if (y === null || !isFinite(y)) return null;
      if (c.model !== "quadratic" || Math.abs(c.a2) < 1e-15) return c.a1 === 0 ? null : (y - c.a0) / c.a1;
      const a = c.a2, b = c.a1, cc = c.a0 - y, disc = b * b - 4 * a * cc;
      if (disc < 0) return null;
      const roots = [1, -1].map((sgn_) => (-b + sgn_ * Math.sqrt(disc)) / (2 * a));
      const key = (r) => [r < 0 ? 1 : 0, c.xmin <= r && r <= c.xmax ? 0 : Math.min(Math.abs(r - c.xmin), Math.abs(r - c.xmax))];
      return roots.slice().sort((p, q) => { const kp = key(p), kq = key(q); return kp[0] - kq[0] || kp[1] - kq[1]; })[0];
    }
    const accuracyLimit = (x, xmin, normal, lloq) => (Math.abs(x - xmin) <= 1e-12 * Math.max(1, Math.abs(xmin)) ? lloq : normal);
    return { fit, inverse, accuracyLimit };
  })();
  function calResponse(r) {
    if (!r.quant || r.markedAbsent) return null;
    if (r.analyte.istd) return r.istdArea ? r.quant.area / r.istdArea : null;
    return r.quant.area;
  }
  const CAL_CODES = ["CAL_ACCURACY", "CAL_EXCLUDED", "CAL_NONE", "CAL_R2", "CAL_FEW", "CONC_HIGH", "CONC_LOW"];
  const gnum = (v) => String(+v.toPrecision(6));
  function applyCalibration(samples, s) {
    const curves = {}; if (!samples.length) return curves;
    const cals = samples.filter((sr) => sr.sampleType === "cal" && sr.calConc !== null && sr.calConc !== undefined);
    const get = (sr, n) => sr.results.find((r) => r.analyte.name === n);
    for (const a of samples[0].results.map((r) => r.analyte)) {
      const rs = samples.map((sr) => [sr, get(sr, a.name)]);
      for (const [, r] of rs) { if (!r) continue; r.flags = r.flags.filter((f) => !CAL_CODES.includes(f.code)); r.conc = null; r.curve = null; r.calAccuracy = null; }
      if (isIstd(a) || !cals.length) continue;
      const pts = cals.map((sr) => { const r = get(sr, a.name); const y = r && foundPeak(r) ? calResponse(r) : null; return [sr, r, nominal(sr, a), y, !!r && !r.calExcluded && y !== null]; });
      const used = pts.filter((p) => p[4] && p[2] !== null);
      const curve = CAL.fit(used.map((p) => p[2]), used.map((p) => p[3]), s.cal_model, s.cal_weighting);
      if (curve) {
        curves[a.name] = curve;
        for (const [sr, , x, y, u] of pts) { const bc = y !== null ? CAL.inverse(curve, y) : null; curve.points.push([sr.file.sampleName, x, y, u, bc, bc !== null && x ? 100 * bc / x : null]); }
      }
      for (const [sr, r] of rs) {
        if (!r || !foundPeak(r)) continue;
        r.curve = curve;
        if (sr.sampleType === "cal" && r.calExcluded) r.flags.push({ level: INFO, code: "CAL_EXCLUDED", message: "Bu kalibratör noktası eğriden çıkarıldı." });
        if (!curve) { r.flags.push({ level: INFO, code: "CAL_NONE", message: "Kalibrasyon eğrisi kurulamadı (yeterli kalibratör yok)." }); continue; }
        const y = calResponse(r); if (y === null) continue;
        const c = CAL.inverse(curve, y);
        if (sr.sampleType === "cal" && sr.calConc) {
          r.conc = c;
          const nom = nominal(sr, a);
          if (!r.calExcluded && c !== null && nom) {
            r.calAccuracy = 100 * c / nom;
            const lim = CAL.accuracyLimit(nom, curve.xmin, s.cal_accuracy_pct, s.cal_accuracy_lloq_pct);
            if (Math.abs(r.calAccuracy - 100) > lim) r.flags.push({ level: WARN, code: "CAL_ACCURACY", message: `Kalibratör geri hesaplama %${Math.round(r.calAccuracy)} (sınır ±%${lim}).` });
          }
          continue;
        }
        r.conc = c !== null ? c * (sr.dilution || 1) : null;
        const unit = s.conc_unit ? " " + s.conc_unit : "";
        if (c !== null && c > curve.xmax * (1 + 1e-9)) r.flags.push({ level: INFO, code: "CONC_HIGH", message: `Kalibrasyon aralığının üstünde (en yüksek kalibratör ${gnum(curve.xmax)}${unit}); seyreltip tekrar analiz edin.` });
        else if (c !== null && c < curve.xmin * (1 - 1e-9)) r.flags.push({ level: INFO, code: "CONC_LOW", message: `En düşük kalibratörün (LLOQ ${gnum(curve.xmin)}${unit}) altında.` });
        if (curve.r2 !== null && curve.r2 < s.cal_min_r2) r.flags.push({ level: WARN, code: "CAL_R2", message: `Kalibrasyon eğrisi R² ${curve.r2.toFixed(4)} (< ${s.cal_min_r2}).` });
        if (curve.n < s.cal_min_points) r.flags.push({ level: WARN, code: "CAL_FEW", message: `Eğri ${curve.n} noktadan kuruldu (< ${s.cal_min_points}).` });
      }
    }
    return curves;
  }

  // ------------------------------------------------------- metot oluşturucu
  // Python lcms_eval/method_builder.py ile aynı
  function methodFromLabSolutions(file, name, ratioTolerancePct = 30) {
    const m = { name: name || file.fileName.replace(/\.[^.]*$/, "") + "_metot.csv", analytes: [], warnings: [] };
    const rows = file.quantResults;
    if (!rows.length) { m.warnings.push("Dosyada 'MS Quantitative Results' tablosu yok. LabSolutions ASCII dönüşümünde 'MS Quantitative Results' seçeneğini işaretleyin."); return m; }
    const num = (v) => { try { return parseNumber(v); } catch (e) { return null; } };
    const istdByGroup = {};
    for (const r of rows) if ((r.Type || "").trim().toUpperCase() === "ISTD" && (r["ISTD Group#"] || "").trim() && !(r["ISTD Group#"].trim() in istdByGroup)) istdByGroup[r["ISTD Group#"].trim()] = (r.Name || "").trim();
    const seen = new Set();
    for (const r of rows) {
      let nm = (r.Name || "").trim(); const mz = /^\s*(\d+(?:[.,]\d+)?)\s*>\s*(\d+(?:[.,]\d+)?)\s*$/.exec(r["m/z"] || "");
      if (!nm || !mz) { m.warnings.push(`ID ${r["ID#"] || "?"}: ad veya m/z okunamadı, atlandı.`); continue; }
      const q1 = parseNumber(mz[1]), q3 = parseNumber(mz[2]);
      if (seen.has(nm)) { const old = nm; nm = `${nm} (${q1.toFixed(1)})`; m.warnings.push(`'${old}' adı birden fazla kez geçiyor; ikincisi '${nm}' olarak adlandırıldı.`); }
      seen.add(nm);
      const typ = (r.Type || "").trim().toUpperCase() === "ISTD" ? "ISTD" : "Target";
      const rtIdent = num(r["R. Time"]), rt = rtIdent || num(r["Std. Ret. Time"]);
      const a2 = num(r["2nd"]), a1 = num(r["1st"]), a0 = num(r.Constant), hasCurve = typ !== "ISTD" && a1 !== null && a1 !== 0;
      m.analytes.push({ id: String(m.analytes.length + 1), name: nm, type: typ, quantQ1: q1, quantQ3: q3, qualQ1: null, qualQ3: null,
        expectedRt: rt, rtTol: null, istd: typ === "ISTD" ? "" : (istdByGroup[(r["ISTD Group#"] || "").trim()] || ""), expectedRatio: null, ratioTol: null,
        notes: rtIdent !== null ? "" : "Kaynak dosyada 'Not Identified'; RT = Std. Ret. Time.", ratioRefMode: "", ratioBasis: "", ratioTolMode: "",
        excludeCalLevels: [], searchWindowMin: null, boundaryPct: null, smoothingPoints: null, baselineMode: "",
        lsCurve: hasCurve ? (r["Calibration Curve"] || "").trim() : "", lsCurveA2: hasCurve ? a2 : null, lsCurveA1: hasCurve ? a1 : null, lsCurveA0: hasCurve ? a0 : null });
    }
    if (file.traces.some((t) => t.kind === "MRM")) fillQualifiers(m, file, ratioTolerancePct);
    else m.warnings.push("Metot TXT'sinde MRM izi yok (yalnız TIC); qualifier geçişleri belirlenemedi. MS Chromatogram (MC) içeren bir TXT ile qualifier'ları tamamlayın.");
    return m;
  }
  function fillQualifiers(m, raw, ratioTolerancePct = 30) {
    let n = 0;
    for (const a of m.analytes) {
      const qt = pickTrace(raw, a.quantQ1, a.quantQ3, a.expectedRt);
      if (!qt) { if (a.qualQ1 === null) m.warnings.push(`'${a.name}': quantifier geçişi ${quantLabel(a)} ham veride yok.`); continue; }
      const others = raw.traces.filter((t) => t.kind === "MRM" && t.event === qt.event && t !== qt);
      if (!others.length || a.qualQ1 !== null) continue;
      a.qualQ1 = others[0].q1; a.qualQ3 = others[0].q3;
      if (others.length > 1) a.notes = (a.notes ? a.notes + " " : "") + `Event ${qt.event}'te ${others.length} qualifier adayı; ilki seçildi.`;
      if (a.ratioTol === null && !isIstd(a)) a.ratioTol = ratioTolerancePct;
      n++;
    }
    return n;
  }
  const api = {
    parseNumber, readLabSolutions, findMrm, transitionOf, integrate, integrateWindow, integrateQuantifier, findQuantWindow,
    estimateNoise, smooth, uspTailing, INT_DEFAULTS, LS_COMPAT, integrationParams, areaRatio, heightRatio,
    loadMethod, methodToCsv, isIstd, quantLabel, qualLabel, DEFAULT_SETTINGS, ratio, response, isManual,
    status, evaluateSample, evaluateAnalyte, updateFlags, setQuantBounds, reintegrateAuto,
    linkIstd, batchIstdCheck, median, interp, IR, SAMPLE_TYPES, guessSampleType, guessLevel, ratioConfig,
    applyIonRatio, refreshBatch, ionDecision, matrixSummary, CAL, calResponse, applyCalibration,
    methodFromLabSolutions, fillQualifiers, concFactor, nominal, suggestConcFactors,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.LCMSCore = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
