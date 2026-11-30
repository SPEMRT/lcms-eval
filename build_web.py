"""web/app.html -> docs/index.html (GitHub Pages). Örnek veri dosyası yayımlanmaz."""
from pathlib import Path
import shutil

root = Path(__file__).resolve().parent
head = ('<!doctype html><html lang="tr"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"></head><body>')
body = (root / "web" / "app.html").read_text(encoding="utf-8")
(root / "docs").mkdir(exist_ok=True)
(root / "docs" / "index.html").write_text(head + body + "</body></html>", encoding="utf-8")
for f in ("core.js", "metot_taslak.csv", "metot_drug_nps_TASLAK.csv"):
    shutil.copy(root / "web" / f, root / "docs" / f)
print("docs/ güncellendi")
