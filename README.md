# LCMS Eval 0.1 — LC-MS/MS MRM hızlı değerlendirme

Shimadzu LCMS-8045 / LabSolutions ASCII **TXT** dosyalarını doğrudan okur (Excel'e çevirmeye gerek yok).
Her analit için quantifier ve qualifier MRM pikini otomatik bulur, entegre eder, iyon oranını hesaplar
ve analistin bakması gereken sonuçları renkle işaretler.

> Bu program analistin incelemesini destekler; valide metot veya laboratuvar kararının yerine geçmez.

## Tarayıcı sürümü (kurulum gerektirmez)
**https://spemrt.github.io/lcms-eval/**

TXT dosyalarını sayfaya sürükleyin veya *TXT yükle* ile seçin. Dosyalar yalnızca tarayıcınızda işlenir,
internete gönderilmez. Tarayıcı ve masaüstü sürümü aynı hesaplamayı yapar (sonuçlar birebir karşılaştırıldı).

## Masaüstü sürümü (Windows)
Yeşil **Code** düğmesi → **Download ZIP** ile indirin.
1. Python 3.11+ kurulu olmalı (python.org; kurulumda "Add to PATH" işaretli).
2. Klasördeki `BASLAT.bat` dosyasına çift tıklayın. İlk açılışta gerekli kütüphaneler kurulur.

Elle: `py -m pip install -r requirements.txt` ardından `py run_app.py`

## LabSolutions'tan dışa aktarım
File Conversion → Convert LabSolutions Data File to ASCII File → Output Items →
**MS Chromatogram (MC)** işaretli olmalı. Ayrıca **MS Quantitative Results** işaretlenirse program
LabSolutions'ın RT / sınır / alan değerlerini de okuyup karşılaştırır (mor kesikli çizgiler).

## Kullanım
1. **TXT Aç** (veya dosyaları pencereye sürükleyin). Birden çok dosya seçilebilir.
2. Soldan numune, tablodan analit seçin. Grafikte:
   * mavi = quantifier, turuncu = qualifier (aynı RT ekseninde),
   * gölgeli alanlar = entegre edilen pikler, ince çizgi = baseline,
   * mavi ve turuncu bantların kenarlarını **fareyle sürükleyerek** sınırları değiştirin;
     alan, RT ve iyon oranı anında güncellenir (Ent. sütununda "M" = manuel).
3. Düğmeler: *Otomatik entegre et* (manuel düzeltmeyi geri al), *Qual sınırı = Quant*,
   *Pik yok*, *Onayla ve sonraki* (**Enter**).
4. **Yalnız kontrol gerekenleri göster** ile sadece sarı/kırmızı satırlar listelenir.
5. **Seri özeti** sekmesi: numune × analit matrisi (alan, iyon oranı, RT veya Alan/ISTD).
   Çift tıklayınca o pik açılır.
6. **Excel'e Aktar**: Sonuçlar, Kontrol listesi, Alan/İyon oranı/RT matrisleri ve Ayarlar sayfaları.

İç standart: her analit metotta tanımlı iç standardına bağlıdır. Seçili analitin iç standart kartında
RT, alan, Alan/ISTD ve RRT görünür; tabloda "İç standarda göre grupla" / "İç standartları gizle" seçenekleri vardır.
İç standart piki yoksa bağlı analitlerde uyarı çıkar. Tarayıcı sürümünde iç standart, beklenen RT ve
beklenen iyon oranları **Metot** sekmesinden düzenlenip CSV olarak indirilebilir.

Renkler: yeşil = uygun, sarı = kontrol et, kırmızı = pik bulunamadı, mavi = analist onayladı, gri = analist "pik yok" dedi.

## Metot dosyası (`methods/*.csv`)
Excel ile düzenlenebilir. Program açılışta `methods` klasöründeki ilk CSV'yi yükler.

| Sütun | Açıklama |
|---|---|
| analyte, type | Ad (benzersiz) ve `Target` / `ISTD` |
| quant_q1, quant_q3 | Quantifier geçişi (TXT'deki etiketle aynı, ör. 337.1 / 105.1) |
| qual_q1, qual_q3 | Qualifier geçişi (yoksa boş) |
| expected_rt_min, rt_tolerance_min | Beklenen RT ve tolerans (tolerans boşsa Ayarlar'daki varsayılan) |
| internal_standard | ISTD'nin `analyte` adı |
| expected_ion_ratio_pct, ion_ratio_tolerance_pct | Beklenen oran (%) ve **bağıl** tolerans (ör. 20 → ±%20). Boşsa oran kontrolü yapılmaz. |

**Mevcut dosya TASLAKTIR**: geçişler 6 mL LabSolutions kantitatif tablosundan ve TXT içindeki event
gruplamasından çıkarıldı; beklenen iyon oranları boş. Kullanmadan önce metotla doğrulayın.

## Hesaplama
* Alan: başlangıç–bitiş arası doğrusal baseline, trapez integral, **intensity × saniye**
  (LabSolutions TIC pik tablosuyla aynı sınırlarda < %0.2 fark; `tests/test_core.py`).
* Otomatik sınır: tepe noktasından iki yana, sinyal baseline/gürültü seviyesine inene, vadiye
  ulaşana ya da düz kuyruğa girene kadar.
* Qualifier: quant RT ± 0.05 dk içinde bağımsız aranır (Ayarlar'dan "Qual'ı quant sınırlarıyla entegre et" seçilebilir).
* İyon oranı = qual alan / quant alan × 100.
* S/N = yükseklik / gürültü (RMS, ardışık farklardan robust tahmin).

## Uyarılar (QC)
Pik bulunamadı · RT sapması · düşük S/N · geniş pik · kuyruklanma · pencerede ikinci pik
(interferans/izomer) · qual bulunamadı · quant/qual RT farkı · iyon oranı tolerans dışı
(yalnız beklenen oran tanımlıysa) · ISTD alanı seri medyanından sapma (≥3 numune) ·
LabSolutions alanıyla fark (kantitatif sonuç dosyada varsa). Eşikler **Ayarlar** penceresinden değiştirilir.

## Testler
`py -m pip install pytest` → `py -m pytest tests`

## Güncelleme
* Kod veya `docs/` klasörü değiştiğinde GitHub Pages siteyi 1–2 dakika içinde kendiliğinden yeniden yayınlar
  (tarayıcıda **Ctrl+F5** ile yenileyin).
* Tarayıcı sayfası `web/app.html` ve `web/core.js` dosyalarından üretilir: `python build_web.py` → `docs/`.
* Sitenin açılışta yüklediği metot `docs/metot_taslak.csv` dosyasıdır. Metot sekmesinde yapılan düzenlemeler
  yalnızca o tarayıcıda saklanır; herkes için kalıcı olması için indirilen CSV'yi bu adla `docs/` klasörüne yükleyin.
* Laboratuvar verileri (TXT dosyaları) depoya konmaz (`.gitignore`). Veriye bağlı testler bu dosyalar yoksa atlanır.
