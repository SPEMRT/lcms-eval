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

İyon oranı (`iyon_orani_spesifikasyonu`): oran = qual / quant × 100 (alan; isteğe bağlı yükseklik).
Referans oran her seride, tipi **Kalibratör** olan numunelerin ortalamasıdır (blank, sıfır kalibratör,
integrasyonu başarısız olanlar ve "hariç" seviyeler katılmaz) ya da metotta sabit girilir.
Göreli tolerans varsayılan ±%30 (analit bazında değiştirilebilir; kademeli 2002/657/EC modu seçilebilir).
Karar: aralıkta PASS, dışında FAIL ("iyon oranı uyumsuz, doğrulanamadı"), hesaplanamıyorsa NA.
FAIL sonucu otomatik reddetmez; "Kontrol et" olarak analiste yönlendirir. Kalibratör oranlarının RSD'si
%20'yi aşarsa uyarı verilir. Numune tipi ve kalibratör seviyesi dosya adından tahmin edilir ve soldaki
panelden değiştirilebilir. Seri özeti sekmesinde analit başına referans, kalibratör oranları ve RSD listelenir.

Renkler: yeşil = uygun, sarı = kontrol et, kırmızı = pik bulunamadı, mavi = analist onayladı, gri = analist "pik yok" dedi.

## Metotlar, kalibrasyon ve konsantrasyon (tarayıcı sürümü)
1. **Metot:** Üstteki listeden seçin. Yeni metot için LabSolutions'tan o metotla işlenmiş bir enjeksiyonu
   **MS Quantitative Results** (ve mümkünse **MS Chromatogram (MC)**) işaretli TXT olarak dışa aktarıp
   **Metot TXT'den oluştur** ile yükleyin: madde adları, quantifier geçişleri, RT'ler, iç standartlar ve
   LabSolutions eğri katsayıları tablodan; qualifier'lar ham verideki event gruplamasından alınır. TXT'de MRM izi
   yoksa Metot sekmesindeki **Qualifier'ları yüklü ham veriden tamamla** kullanılır. Metotlar bu tarayıcıda
   saklanır; CSV olarak indirilebilir.
2. **1 · Kalibratör yükle:** Kalibratör TXT'lerini ekleyin; **Kalibrasyon** sekmesinde her birinin
   konsantrasyonunu ve birimi girin (dosya adından tahmin edilir).
3. **2 · Numune yükle:** Numune, blank ve spike TXT'leri.
4. Her madde için eğri: yanıt = alan / iç standart alanı (LabSolutions iç standart yöntemi; Drug+NPS kalibratöründeki
   LabSolutions konsantrasyonları bu tanımla ±0.0015 içinde yeniden üretildi). Doğrusal veya ikinci derece;
   ağırlıksız, 1/x, 1/x². Kalibratör geri hesap doğruluğu ±%15 (en düşük seviyede ±%20), R² ≥ 0.99, en az 5 nokta
   kontrol edilir; noktalar eğriden çıkarılabilir. Numune konsantrasyonu × seyreltme faktörü; aralık dışı uyarısı.

## Geri kazanım ve matrikse uygun iyon oranı referansı
* Spike'lı matriks numunesini **QC / Spike** yapın, sol panelde **eklenen konsantrasyonu** girin.
  Geri kazanım = (bulunan − blank matriks konsantrasyonu ortalaması) / eklenen × 100; kabul %70–120 (Ayarlar).
  Blank çıkarma Ayarlar'dan kapatılabilir.
* İyon oranı referansı: **MeOH kalibratör ortalaması** (varsayılan), **spike'lı matriks (QC/Spike) ortalaması**
  veya **sabit**. Ayarlar'dan tümü için, Metot sekmesinden madde bazında seçilir (`ion_ratio_reference_mode`:
  `calibrator_mean` | `spike_mean` | `fixed`; boşsa Ayarlar).

## Metot dosyası (`methods/*.csv`)
Excel ile düzenlenebilir. Program açılışta `methods` klasöründeki ilk CSV'yi yükler.

