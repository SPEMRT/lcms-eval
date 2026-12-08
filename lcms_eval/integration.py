"""Pik bulma ve entegrasyon — tek pencere yaklaşımı (tek_pencere_entegrasyon_spesifikasyonu.md).

* Pik sınırları YALNIZ quantifier'da bulunur (`find_quant_window`).
* Aynı başlangıç/bitiş ve aynı baz çizgisi yöntemi her geçişe uygulanır (`integrate_window`).
* Alan: [başlangıç, bitiş] aralığında (ham sinyal − baz çizgisi) trapez integrali, intensity x SANİYE.
* Baz çizgisi: vadiden vadiye doğrusal (uç değerler sınır etrafındaki n noktanın ortalaması) veya sıfır.

LabSolutions ile birebir karşılaştırma için `LS_COMPAT` (uç değer = sınırdaki tek nokta,
negatif kırpma yok) kullanılır; LabSolutions MS Quantitative Results alanlarıyla aynı sınırlarda ortanca %0.2
(en fazla %1) farkla doğrulanmıştır.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

SG_COEFFS = {5: np.array([-3, 12, 17, 12, -3], float) / 35.0,
             7: np.array([-2, 3, 6, 7, 6, 3, -2], float) / 21.0}


@dataclass
class IntegrationParams:
    search_window_min: float = 0.20    # beklenen RT ± arama penceresi
    apex_mode: str = "highest"         # highest | nearest (beklenen RT'ye en yakın yerel maksimum)
    smoothing_points: int = 5          # Savitzky–Golay (2. derece) penceresi: 0 = kapalı, 5 veya 7
    boundary_pct: float = 5.0          # sınır: gerçek zeminin üstünde apeks yüksekliğinin %'si
    baseline_region_min: float = 0.5   # zemin tahmini: apeksin iki yanında bu kadar dk'lık bölge
    valley_rise_noise: float = 2.0     # vadi: sinyal minimumdan bu kadar gürültü (σ) yükselirse
    tail_slope_pct: float = 8.0        # kuyruk/omuz: düşüş hızı en dik düşüşün bu %'sinin altına inince dur (0 = kapalı)
    tail_level_pct: float = 40.0       # ...yalnız sinyal (zemine göre) apeks yüksekliğinin bu %'sinin altındayken
    baseline_mode: str = "linear"      # linear | zero
    baseline_avg_points: int = 3       # baz çizgisi uç değeri: sınır etrafındaki nokta sayısının ortalaması
    clip_negative: bool = True         # baz çizgisinin altı alana negatif katkı yapmaz


LS_COMPAT = IntegrationParams(baseline_avg_points=1, clip_negative=False)


@dataclass
class Window:
    start: float
    end: float
    apex_rt: float
    edge: str                 # "" | "başlangıç" | "bitiş" | "başlangıç ve bitiş"
    second_peak_ratio: float | None


@dataclass
class Peak:
    start: float          # dk
    end: float            # dk
    rt: float             # dk, apeks (baz çizgisi düzeltilmiş maksimum)
    area: float           # intensity*s
    height: float         # apeksteki (sinyal − baz çizgisi)
    base_start: float     # baz çizgisinin başlangıçtaki değeri
    base_end: float
    sn: float | None = None
    width_min: float | None = None      # yarı yükseklikte genişlik
    tailing: float | None = None        # USP kuyruklanma faktörü (%5 yükseklik)
    shoulder: tuple | None = None       # (rt_başlangıç, rt_bitiş) olası omuz bölgesi
    edge: str = ""                      # pencere kenarına dayanan sınır
    mode: str = "Otomatik"              # "Otomatik" / "Manuel"
    baseline_mode: str = "linear"
    second_peak_ratio: float | None = None

    # geriye dönük uyumluluk
    @property
    def asymmetry(self):
        return self.tailing


def smooth(y: np.ndarray, points: int) -> np.ndarray:
    k = SG_COEFFS.get(int(points or 0))
    y = np.asarray(y, float)
    if k is None or len(y) < len(k):
        return y.copy()
    h = len(k) // 2
    out = y.copy()
    for i in range(h, len(y) - h):
        out[i] = float(np.dot(k, y[i - h:i + h + 1]))
    return out


def _robust_sigma(y: np.ndarray) -> float:
    if len(y) < 4:
        return 0.0
    d = np.diff(np.asarray(y, float))
    return float(1.4826 * np.median(np.abs(d - np.median(d))) / np.sqrt(2))


def estimate_noise(y: np.ndarray) -> float:
    """Tüm iz üzerinden robust gürültü (ardışık farkların MAD'ı)."""
    return max(_robust_sigma(y), 1.0)


def noise_outside(rt: np.ndarray, y: np.ndarray, start: float, end: float, margin: float = 0.5) -> float:
    """Pikin dışında kalan bölgeden ([start-margin, start) ∪ (end, end+margin]) gürültü."""
    m = ((rt >= start - margin) & (rt < start)) | ((rt > end) & (rt <= end + margin))
    sig = _robust_sigma(y[m]) if m.sum() >= 6 else _robust_sigma(y)
    return max(sig, 1.0)


def _median_dt(rt: np.ndarray) -> float:
    d = np.diff(rt)
    d = d[d > 0]
    return float(np.median(d)) if len(d) else 0.0


def _endpoint(rt, y, x, n):
    if n <= 1:
        return float(np.interp(x, rt, y))
    dt = _median_dt(rt)
    k = n // 2
    return float(np.mean([np.interp(x + i * dt, rt, y) for i in range(-k, k + 1)]))


def _cross(xx, c, i, level, direction):
    j = i
    while 0 < j < len(c) - 1 and c[j] > level:
        j += direction
    if c[j] > level:
        return None
    k = j - direction
    if c[k] == c[j]:
        return float(xx[j])
    return float(xx[j] + (level - c[j]) * (xx[k] - xx[j]) / (c[k] - c[j]))


def _width_at(xx, c, i, frac):
    if c[i] <= 0:
        return None
    lv = c[i] * frac
    left, right = _cross(xx, c, i, lv, -1), _cross(xx, c, i, lv, +1)
    return None if left is None or right is None else right - left


def usp_tailing(xx, c, i):
    """USP kuyruklanma faktörü: %5 yükseklikte T = (a + b) / (2a)."""
    if c[i] <= 0:
        return None
    lv = c[i] * 0.05
    left, right = _cross(xx, c, i, lv, -1), _cross(xx, c, i, lv, +1)
    if left is None or right is None:
        return None
    a, b = xx[i] - left, right - xx[i]
    return None if a <= 0 else (a + b) / (2 * a)


def _shoulder(rt, ys_corr, inner_idx, height, noise):
    """Pik içinde ikinci yerel maksimum ya da eğimin ~0'a yaklaşıp tekrar dik düştüğü bölge (omuz)."""
    if len(inner_idx) < 7 or height <= 0 or height < 20.0 * noise:
        return None                              # düşük S/N'de şekil gürültüye baskın: değerlendirme yapılmaz
    s = ys_corr[inner_idx]
    k = int(np.argmax(s))
    tol = max(3.0 * noise, 0.03 * height)
    for side in (+1, -1):
        seq = s[k:] if side > 0 else s[:k + 1][::-1]
        idx = inner_idx[k:] if side > 0 else inner_idx[:k + 1][::-1]
        if len(seq) < 5:
            continue
        # (a) ikinci yerel maksimum: düştükten sonra anlamlı yükseliş
        run_min = np.minimum.accumulate(seq)
        rise = seq - run_min
        j = np.where((rise > tol) & (seq > 0.10 * height))[0]
        if len(j):
            jj = int(j[0])
            m = int(np.argmin(seq[:jj + 1]))
            r0, r1 = sorted((float(rt[idx[m]]), float(rt[idx[min(jj + 2, len(idx) - 1)]])))
            return (r0, r1)
        # (b) plato / büküm: düşüş hızı (eğim) yavaşlayıp sonra yeniden hızlanıyorsa
        d = seq[:-1] - seq[1:]                  # pozitif = düşüyor
        if len(d) < 4:
            continue
        dmax = float(d.max())
        if dmax <= 0:
            continue
        for i in range(1, len(d) - 1):
            if not (d[i] <= d[i - 1] and d[i] <= d[i + 1] and seq[i] > 0.15 * height):
                continue
            before, later = float(d[:i].max()), float(d[i + 1:].max())
            if (before - d[i] > max(0.03 * dmax, noise) and later - d[i] > max(0.12 * dmax, 4.0 * noise)):
                e = i + 1 + int(np.argmax(d[i + 1:]))
                r0, r1 = sorted((float(rt[idx[i]]), float(rt[idx[e]])))
                return (r0, r1)
    return None


def integrate_window(rt: np.ndarray, y: np.ndarray, start: float, end: float,
                     p: IntegrationParams = IntegrationParams(), mode: str = "Manuel",
                     noise: float | None = None) -> Peak:
    """Verilen pencerede herhangi bir geçişi integre eder (qualifier'lar için pik araması yapılmaz)."""
    rt = np.asarray(rt, float)
    y = np.asarray(y, float)
    if end < start:
        start, end = end, start
    start = float(max(start, rt[0]))
    end = float(min(end, rt[-1]))
    inside = (rt > start) & (rt < end)
    xx = np.r_[start, rt[inside], end]
    yy = np.r_[np.interp(start, rt, y), y[inside], np.interp(end, rt, y)]
    if p.baseline_mode == "zero":
        bs = be = 0.0
    else:
        n = max(1, int(p.baseline_avg_points))
        bs, be = _endpoint(rt, y, start, n), _endpoint(rt, y, end, n)
    if end - start <= 0:
        return Peak(start, end, start, 0.0, 0.0, bs, be, mode=mode, baseline_mode=p.baseline_mode)
    base = bs + (be - bs) * (xx - start) / (end - start)
    c = yy - base
    if p.clip_negative:
        c = np.maximum(c, 0.0)
    area = float(np.trapezoid(c, xx * 60.0))
    i = int(np.argmax(c))
    height = float(c[i])
    area = 0.0 if abs(area) < 1e-9 else area          # kayan nokta artığı
    height = 0.0 if abs(height) < 1e-9 else height
    if noise is None:
        noise = noise_outside(rt, y, start, end)
    pk = Peak(start, end, float(xx[i]), area, height, bs, be, mode=mode, baseline_mode=p.baseline_mode)
    pk.sn = height / noise if noise > 0 else None
    pk.width_min = _width_at(xx, c, i, 0.5)
    pk.tailing = usp_tailing(xx, c, i)
    # omuz: yumuşatılmış ve baz çizgisi düzeltilmiş sinyalde
    ys = smooth(y, p.smoothing_points)
    inner_idx = np.where(inside)[0]
    corr = ys - (bs + (be - bs) * (rt - start) / (end - start))
    pk.shoulder = _shoulder(rt, corr, inner_idx, height, noise)
    return pk


def local_baseline(rt, ys, apex, floor, amp, region_min=0.5):
    """Pikin solunda ve sağında zemin seviyesi: çekirdek (apeks ± 2×FWHM) dışında, apeksin
    ±region_min dk içindeki yumuşatılmış sinyalin medyanı. Yetersiz nokta varsa pencere tabanı."""
    half = floor + 0.5 * amp
    hl = apex
    while hl > 0 and ys[hl] >= half:
        hl -= 1
    hr = apex
    while hr < len(ys) - 1 and ys[hr] >= half:
        hr += 1
    fwhm = max(float(rt[hr] - rt[hl]), 1e-6)
    out = {}
    for d in (-1, +1):
        if d < 0:
            m = (rt >= rt[apex] - region_min) & (rt <= rt[apex] - 2.0 * fwhm)
            side = (rt >= rt[apex] - region_min) & (rt <= rt[apex])
        else:
            m = (rt <= rt[apex] + region_min) & (rt >= rt[apex] + 2.0 * fwhm)
            side = (rt <= rt[apex] + region_min) & (rt >= rt[apex])
        b = float(np.median(ys[m])) if m.sum() >= 5 else floor
        # zemin, o taraftaki sinyalin alt çeyreğinden yüksek olamaz (komşu pik / matriks sinyali zemini şişirmesin)
        if side.sum() >= 5:
            b = min(b, float(np.percentile(ys[side], 25)))
        out[d] = b if b < float(ys[apex]) else floor
    return out


def find_quant_window(rt: np.ndarray, y: np.ndarray, center: float,
                      p: IntegrationParams = IntegrationParams(), noise: float | None = None) -> Window | None:
    """Quantifier'da apeks ve sınırları bulur (yumuşatılmış sinyal üzerinde)."""
    rt = np.asarray(rt, float)
    y = np.asarray(y, float)
    n = len(rt)
    if n < 5:
        return None
    ys = smooth(y, p.smoothing_points)
    if noise is None:
        noise = estimate_noise(y)
    win = np.where(np.abs(rt - center) <= p.search_window_min)[0]
    if len(win) < 3:
        return None
    w0, w1 = int(win[0]), int(win[-1])
    # apeks adayları: pencere içindeki gerçek yerel maksimumlar (pencere kenarındaki yükselen yamaç apeks sayılmaz)
    locmax = [i for i in win if w0 < i < w1 and ys[i] >= ys[i - 1] and ys[i] >= ys[i + 1]]
    if not locmax:
        return None
    if p.apex_mode == "nearest":
        apex = min(locmax, key=lambda i: (abs(rt[i] - center), -ys[i]))
    else:
        apex = max(locmax, key=lambda i: ys[i])
    floor = float(ys[win].min())
    amp = float(ys[apex]) - floor
    if amp <= 0:
        return None
    # gerçek zemin: apeksin iki yanında, pik çekirdeğinin (± 2×FWHM) dışındaki sinyalin medyanı
    side_base = local_baseline(rt, ys, apex, floor, amp, p.baseline_region_min)
    thr = {d: b + p.boundary_pct / 100.0 * (float(ys[apex]) - b) for d, b in side_base.items()}
    rise = p.valley_rise_noise * noise

    def walk(direction):
        i_min = apex
        j = apex
        dmax = 0.0
        b = side_base[direction]
        top = float(ys[apex]) - b
        while True:
            j += direction
            if j < w0 or j > w1:
                return j - direction, True          # arama penceresinin kenarı
            if ys[j] < thr[direction]:
                return j, False                      # zeminin %boundary_pct üstüne indi
            # kuyruk / omuz: ana pikin dik düşüşü bitti (düşüş hızı en dik düşüşün tail_slope_pct'sinin altında,
            # iki adım üst üste), sinyal apeksin tail_level_pct'sinin altında -> sınır düşüşün bittiği nokta
            d = float(ys[j - direction] - ys[j])
            dmax = max(dmax, d)
            if p.tail_slope_pct > 0 and dmax > 0 and ys[j] - b < p.tail_level_pct / 100.0 * top:
                lim = p.tail_slope_pct / 100.0 * dmax
                k = j + direction
                if d < lim and w0 <= k <= w1 and float(ys[j] - ys[k]) < lim:
                    return j, False
            if ys[j] < ys[i_min]:
                i_min = j
            elif ys[j] > ys[i_min] + rise:
                return i_min, False                  # vadi: sinyal tekrar yükseliyor

    left, le = walk(-1)
    right, re_ = walk(+1)
    edge = " ve ".join(x for x, f in (("başlangıç", le), ("bitiş", re_)) if f)
    others = [ys[i] - floor for i in locmax if (rt[i] < rt[left] or rt[i] > rt[right])]
    spr = float(max(others) / amp) if others else None
    return Window(float(rt[left]), float(rt[right]), float(rt[apex]), edge, spr)


def integrate_quantifier(rt, y, center, p: IntegrationParams = IntegrationParams()) -> Peak | None:
    """Quantifier'ı bulur ve integre eder; sınırlar Peak.start / Peak.end içinde döner."""
    w = find_quant_window(rt, y, center, p)
    if w is None:
        return None
    pk = integrate_window(rt, y, w.start, w.end, p, mode="Otomatik")
    pk.edge = w.edge
    pk.second_peak_ratio = w.second_peak_ratio
    return pk


# --- geriye dönük uyumluluk (eski çağrılar) ---------------------------------------------
def integrate(rt, y, start, end, mode="Manuel", noise=None, params: IntegrationParams = LS_COMPAT) -> Peak:
    return integrate_window(rt, y, start, end, params, mode=mode, noise=noise)


def detect_peak(rt, y, center, half_window, max_width=None, params: IntegrationParams = IntegrationParams()):
    return integrate_quantifier(rt, y, center, replace(params, search_window_min=half_window))
