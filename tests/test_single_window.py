"""tek_pencere_entegrasyon_spesifikasyonu.md — sentetik kromatogram testleri."""
import numpy as np
import pytest

from lcms_eval.integration import IntegrationParams, integrate_quantifier, integrate_window, usp_tailing

DT = 0.005
RT = np.round(np.arange(6.80, 7.45 + 1e-9, DT), 6)


def gauss(x, mu, sigma, h):
    return h * np.exp(-(x - mu) ** 2 / (2 * sigma ** 2))


def emg(x, mu, sigma, tau, h):
    dx = 0.0005
    xf = np.arange(x[0] - 0.5, x[-1] + 0.5, dx)
    c = np.convolve(np.exp(-(xf - mu) ** 2 / (2 * sigma ** 2)), np.exp(-np.arange(0, 10 * tau, dx) / tau))[:len(xf)]
    return np.interp(x, xf, c / c.max() * h)


def run(q, l, rt_q=RT, rt_l=RT, p=IntegrationParams()):
    quant = integrate_quantifier(rt_q, q, 7.10, p)
    qual = integrate_window(rt_l, l, quant.start, quant.end, p)
    return quant, qual, 100 * qual.area / quant.area, 100 * qual.height / quant.height


def test_1_symmetric_identical_window():
    quant, qual, ar, hr = run(gauss(RT, 7.10, 0.02, 1000), gauss(RT, 7.10, 0.02, 400))
    assert ar == pytest.approx(40.0, abs=0.5) and hr == pytest.approx(40.0, abs=0.5)
    assert (qual.start, qual.end) == (quant.start, quant.end)
    assert quant.edge == "" and quant.shoulder is None


def test_2_tailing_peak():
    quant, qual, ar, _ = run(emg(RT, 7.10, 0.02, 0.03, 1000), emg(RT, 7.10, 0.02, 0.03, 400))
    assert ar == pytest.approx(40.0, abs=0.5)
    # Not: σ=0.02, τ=0.03 EMG'nin gerçek USP T'si ≈ 1.43 (aşağıda yoğun, sıfır baz çizgili referans);
    # spesifikasyondaki "> 1.5" bu pik için matematiksel olarak sağlanmaz.
    dense = np.arange(6.5, 7.8, 0.0005)
    ref = emg(dense, 7.10, 0.02, 0.03, 1000)
    true_t = usp_tailing(dense, ref, int(np.argmax(ref)))
    assert true_t == pytest.approx(1.43, abs=0.02)
    assert quant.tailing == pytest.approx(true_t, abs=0.08) and quant.tailing > 1.3
    stronger, _, _, _ = run(emg(RT, 7.10, 0.02, 0.045, 1000), emg(RT, 7.10, 0.02, 0.045, 400))
    assert stronger.tailing > 1.5


def test_3_shoulder_on_quantifier():
    # Gerçek omuz (ana pike 2σ uzaklıkta): sınırlar içinde kalır, omuz ve oran farkı uyarısı üretir.
    quant, qual, ar, hr = run(gauss(RT, 7.10, 0.02, 1000) + gauss(RT, 7.14, 0.02, 500), gauss(RT, 7.10, 0.02, 400))
    assert quant.shoulder is not None and 7.12 <= quant.shoulder[0] <= 7.16
    assert 100 * abs(ar - hr) / ((ar + hr) / 2) > 25
    # Spesifikasyondaki 7.19 dk / 150: ana pike 4.5σ uzaklıkta, ayrık bir pik; vadi kuralı
    # pencereyi önce kapatır, ayrık pik alana katılmaz ve oran bozulmaz.
    q2, _, ar2, _ = run(gauss(RT, 7.10, 0.02, 1000) + gauss(RT, 7.19, 0.02, 150), gauss(RT, 7.10, 0.02, 400))
    assert q2.end < 7.17 and ar2 == pytest.approx(40.0, abs=2.0)


