"""Pik bulma ve entegrasyon.

Alan hesabı LabSolutions ile uyumludur (6 mL TIC pik tablosu ile < %0.2 farkla doğrulandı):
  * başlangıç ve bitiş noktaları arasında doğrusal baseline,
  * baseline düzeltilmiş sinyalin trapez integrali,
  * birim: intensity x SANİYE,
  * yükseklik: baseline'dan tepe noktasına.
Baseline altındaki negatif kısım kırpılmaz (LabSolutions davranışı).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class Peak:
    start: float          # dk
    end: float            # dk
    rt: float             # dk, tepe
    area: float           # intensity*s
    height: float         # baseline'dan
    base_start: float     # baseline'ın başlangıç değeri
    base_end: float
    sn: float | None = None         # S/N (yükseklik / gürültü RMS)
    width_min: float | None = None  # yarı yükseklikte genişlik
    asymmetry: float | None = None  # %10 yükseklikte b/a
    mode: str = "Otomatik"           # "Otomatik" / "Manuel"
    second_peak_ratio: float | None = None  # pencere içindeki en büyük ikinci pik / ana pik


def _savgol5(y: np.ndarray) -> np.ndarray:
    if len(y) < 5:
        return y.astype(float).copy()
    k = np.array([-3, 12, 17, 12, -3], float) / 35.0
    ys = np.convolve(y, k, mode="same")
    ys[:2], ys[-2:] = y[:2], y[-2:]
    return ys


def estimate_noise(y: np.ndarray) -> float:
    """Ardışık farkların MAD'ından gürültü (RMS) tahmini; piklerden etkilenmez."""
    if len(y) < 4:
        return 1.0
    d = np.diff(y.astype(float))
    sigma = 1.4826 * np.median(np.abs(d - np.median(d))) / np.sqrt(2)
    return float(max(sigma, 1.0))  # sayım verisi: en az 1 sayım


def integrate(rt: np.ndarray, y: np.ndarray, start: float, end: float,
              mode: str = "Manuel", noise: float | None = None) -> Peak:
    """Verilen sınırlar arasında LabSolutions uyumlu entegrasyon."""
    if end < start:
        start, end = end, start
    start = float(max(start, rt[0]))
    end = float(min(end, rt[-1]))
    ys, ye = float(np.interp(start, rt, y)), float(np.interp(end, rt, y))
    inside = (rt > start) & (rt < end)
    xx = np.r_[start, rt[inside], end]
    yy = np.r_[ys, y[inside], ye]
    if end - start <= 0:
        return Peak(start, end, start, 0.0, 0.0, ys, ye, mode=mode)
    base = ys + (ye - ys) * (xx - start) / (end - start)
    corr = yy - base
    area = float(np.trapezoid(corr, xx * 60.0))
    i = int(np.argmax(corr))
    height = float(corr[i])
    pk = Peak(start, end, float(xx[i]), area, height, ys, ye, mode=mode)
    if noise is None:
        noise = estimate_noise(y)
    pk.sn = height / noise if noise > 0 else None
    pk.width_min = _width_at(xx, corr, i, 0.5)
    pk.asymmetry = _asymmetry(xx, corr, i)
    return pk


def _cross(xx, corr, i, level, direction):
    j = i
    while 0 < j < len(corr) - 1 and corr[j] > level:
        j += direction
    if corr[j] > level:
        return None
    k = j - direction
    if corr[k] == corr[j]:
        return float(xx[j])
    return float(xx[j] + (level - corr[j]) * (xx[k] - xx[j]) / (corr[k] - corr[j]))


def _width_at(xx, corr, i, frac):
    if corr[i] <= 0:
        return None
    lv = corr[i] * frac
    left, right = _cross(xx, corr, i, lv, -1), _cross(xx, corr, i, lv, +1)
    if left is None or right is None:
        return None
    return right - left


def _asymmetry(xx, corr, i):
    if corr[i] <= 0:
        return None
    lv = corr[i] * 0.1
    left, right = _cross(xx, corr, i, lv, -1), _cross(xx, corr, i, lv, +1)
    if left is None or right is None or xx[i] - left <= 0:
        return None
    return (right - xx[i]) / (xx[i] - left)


def detect_peak(rt: np.ndarray, y: np.ndarray, center: float, half_window: float,
                max_width: float = 0.6) -> Peak | None:
    """`center` ± `half_window` içinde en büyük piki bulur ve sınırlarını belirler.

    Sınır kuralı: tepe noktasından iki yana, düzleştirilmiş sinyal
    (a) baseline + max(2*gürültü, %1 yükseklik) seviyesine inene kadar veya
    (b) gerçek bir vadi (sonraki 3 nokta yükseliyor) bulunana kadar ilerlenir.
    """
    if len(rt) < 5:
        return None
    ys = _savgol5(y)
    noise = estimate_noise(y)
    win = np.where(np.abs(rt - center) <= half_window)[0]
    if len(win) == 0:
        return None
    # pencere içindeki yerel maksimumlar
    cand = [i for i in win if 0 < i < len(ys) - 1 and ys[i] >= ys[i - 1] and ys[i] >= ys[i + 1]]
    if not cand:
        cand = [int(win[np.argmax(ys[win])])]
    cand.sort(key=lambda i: ys[i], reverse=True)
    apex = cand[0]
    local = np.abs(rt - rt[apex]) <= max(0.5, max_width)
    base_level = float(np.percentile(ys[local], 10))
    amp = ys[apex] - base_level
    if amp <= 0:
        return None
    thr = base_level + max(2.0 * noise, 0.01 * amp)

    rise = max(2.0 * noise, 0.03 * amp)
    tail_level = base_level + 0.25 * amp

    half = max_width / 2
    lw = (rt >= rt[apex] - half) & (rt <= rt[apex])
    rw = (rt <= rt[apex] + half) & (rt >= rt[apex])
    side_floor = {-1: float(ys[lw].min()), +1: float(ys[rw].min())}

    def walk(direction):
        i_min = apex
        j = apex
        while True:
            j += direction
            if j < 0 or j >= len(ys) or abs(rt[j] - rt[apex]) > max_width / 2:
                return i_min
            if ys[j] <= thr:
                return j
            if j != apex and ys[j] <= side_floor[direction] + max(2.0 * noise, 0.01 * amp):
                return j
            if ys[j] < ys[i_min]:
                i_min = j
            elif ys[j] > ys[i_min] + rise:
                return i_min  # vadi: sinyal tekrar yükseliyor (komşu pik)
            # düz kuyruk: düşük seviyede ve sonraki 4 noktada anlamlı düşüş yok
            if ys[j] < tail_level:
                ahead = ys[j: j + 5 * direction: direction] if direction > 0 else ys[max(j - 4, 0): j + 1][::-1]
                if len(ahead) >= 3 and ys[j] - ahead.min() < 1.5 * noise:
                    return j

    left, right = walk(-1), walk(+1)
    pk = integrate(rt, y, float(rt[left]), float(rt[right]), mode="Otomatik", noise=noise)
    pk.rt = float(rt[apex]) if abs(pk.rt - rt[apex]) > 0.02 else pk.rt
    # ikinci pik (olası interferans) kontrolü: sınırların dışındaki adaylar
    others = [ys[i] - base_level for i in cand[1:] if rt[i] < rt[left] or rt[i] > rt[right]]
    if others:
        pk.second_peak_ratio = float(max(others) / amp)
    return pk