| Sütun | Açıklama |
|---|---|
| analyte, type | Ad (benzersiz) ve `Target` / `ISTD` |
| quant_q1, quant_q3 | Quantifier geçişi (TXT'deki etiketle aynı, ör. 337.1 / 105.1) |
| qual_q1, qual_q3 | Qualifier geçişi (yoksa boş) |
| expected_rt_min, rt_tolerance_min | Beklenen RT ve tolerans (tolerans boşsa Ayarlar'daki varsayılan) |
| internal_standard | ISTD'nin `analyte` adı |
| ion_ratio_reference_mode | `calibrator_mean` (serideki kalibratör ortalaması, varsayılan) veya `fixed` |
| expected_ion_ratio_pct | Sabit referans oran (%); yalnız `fixed` modunda kullanılır |
| ion_ratio_tolerance_pct | **Göreli** tolerans (30 → referansın ±%30'u); boşsa Ayarlar'daki varsayılan |
| ion_ratio_tolerance_mode | `fixed` veya `tiered` (2002/657/EC: >%50 ±20, %20–50 ±25, %10–20 ±30, ≤%10 ±50) |
| ion_ratio_basis | `area` (varsayılan) veya `height` |
| exclude_cal_levels | Referanstan hariç tutulacak kalibratör seviyeleri, `|` ile ayrılır (ör. `0.5 ppb`) |

**Hazır metot (Drug+NPS) TASLAKTIR**: LabSolutions `0.5 ppb kalb` TXT'sinden "Metot TXT'den oluştur" ile üretildi. Kullanmadan önce
metotla doğrulayın. Başka bir panel için kendi LabSolutions TXT'nizden yeni metot oluşturun.

## Hesaplama (tek pencere)
* **Sınırlar yalnız quantifier'da bulunur.** Savitzky–Golay (2. derece, 5/7 nokta; kapatılabilir) ile yumuşatılmış
  sinyalde, arama penceresindeki (beklenen RT ±0.20 dk) en yüksek gerçek pikin (ya da beklenen RT'ye en yakın pikin)
  apeksinden iki yana ilerlenir; sinyal, pikin iki yanında ayrı ölçülen **gerçek zeminin** (pik çekirdeği dışındaki
  sinyalin medyanı, o taraftaki sinyalin alt çeyreğiyle sınırlı) üstünde apeks yüksekliğinin %5'ine inince, bir vadi
  bulununca ya da pencere kenarına gelince durulur. Yumuşatılmış veri yalnız sınır tespiti için kullanılır.
* **Qualifier'da pik aranmaz.** Quantifier'ın başlangıç/bitişi ve baz çizgisi yöntemi aynen uygulanır
  (örnekleme noktaları farklıysa doğrusal interpolasyon). Manuel sınır değişikliği qualifier'a da yansır.
* **Baz çizgisi:** vadiden vadiye doğrusal (uç değerler sınır etrafındaki 3 noktanın ortalaması) veya sıfır;
  baz çizgisinin altı 0'a kırpılır. **Alan:** ham sinyal − baz çizgisi, trapez, **intensity × saniye**.
  **Yükseklik:** apeksteki (sinyal − baz çizgisi).
* LabSolutions karşılaştırması tek nokta uç değer ve kırpmasız modda yapılır (aynı sınırlarda < %0.2 fark).
* **Oranlar:** alan oranı (karar bu orana göre) ve yükseklik oranı (kontrol); ikisi arasındaki göreli fark
  %25'i aşarsa "olası girişim/omuz" uyarısı.
* Parametreler Ayarlar'dan; arama penceresi, sınır eşiği, yumuşatma ve baz çizgisi metot dosyasında analit
  bazında (`search_window_min`, `boundary_pct`, `smoothing_points`, `baseline_mode`) değiştirilebilir.

## Uyarılar (QC)
Tespit sınırının altında (S/N < 3) · LOQ altında (S/N < 10) · RT sapması · geniş pik · kuyruklanma (USP T > 2.0) ·
omuz olası · pik penceresi kesilmiş olabilir · pencerede ikinci pik (interferans/izomer) · qual tespit edilemedi ·
qual/quant apeks farkı > 0.02 dk · alan/yükseklik oranı farkı > %25 · iyon oranı tolerans dışı
(yalnız beklenen oran tanımlıysa) · ISTD alanı seri medyanından sapma (≥3 numune) ·
LabSolutions alanıyla fark (kantitatif sonuç dosyada varsa). Eşikler **Ayarlar** penceresinden değiştirilir.

## Testler
`py -m pip install pytest` → `py -m pytest tests`

## Güncelleme
* Kod veya `docs/` klasörü değiştiğinde GitHub Pages siteyi 1–2 dakika içinde kendiliğinden yeniden yayınlar
  (tarayıcıda **Ctrl+F5** ile yenileyin).
* Tarayıcı sayfası `web/app.html` ve `web/core.js` dosyalarından üretilir: `python build_web.py` → `docs/`.
* Sitenin açılışta yüklediği hazır metot `docs/metot_drug_nps_TASLAK.csv` dosyasıdır. Metot sekmesinde yapılan düzenlemeler
  yalnızca o tarayıcıda saklanır; herkes için kalıcı olması için indirilen CSV'yi bu adla `docs/` klasörüne yükleyin.
* Laboratuvar verileri (TXT dosyaları) depoya konmaz (`.gitignore`). Veriye bağlı testler bu dosyalar yoksa atlanır.
