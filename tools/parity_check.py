"""Python çekirdeği (lcms_eval) ile tarayıcı çekirdeğinin (web/core.js) aynı sonucu verdiğini kontrol eder.

Kullanım:  python tools/parity_check.py [metot.csv] [txt dosyaları...]
Metot verilmezse methods/opioid_benzo_method_TASLAK.csv kullanılır.
Dosya verilmezse sample_data/*.txt ve tests/fixture_*.txt kullanılır (depoda yoksa önce yükleyin).
Birkaç numune tipi senaryosu ve iki iyon oranı referans modu denenir. Node.js gerekir.
"""
import json
import math
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lcms_eval.evaluate import Settings, evaluate_sample, refresh_batch  # noqa: E402
from lcms_eval.method import load_method  # noqa: E402
from lcms_eval.parser import read_labsolutions_txt  # noqa: E402

DEFAULT_METHOD = ROOT / "methods" / "opioid_benzo_method_TASLAK.csv"


def py_dump(method, files, types, refmode, override=False):
    m = load_method(method)
    s = Settings(**({"ratio_reference_mode": refmode} if refmode else {}))
    srs = [evaluate_sample(read_labsolutions_txt(f), m, s) for f in files]
    for i, t in enumerate(types):
        if i < len(srs) and t:
            srs[i].sample_type = t
    for sr in srs:
        if sr.sample_type == "qc":
            sr.spike_conc = 0.05
    if override:  # madde başına konsantrasyon: her kalibratörde ilk hedef maddeye 0.7 × numune kons.
        tg = next(a for a in m.analytes if not a.is_istd)
        for sr in srs:
            if sr.sample_type == "cal" and sr.cal_conc:
                sr.conc_by_analyte = {tg.name: 0.7 * sr.cal_conc}
    refresh_batch(srs, s)
    return [{"t": sr.sample_type, "res": [{
        "a": r.analyte.name,
        "q": r.quant and [r.quant.area, r.quant.rt, r.quant.start, r.quant.end, r.quant.height, r.quant.tailing,
                          r.qual.area if r.qual else None],
        "ratio": r.ratio, "d": r.ion_decision, "conc": r.conc, "acc": r.cal_accuracy, "rec": r.recovery,
        "cv": r.curve and [r.curve.a1, r.curve.a0, r.curve.r2, r.curve.n], "st": r.status,
        "fl": sorted(f.code for f in r.flags)} for r in sr.results]} for sr in srs]


def close(x, y):
    if x is None or y is None:
        return x is None and y is None
    if isinstance(x, str):
        return x == y
    if isinstance(x, list):
        return len(x) == len(y) and all(close(u, v) for u, v in zip(x, y))
    return math.isclose(x, y, rel_tol=1e-7, abs_tol=1e-9)


def main():
    args = sys.argv[1:]
    method = Path(args.pop(0)) if args and args[0].lower().endswith(".csv") else DEFAULT_METHOD
    print("Metot:", method.name)
    files = args or sorted(str(p) for p in (ROOT / "sample_data").glob("*.txt")) + \
        sorted(str(p) for p in (ROOT / "tests").glob("fixture_*.txt"))
    if not files:
        print("TXT dosyası yok: sample_data/ klasörüne LabSolutions TXT'leri koyun.")
        return 1
    n = len(files)
    scenarios = [[""] * n, (["cal"] * max(1, n - 2) + ["qc", "blank"])[:n]]
    total_bad = 0
    for types in scenarios:
        for refmode, override in (("", False), ("spike_mean", False), ("", True)):
            env = dict(os.environ, TYPES=",".join(types), REFMODE=refmode, OVERRIDE="1" if override else "")
            js = json.loads(subprocess.check_output(["node", str(ROOT / "tools" / "js_dump.js"), str(method), *files], env=env))
            py = py_dump(method, files, types, refmode, override)
            bad = []
            for sj, sp in zip(js, py):
                for x, y in zip(sj["res"], sp["res"]):
                    for k in ("q", "ratio", "conc", "acc", "rec", "cv"):
                        if not close(x[k], y[k]):
                            bad.append((y["a"], k, x[k], y[k]))
                    if x["d"] != y["d"] or x["st"] != y["st"] or x["fl"] != y["fl"]:
                        bad.append((y["a"], "durum/uyarı", x["fl"], y["fl"]))
            total_bad += len(bad)
            print(f"tipler={','.join(t or '-' for t in types)} referans={refmode or 'varsayılan'}{' madde-kons.' if override else ''}: {len(bad)} fark",
                  *[f"\n  {b}" for b in bad[:3]])
    print("SONUÇ:", "AYNI" if total_bad == 0 else f"{total_bad} FARK")
    return 0 if total_bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
