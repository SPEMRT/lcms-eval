"""Kalibrasyon eğrisi ve konsantrasyon — G/Ç'den bağımsız hesaplama.

Yanıt (LabSolutions iç standart yöntemi): y = analit alanı / iç standart alanı (iç standart yoksa alan).
Eğri: y = a1·x + a0 (doğrusal) veya y = a2·x² + a1·x + a0 (ikinci derece), ağırlıksız, 1/x veya 1/x².
Konsantrasyon: eğrinin tersi; numunede seyreltme faktörüyle çarpılır.
LabSolutions katsayılarıyla (y = 1st·x + Constant) konsantrasyon birebir doğrulanmıştır (Drug+NPS 0.5 ppb kalibratörü, 32 madde).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

LINEAR, QUADRATIC = "linear", "quadratic"
W_NONE, W_X, W_X2 = "none", "1/x", "1/x2"


@dataclass
class Curve:
    model: str
    weighting: str
    a2: float
    a1: float
    a0: float
    r2: float | None
    n: int
    xmin: float
    xmax: float
    points: list = field(default_factory=list)   # (ad, x, y, kullanıldı, geri_hesap, doğruluk%)

    def response(self, x: float) -> float:
        return self.a2 * x * x + self.a1 * x + self.a0

    def concentration(self, y: float) -> float | None:
        return inverse(self, y)


def _weights(xs, weighting):
    if weighting == W_X:
        return [1.0 / x if x > 0 else 0.0 for x in xs]
    if weighting == W_X2:
        return [1.0 / (x * x) if x > 0 else 0.0 for x in xs]
    return [1.0] * len(xs)


def _solve(A, b):
    """Küçük doğrusal sistem (Gauss eleme, kısmi pivot)."""
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(M[r][c]))
        if abs(M[p][c]) < 1e-300:
            return None
        M[c], M[p] = M[p], M[c]
        for r in range(n):
            if r != c:
                f = M[r][c] / M[c][c]
                for k in range(c, n + 1):
                    M[r][k] -= f * M[c][k]
    return [M[i][n] / M[i][i] for i in range(n)]


def fit(xs: list[float], ys: list[float], model: str = LINEAR, weighting: str = W_NONE) -> Curve | None:
    pts = [(x, y) for x, y in zip(xs, ys) if x is not None and y is not None
           and math.isfinite(x) and math.isfinite(y) and x >= 0]
    deg = 2 if model == QUADRATIC else 1
    if len(pts) < deg + 1 or len({p[0] for p in pts}) < deg + 1:
        return None
    X = [p[0] for p in pts]
    Y = [p[1] for p in pts]
    W = _weights(X, weighting)
    m = deg + 1
    A = [[sum(w * x ** (i + j) for w, x in zip(W, X)) for j in range(m)] for i in range(m)]
    b = [sum(w * y * x ** i for w, x, y in zip(W, X, Y)) for i in range(m)]
    c = _solve(A, b)
    if c is None:
        return None
    a0, a1 = c[0], c[1]
    a2 = c[2] if deg == 2 else 0.0
    yhat = [a2 * x * x + a1 * x + a0 for x in X]
    sw = sum(W)
    ybar = sum(w * y for w, y in zip(W, Y)) / sw if sw > 0 else 0.0
    ss_res = sum(w * (y - f) ** 2 for w, y, f in zip(W, Y, yhat))
    ss_tot = sum(w * (y - ybar) ** 2 for w, y in zip(W, Y))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else None
    return Curve(model, weighting, a2, a1, a0, r2, len(pts), min(X), max(X))


def inverse(curve: Curve, y: float) -> float | None:
    if y is None or not math.isfinite(y):
        return None
    if curve.model != QUADRATIC or abs(curve.a2) < 1e-15:
        return None if curve.a1 == 0 else (y - curve.a0) / curve.a1
    a, b, c = curve.a2, curve.a1, curve.a0 - y
    disc = b * b - 4 * a * c
    if disc < 0:
        return None
    roots = [(-b + s * math.sqrt(disc)) / (2 * a) for s in (1, -1)]
    # kalibrasyon aralığına en yakın, tercihen pozitif kök
    lo, hi = curve.xmin, curve.xmax
    return min(roots, key=lambda r: (r < 0, 0 if lo <= r <= hi else min(abs(r - lo), abs(r - hi))))


def accuracy_limit(x: float, xmin: float, normal_pct: float, lloq_pct: float) -> float:
    """En düşük kalibratörde (LLOQ) daha geniş sınır."""
    return lloq_pct if abs(x - xmin) <= 1e-12 * max(1.0, abs(xmin)) else normal_pct