def test_4_sloped_background():
    bg = np.interp(RT, [7.00, 7.30], [100, 20])
    _, _, ar, _ = run(gauss(RT, 7.10, 0.02, 1000) + bg, gauss(RT, 7.10, 0.02, 400) + bg)
    assert ar == pytest.approx(40.0, abs=1.0)
    _, _, ar_q_only, _ = run(gauss(RT, 7.10, 0.02, 1000) + bg, gauss(RT, 7.10, 0.02, 400))
    assert ar_q_only == pytest.approx(40.0, abs=1.0)


def test_5_different_sampling_points():
    rt_l = RT + 0.002
    quant, qual, ar, _ = run(gauss(RT, 7.10, 0.02, 1000), gauss(rt_l, 7.10, 0.02, 400), rt_l=rt_l)
    assert (qual.start, qual.end) == (quant.start, quant.end)
    assert ar == pytest.approx(40.0, abs=0.5)


def test_6_manual_end_applies_to_qualifier():
    from lcms_eval.evaluate import AnalyteResult, Settings, set_quant_bounds
    from lcms_eval.method import AnalyteDef
    from lcms_eval.parser import Trace

    def tr(y, q3):
        return Trace("x", "MRM", 1, 1, "D+", 300.0, q3, RT, y, None, len(RT), RT[0], RT[-1], 1)
    a = AnalyteDef("1", "Test", "Target", 300.0, 100.0, 300.0, 50.0, 7.10, None, "", None, None)
    r = AnalyteResult(a, tr(gauss(RT, 7.10, 0.02, 1000), 100.0), tr(gauss(RT, 7.10, 0.02, 400), 50.0))
    set_quant_bounds(r, 7.04, 7.17, Settings())
    assert r.quant.end == pytest.approx(7.17) and r.qual.end == pytest.approx(7.17)
    assert r.qual.start == pytest.approx(7.04) and r.manual


def test_baseline_modes_and_clipping():
    y = gauss(RT, 7.10, 0.02, 1000) + 50
    lin = integrate_window(RT, y, 7.04, 7.16, IntegrationParams())
    zero = integrate_window(RT, y, 7.04, 7.16, IntegrationParams(baseline_mode="zero"))
    assert zero.area > lin.area and 50 < lin.base_start < 70     # 50 zemin + 3σ kuyruğu (3 nokta ortalaması)
    dip = y.copy()
    dip[(RT > 7.14) & (RT < 7.155)] -= 40          # baz çizgisinin altına inen bölge
    clipped = integrate_window(RT, dip, 7.04, 7.16, IntegrationParams())
    unclipped = integrate_window(RT, dip, 7.04, 7.16, IntegrationParams(clip_negative=False))
    assert clipped.area > unclipped.area


def test_window_edge_warning():
    p = IntegrationParams(search_window_min=0.05)
    quant = integrate_quantifier(RT, emg(RT, 7.10, 0.02, 0.05, 1000), 7.10, p)
    assert "bitiş" in quant.edge


def test_tail_plateau_cut_at_end_of_main_descent():
    """Ana pikten sonra alçak bir omuz/plato (ör. MDMB-BUTINACA, CH-PIATA): sınır platonun başında olmalı,
    platonun sonunda değil (kullanıcı düzeltmesi 08.12.2026). Kural kapalıyken (0) eski davranış: platoyu içerir."""
    q = gauss(RT, 7.10, 0.015, 10000) + gauss(RT, 7.15, 0.025, 800) + 20
    on = integrate_quantifier(RT, q, 7.10, IntegrationParams())
    off = integrate_quantifier(RT, q, 7.10, IntegrationParams(tail_slope_pct=0))
    assert off.end > 7.17                       # eski: omuzun sonuna kadar
    assert 7.13 <= on.end <= 7.155              # yeni: ana düşüşün bittiği yerde, omuzdan önce
    assert on.start == pytest.approx(off.start, abs=0.006)   # simetrik ön taraf değişmez


def test_tail_rule_keeps_clean_gaussian():
    """Temiz Gauss pikinde kural sınırı neredeyse değiştirmez (alan farkı < %1)."""
    q = gauss(RT, 7.10, 0.02, 5000)
    on = integrate_quantifier(RT, q, 7.10, IntegrationParams())
    off = integrate_quantifier(RT, q, 7.10, IntegrationParams(tail_slope_pct=0))
    assert on.area == pytest.approx(off.area, rel=0.01)
