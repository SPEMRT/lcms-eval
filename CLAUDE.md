# LCMS Eval — proje bağlamı ve devir notu

Bu dosya yeni bir Claude oturumunun kaldığı yerden devam etmesi için yazıldı. Önce bunu oku.

## Kullanıcı ve iletişim
- Adli toksikoloji laboratuvarı. Cihaz: **Shimadzu LCMS-8045**, yazılım: **LabSolutions**. Matriks: atık su (SPE, ör. MCX),
  kalibrasyon MeOH içinde. Asıl metot: **Drug+NPS** (45 madde; aşağıda). Eski Opioid+Benzo (6 mL deneme) metodu ve ona
  ait her şey 06.12.2026'da kullanıcı isteğiyle **tamamen kaldırıldı**; gerekirse kullanıcı kendi TXT'sinden yeniden oluşturur.
- **Türkçe** yaz. Kullanıcı yazılımcı değil: adım adım, sade, kısa anlat; kod ayrıntısına girme.
- Kullanıcı "şimdilik bir şey yapma / önce anlamak istiyorum" derse **kod değiştirme**, yalnız açıkla.
- Analist yalnız **ana iyonu (quantifier)** elle integre eder; ikincil iyon (qualifier) yalnız doğrulama içindir.
- Program LabSolutions'ın yerine geçmez; uyarılar analist incelemesini yönlendirir, sonucu otomatik reddetmez.

## Nerede ne var
- Depo: `SPEMRT/lcms-eval` (dal: `main`). **Tarayıcı sürümü (asıl kullanılan):** https://spemrt.github.io/lcms-eval/
  (GitHub Pages, `main` dalının `/docs` klasöründen). Push sonrası 1–2 dk'da yayınlanır; kullanıcıya **Ctrl+F5** dedirt.
- claude.ai'de özel bir kopya da var: https://claude.ai/artifact/8xgiPw8ZcBXZChoVxjcX2e (Artifact aracıyla `url`
  verilerek güncellenir; `web/app.html` + `core.js` + `metot_drug_nps_TASLAK.csv`).
- **Laboratuvar verisi depoya konmaz** (`.gitignore`: `sample_data/`, `tests/fixture_*.txt`, `web/ornek_*.txt`, `*.xlsx`).
  Yeni oturumda kullanıcıdan TXT'leri tekrar yüklemesini iste; `sample_data/` içine koy. Veriye bağlı testler
  `sample_data/drug_nps/0.5 ppb kalb_008.txt` dosyasını kullanır (yoksa atlanır; kullanıcı bu dosyayı sohbete ekleyebilir).

## Mimari
- `lcms_eval/` — **Python çekirdeği** (testler ve masaüstü sürümü bunu kullanır):
  `parser.py` (LabSolutions ASCII TXT), `integration.py` (pik bulma/entegrasyon), `ion_ratio.py`, `calibration.py`,
  `method.py` (metot CSV), `method_builder.py` (TXT'den metot), `evaluate.py` (numune × madde değerlendirme, seri
  düzeyi: `refresh_batch`), `export.py` (Excel), `gui.py` (PySide6 masaüstü; tarayıcı sürümünün gerisinde).
- `web/core.js` — **aynı çekirdeğin JavaScript karşılığı** (tarayıcı). `web/app.html` — arayüz (tek sayfa; canvas grafik,
  SheetJS ile Excel).
  **Ekran düzeni (06.12.2026, kullanıcı onaylı taslak):** İnceleme tek ekran, kaydırmasız: Numuneler (KAL/BLK-QC/NUM
  grupları, "n ⚠"/"n ✓") | Maddeler (sade 5 sütun: durum noktası, RT, oran %, S/N, kons.; ölçüt dışı kırmızı) | pik +
  altta küçük kalibrasyon eğrisi (seçili numune kırmızı ◆, kalibratör kırmızı halka) ve değerlendirme kutuları
  (kons., RT, iyon oranı, S/N, alan; sol şerit yeşil/sarı/kırmızı/gri). Diğer her şey sağ üstteki **☰ Diğer** menüsünde
  (Kalibratör konsantrasyonları, Kalibrasyon eğrileri, Seri özeti, Ayrıntılı sonuç tablosu = eski 19 sütun, Metot,
  Metot TXT/CSV, Ayarlar, Kullanım); `Esc` ana ekrana döner. Üstte **sarı şerit** (`renderCalWarn`): konsantrasyonu
  girilmemiş kalibratör, < `cal_min_points` seviye, bekleyen öneri (katsayı / 1/x). Numune tipi/seyreltme/spike:
  Numuneler kartının altındaki "Seçili numune ayarları". Bu değişiklik yalnız `app.html`; çekirdek aynı.
  Madde listesi varsayılan **iç standarda göre gruplu** (ISTD gri başlık satırı + girintili maddeler; `lcmseval.groupIstd`).
  Küçük kalibrasyon grafiğinde **noktaya tıklama** o kalibratörün pikini açar (`openPeak`), "← numuneye dön" ile geri.
  `python build_web.py` → `docs/index.html`, `docs/core.js`, `docs/metot_drug_nps_TASLAK.csv`.
- **Kural: Python ve JS çekirdeği birebir aynı sonucu vermeli.** Çekirdekte her değişiklik iki tarafa da yapılır ve
  `python tools/parity_check.py` ile doğrulanır ("SONUÇ: AYNI" olmalı). Testler: `python -m pytest -q tests`.
- Metot dosyası (sitede hazır gelir, `app.html` içindeki `BUILTIN`; kaldırılan `metot_taslak.csv` tarayıcıdan da
  silinir, `REMOVED`). Testler ve `parity_check.py` varsayılan olarak bunu kullanır:
  - `methods/drug_nps_metot_TASLAK.csv` (= `web/metot_drug_nps_TASLAK.csv`): laboratuvarın **asıl yeni metodu**
    (LabSolutions `Yesilay_Drug+NPS_20261026_Kinetex biphenyl`, 45 madde: amfetaminler, kokain, THC-COOH, ketamin,
    sentetik kannabinoidler, birkaç opioid). `0.5 ppb kalb_008.txt` (seviye 2, 27.10.2026) dosyasından
    `method_from_labsolutions` ile üretildi; JS sürümü birebir aynı CSV'yi veriyor. Veri: `sample_data/drug_nps/`.
    Bu metodun dosyaları için: `python tools/parity_check.py methods/drug_nps_metot_TASLAK.csv sample_data/drug_nps/*.txt`.
    Notlar: MDMA, Methedrone-d3, 4F-MDMB-BINACA metaboliti kaynakta Not Identified; Tramadol, MDMB-INACA,
    Benzoilecgonine-d3, THC-COOH D3 için qualifier izi yok; kannabinoidlerin kons. ~0.05 (adı 0.5 ppb) — kullanıcıya
    teyit edildi: 17 madde ×0.1 (`conc_factor`); fentanil/norfentanil iç standardı LabSolutions'ta 5F-MDMB-PICA-D5.
  - **`conc_factor` sütunu** (metot CSV): maddenin kalibratör/spike konsantrasyonu = girilen × katsayı (boş = 1).
    Python `AnalyteDef.factor`, JS `concFactor(a)`; kalibrasyon x'i, doğruluk ve geri kazanım bunu kullanır.
  - Drug+NPS verisi: `sample_data/drug_nps/kalibrasyon/` (56: 33 Standard L2–L10 = 0.5…50 ppb, 18 adet "5 ppb kalb"
    Unknown günlük kontrol, idrar/kan 10 ppb spike) ve `sample_data/drug_nps/atiksu/` (AS blank ×2, AS 2/5/10 ppb-x-y
    28.10 serisi, AS 2/5 ppb_x-y günlük). Değerlendirme raporu: https://claude.ai/artifact/EoFVKB3bvTES4B7yyJAijH
    Bulgular: 27.10'daki 10/30 ppb düşük → 02.11 tekrarları kullanıldı; 1/x en iyisi; JWH-210 doğrusal değil;
    4F-MDMB-BINACA metaboliti hiç yok; NNDMA ve ADB-4en-PINACA'da atık suda iyon oranı farklı (sabit referans önerildi,
    kullanıcı onayladı → metotta `fixed` %11.6 / %95.1; solvent kalibratörlerinde bu ikisi FAIL görünebilir);
    10 ppb kalb_001'de 5F-MDMB-PICA-D5 düşük. JWH-210 ve MDMA "YALNIZ TARAMA" (yalnız not; program yine kons.
    hesaplar). 4F-MDMB-BINACA metaboliti karışımda mı belirsiz (not eklendi).
  - **Madde başına konsantrasyon:** `SampleResult.conc_by_analyte` / JS `sr.concByAnalyte` (madde → kons.) varsa
    `nominal()` onu, yoksa numune kons. × `conc_factor` kullanır. Arayüz: Kalibrasyon sekmesinde "Madde başına
    konsantrasyonlar" tablosu (seviye × madde, Excel'den yapıştırma; `state.levelConc`, `syncConcOverrides`).
  - **Öneriler** (Kalibrasyon sekmesi): `suggest_conc_factors` / `suggestConcFactors` — LabSolutions `Conc.` /
    kalibratör kons. oranından yuvarlak katsayı (≥%40 kalibratör ±%35 içinde); "uygula" metoda kaydeder.
    Aralık ≥20 kat ve ağırlıksızsa 1/x önerisi. Öğrenci akışı: Metot TXT'den oluştur → Kalibratör yükle → öneriyi uygula.
  - LabSolutions `Sample Type` "0:Unknown" olan dosya adında "kalb" geçse de kalibratör sayılmaz (iki çekirdekte).
  - Hazır metotlar tarayıcıda `builtinOrig` ile tutulur: kullanıcı değiştirmediyse sitedeki yeni sürüm otomatik alınır. Tarayıcıda
  metotlar `localStorage`'da liste olarak tutulur; ayarlar `lcmseval.settings` (`_v: 3`).

## Doğrulanmış gerçekler (değiştirirken bozma)
- MC TXT: blok başına `m/z  N-NMS(D+)m/z Q1>Q3`; TIC(event) = Σ MRM(event) (±1). MIC'ler sıfır. Event 38/39'da yuvarlama
  kaynaklı tekrarlayan RT var (ortalama alma, sırala).
- **Alan** = başlangıç–bitiş arası doğrusal baz üzerinde trapez, **intensity × saniye**. LabSolutions MS Quantitative Results
  alanlarıyla aynı sınırlarda ortanca %0.2, en fazla %1 fark (Drug+NPS 0.5 ppb, 42 madde) (`LS_COMPAT`: uç değer tek nokta, kırpma yok).
- **Kalibrasyon yanıtı** = alan / iç standart alanı. Drug+NPS 0.5 ppb kalibratöründe LabSolutions konsantrasyonları LS
  katsayılarıyla ±0.0015 içinde yeniden üretiliyor (32 madde; `test_labsolutions_concentrations_reproduced`).
- `method_from_labsolutions(0.5 ppb kalb_008)` Drug+NPS metodunun geçiş/RT/ISTD alanlarını birebir üretiyor.
  Çok seviyeli eğri testleri kalibratörün hedef izlerini test içinde ölçekleyerek (ISTD sabit) yapılır.

## Şu anki davranış (kullanıcıyla kararlaştırıldı)
- **Tek pencere:** sınırlar yalnız quantifier'da bulunur; qualifier aynı pencerede ölçülür (ayrı pik araması yok).
  Grafikte yalnız ana iyon integrasyonu çizilir; turuncu qualifier yalnız eğri (doğrulama).
- **Sınır kuralı:** Savitzky–Golay(5) yumuşatma; apeks = ±0.20 dk arama penceresindeki en yüksek gerçek yerel maksimum;
  sınır = pikin iki yanında ayrı ölçülen **gerçek zemin** (apeks ± 2×FWHM dışındaki medyan, o taraftaki alt çeyrekle
  sınırlı) + **%5** × (apeks − zemin); ya da vadi; ya da pencere kenarı. Baz: vadiden vadiye doğrusal, uçlar 3 nokta
  ortalaması, baz altı 0'a kırpılır. Analist "pencere geniş" dediği için %3 → %5 ve zemine göre eşik yapıldı.
  **Kuyruk/omuz kesimi (08.12.2026, kullanıcı düzeltmeleri: MDMA, MDMB-BUTINACA, 4F-MDMB-BINACA, CH-PIATA bitişi geç):**
  apeksten dışa yürürken sinyal (zemine göre) apeksin `tail_level_pct` (%40) altındayken düşüş hızı iki adım üst üste
  en dik düşüşün `tail_slope_pct`'sinin (**%8**) altına inerse sınır orada (ana düşüşün bittiği yer). İki çekirdekte
  (`find_quant_window` / `findQuantWindow`), Ayarlar'da değiştirilebilir (0 = kapalı). 0.5 ppb kalb_008'de LS
  Start/End'e göre seçildi: %8'de yalnız geç biten 5 madde (AEME, MDMB-BUTINACA, NNDMA, CH-PIATA, Codeine) >0.01 dk
  kısalıyor, diğerleri aynı; |bitiş farkı| ort 0.0354 → 0.0328 dk (%10–15 erken bitenleri daha da kısaltıyor).
  Testler: `test_tail_plateau_cut_at_end_of_main_descent`, `test_tail_rule_keeps_clean_gaussian`.
- **İyon oranı** (`iyon_orani_spesifikasyonu`): qual/quant alan × 100; referans = serideki kalibratör ortalaması
  (veya spike'lı matriks ortalaması `spike_mean`, veya sabit); göreli tolerans ±%30 (kademeli 2002/657/EC seçilebilir);
  PASS/FAIL/NA. Tek kalibratörde "karar anlamlı değil" notu.
- **Kalibrasyon:** doğrusal (ikinci derece seçilebilir), ağırlıksız (1/x, 1/x²); doğruluk ±%15 (en düşükte ±%20),
  R² ≥ 0.99, ≥ 5 nokta. Numune konsantrasyonu × seyreltme. Kalibrasyon aralığı dışı (`CONC_HIGH`, `CONC_LOW`) yalnız
  **bilgi**: "Kontrol et" yapmaz, sarı vermez (kullanıcı kararı 06.12.2026; iki çekirdekte).
- **Geri kazanım:** QC/Spike: (bulunan − blank matriks ortalaması) / eklenen × 100, kabul %70–120.
- **Numune tipi dosya adından tahmin EDİLMEZ (tarayıcı, kullanıcı kararı 08.12.2026):** "1 · Kalibratör yükle" =
  kalibratör (LS "Unknown" olanlar yine numune), "2 · Numune yükle"/sürükle-bırak = hep numune. Blank/QC/kalibratörü kullanıcı
  ☰ Diğer → **Numune tipleri** sayfasında verir (`renderTypes`, `setType`; kutucuk + Shift ile çoklu seçim, "… yap"
  düğmeleri; kal./spike kons. boşsa addaki değer öneri olarak yazılır). Yüklemeden sonra sarı şeritte hatırlatma
  (`state.typesPending`). Çekirdekteki `guessSampleType`/`guess_sample_type` parity/testler için duruyor; app.html
  yükleme sonrası tipi ezer. Masaüstü (`gui.py`) hâlâ tahmin ediyor.
- **Pik grafiği:** yalnız programın integrasyonu (düz mavi, sürüklenebilir) + noktalı beklenen RT. LabSolutions sınırları
  (mor kesikli) yalnız "LabSolutions sınırları" kutucuğuyla (varsayılan kapalı, `lcmseval.showLs`). Kullanıcı
  başta maviyi LS, kesikliyi program sanmıştı; açıklandı. "Sınırlar LabSolutions'tan farklı" (`LS_BOUNDS`, zaten bilgi düzeyi) değerlendirme
  listesinde gösterilmiyor (kullanıcı isteği 08.12.2026; yalnız app.html filtresi, çekirdek aynı).

## Açık konular
- Birden fazla qualifier çekirdekte desteklenir ama metot/arayüz tek qualifier.
- Masaüstü sürümünde metot listesi, Kalibrasyon sekmesi, geri kazanım paneli yok (yalnız tarayıcıda).

## Sıradaki işler (kaldığımız yer)
**Son durum (06.12.2026 akşamı):** PR #1–#4 birleştirildi ve yayında (çalışma düzeni = PR; tek ekran inceleme +
☰ Diğer menüsü + sarı kalibrasyon şeridi; ISTD gruplaması; küçük eğride noktaya tıklayınca pik; `CONC_HIGH` yalnız bilgi;
eski Opioid+Benzo metodu tamamen kaldırıldı, testler Drug+NPS 0.5 ppb kalibratörüne taşındı: 42 geçti).
Kullanıcı dosyaları **sohbete ek olarak** gönderebiliyor (`/root/.claude/uploads/<id>/...`); gelen TXT'yi
`sample_data/drug_nps/` altına kopyala (testler `sample_data/drug_nps/0.5 ppb kalb_008.txt` bekler).
**A. Madde odaklı inceleme ekranı — YAYINDA (PR #6, #7 birleşti):**
Taslak: `taslaklar/madde_odakli_taslak.html`. Uygulama yalnız `web/app.html` (çekirdek aynı; parity AYNI).
Üstte "Numuneye göre / Maddeye göre" düğmesi (`setMode`, `lcmseval.reviewMode`). Maddeye göre: `#anCard` madde listesi
(ISTD gruplu, "bulunan/numune", "n ⚠"/✓) | `#gridCard` küçük pik kutuları (`renderByAnalyte`, `boxHtml`, `drawBoxes`;
kalibratörler üstte, varsayılan **tek satır**, "tümünü göster" ile açılır, `lcmseval.calOneRow`; filtre Tümü/Kontrol
bekleyen/Pik olan/Pik yok, kalibratörlere uygulanmaz; y ölçeği en düşük kalibratör tepesinin %30'undan küçük değil) |
sağda mevcut büyük pik + kalibrasyon + değerlendirme (**elle integrasyon burada**, sınır sürükleme aynı).
Kullanıcı kararları (06.12.2026): kutularda ek değer yok, yalnız **ISTD alanı kalibratör ortalamasının %50'sinin
altındaysa** kutuda "⚠ ISTD %x" (`ISTD_LOW_PCT`, yalnız arayüz). Toplu işlem (önerilen biçimde uygulandı, kullanıcı
henüz açıkça teyit etmedi): "pik olmayanları negatif kapat" (kalibratör hariç; quant yok veya S/N < `min_sn_detect`)
ve "tüm ölçütleri geçenleri onayla" (status Uygun); ikisi de listeli onay kutusu ister, son toplu işlem geri alınır;
Excel "Sonuçlar"da yeni **Onay** sütunu (`approvalTxt`: toplu onay / toplu negatif / tek tek onay / analist: pik yok).
Enter → maddede sıradaki bekleyen kutu, madde bitince sıradaki bekleyen madde; ←→ kutu, ↑↓ madde.
**08.12.2026:** kutularda sol üstte işaret kutucuğu (`state.checked`, `toggleCheck`, Boşluk tuşu); alt çubukta
"İşaretli n kutu: Pik yok / tanımlanmadı · Onayla · İşaretleri kaldır" (geri alınabilir; Excel Onay = toplu negatif / toplu onay). Sağda büyük açık olan kutu durum rengiyle kalın çerçeve
(yeşil uygun/onaylı, kırmızı kontrol, gri negatif) + "sağda açık ▶" etiketi (yalnız CSS). Kutu alt satırı iki satır: "RT · S/N" ve
"oran x · sapma ±y%" (beklenen/referans orandan göreli sapma `r.ion.deviation`; tooltip: beklenen oran + kabul aralığı).
Beklenen RT çizgisi küçük kutularda ve büyük grafikte **kırmızı kesikli** (kullanıcı isteği 08.12.2026).
**Otomatik pik yok (kullanıcı isteği 08.12.2026, yalnız app.html; çekirdek aynı):** Ayarlar'da `auto_neg_ratio_pct` (40), `auto_neg_rt_pct` (1), `auto_neg_conc_lt` (0.01); 0 = kapalı (`AUTO_DEFAULTS`, `lcmseval.settings` ile saklanır). Kalibratör/iç standart, onaylı (`reviewed`), manuel ve geri alınmış (`keepAuto`) sonuçlar hariç; |iyon oranı sapması| ≥ %40, |RT − beklenen|/beklenen ≥ %1 veya kons. < 0.01 (eksiler dahil) → `markedAbsent` + `autoAbsent {short,long}`. Tüm `C.refreshBatch` çağrıları arayüzde `refreshBatch()` üzerinden: eski otomatik kararları açar, seriyi hesaplar, kuralları yeniden uygular (sürüklerken uygulanmaz). Kutuda "oto. neg." + "oto: oran +90%"; panelde neden; Excel Onay = "otomatik pik yok: …"; "Pik yok" düğmesi geri alır, onay analist kararı yapar (`adoptAuto`). CLAUDE.md ilkesi ("sonucu otomatik reddetmez") kullanıcı isteğiyle bu kurallar için esnetildi; kapatılabilir.
**İkincil iyon gürültülü uyarısı (kullanıcı isteği 08.12.2026, yalnız app.html):** `qualNoise(r)`: zemin (qual baz ortalaması) / net qual yüksekliği ≥ `qual_noisy_bg_pct` (%50) veya qual S/N < `qual_noisy_sn` (10); ana iyonda pik yoksa (S/N < tespit) ve otomatik negatifte gösterilmez. Kutuda üçüncü satır "⚠ 2. iyon gürültülü" (tooltip: zemin / net pik = %x, S/N), panelde uyarı satırı. Durumu değiştirmez (yalnız uyarı). 0.5 ppb kalb_008'de yalnız ADB INACA, Methedrone-d3, 4F-MDMB-BINACA metaboliti, MDMA yakalanıyor.
**Çalışmayı kaydet / aç (kullanıcı onaylı taslak `taslaklar/calisma_kaydet_taslak.html`, 08.12.2026; yalnız app.html):** üstte "📂 Çalışmayı aç" (`#sessInput`, .lcms; sürükle-bırak da) ve "💾 Çalışmayı kaydet" (`saveSession`): gzip'li JSON (`CompressionStream`), `format: "lcms-eval-calisma"`, v1: ham TXT (`sr.rawText`, yüklemede saklanır), tip/kal.kons./seyreltme/spike, `levelConc`, sonuç başına karar (`bounds` elle sınır, `absent` (otomatik olmayan), `reviewed`, `bulkApproved`, `bulkAbsent`, `keepAuto`, `calExcluded`), metot CSV metni, ayarlar, ekran (mod/madde/numune). Chrome/Edge'de `showSaveFilePicker`, yoksa indirme. Açarken özet + onay diyaloğu (`#sessDlg`); **dosyadaki ayarlar ve metot** kullanılır (kullanıcı kararı): metot listede aynı ad+aynı içerikle yoksa "… (çalışma dosyasından)" adıyla eklenir. `state.dirty` (`markDirty`, refreshBatch ve onayda) → "● kaydedilmemiş değişiklik var" + `beforeunload`. 101 gerçek dosya: kayıt 3.2 sn / 18 MB, açma 3.4 sn.
**Kalibrasyon ayıklama önerisi (kullanıcı onaylı taslak `taslaklar/kalibrasyon_ayiklama_taslak.html`, 12.12.2026; yalnız app.html):** tekrarlar = aynı şişeden yeniden enjeksiyon, eğride ayrı nokta. `calSuggestFor(a)`: (1) ≥3 tekrarlı seviyede ISTD alanı ortancadan ±`cal_istd_rep_pct` (%30) farklı tekrar; (2) geri hesap sapması/sınır oranı en büyük nokta teker teker çıkarılır, eğri yeniden kurulur. Sınırlar: seviyede ≥ `cal_min_reps` (2; 1 = kırmızı uyarı), noktaların ≥ `cal_keep_pct` (%75), ≥ `cal_min_levels` (5) seviye; sağlanamazsa "kabul edilemez", öneri yok. Seviye RSD > `cal_rep_rsd_pct` (%15) uyarı. R² kullanılmaz. `r.calAuto {why,short,by}`, elle değişiklik `r.calManual`; `cal_auto_apply` (kapalı) yüklemede uygular. Sarı şerit + Kalibrasyon sayfasında `#calSugBox`, kırmızı ✕, seviye başlıklı tablo; Excel "Kalibrasyon" sayfasında çıkarılan noktalar + kural. Çalışma dosyasına kaydedilir. Test: sentetik 6 seviye × 4 tekrar (`_v:3` ayarla 1/x).
**Hız (100 numune):** JS parser'da sade sayı satırları için hızlı yol (`SIMPLE_NUM`; okuma ~%60 hızlı, çıktı birebir aynı), yüklemede "Dosyalar okunuyor n/N" ilerlemesi, sürükleme kare başına bir kez, Enter'da yalnız ilgili kutu yenilenir. 100 kopya gerçek dosyada yükleme 3.9 → 2.6 sn; madde değiştirme/onay ~0.1–0.15 sn.
Masaüstü (`gui.py`) sürümüne eklenmedi. Test: sentetik TXT'lerle Playwright (Türkçe adlı dosyalarda `setInputFiles`
yol yerine buffer ver; yoksa sessizce atlanıyor).
Önerilen diğer özellikler (kullanıcıya sunuldu, sıra: madde odaklı + toplu işlem önce): seri kabul paneli (kalibrasyon,
QC, blank, ISTD tek bakışta), ISTD/taşınma uyarıları, Excel'de "yalnız pozitifler" özeti.
0. **06.12.2026:** kullanıcının gönderdiği `0.5 ppb kalb_008.txt` (çıktı 30.11.26) incelendi: bölümler Header, File
   Information, Sample Information (Sample Type 1:Standard, **Level 2**), Original Files (metot/batch yolu), MS Quantitative
   Results, MS Chromatogram — **girilen seviye konsantrasyonları yok** (yalnız hesaplanan Conc.). Kullanıcıdan Output Items
   listesinde Compound Table / Calibration Curve / Method benzeri seçenek araması istendi; yoksa Excel'den yapıştırma.
   Dosya yükleme bu oturumda sohbete ek olarak çalıştı (`/root/.claude/uploads/...`).
   **Bekleniyor:** kullanıcı LabSolutions ASCII çıktısında kalibrasyon/madde tablosu (Compound Table, Calibration Curve
   vb.) seçeneğini işaretleyip bir kalibratör TXT'si gönderecek. İçinde seviye başına **girilen** konsantrasyonlar
   varsa: parser'a o bölümü ekle (iki çekirdek), `suggest_conc_factors` yerine doğrudan madde × seviye
   konsantrasyonunu kullan (Kalibrasyon sekmesindeki tablo bundan dolsun). Şu an Conc. (ölçülen) değerden tahmin ediliyor.
   Ayrıca onay bekleyen: Drug+NPS için madde başına `boundary_pct` (çoğu %0.5–2; analist sınırlara en yakın).
1. **Kullanıcı çok sayıda yeni TXT aldı** (kalibratörler 6 nokta, numuneler; LabSolutions Output Items:
   ☑ MS Chromatogram(MC) ☑ MS Compound Quantitative Results ☑ Data File Properties; TIC/MIC zararsız).
   Adım adım ilerle: (a) dosyaları `sample_data/` içine al, yapıyı ve adlandırmayı kontrol et; (b) birinden
   "Metot TXT'den oluştur" ile metot üret, taslakla karşılaştır; (c) kalibrasyon eğrilerini ve LabSolutions
   sonuçlarıyla (aynı geçiş, aynı sınır) alan/RT/konsantrasyon karşılaştırmasını raporla.
2. **Analistin elle integrasyonu ile otomatik sınırları karşılaştır** (MS Quantitative Results'taki Start/End);
   madde bazında en uygun `boundary_pct`'yi öner, onaylanırsa metot CSV'sine yaz.
3. **Yöntem geliştirme geri kazanım tablosu** (tasarım onaylandı, henüz yapılmadı): "Geri kazanım" sekmesi; numune
   başına tip, SPE öncesi eklenen konsantrasyon, grup (SPE yöntemi), tekrar no — dosya adından tahmin + Excel'den
   kopyala-yapıştır; yalnız uygun pikler (S/N ≥ 10, iyon oranı PASS, RT toleransta, "pik yok" değil) ortalamaya girer;
   Excel: özet (madde × grup × seviye: n uygun/toplam, ort. %, SD, RSD, durum %70–120 & RSD ≤ %20), detay (dahil/hariç
   nedeni), pivot. **Önce kullanıcıdan gerçek dosya adı örnekleri iste** (grup/seviye/tekrar adda nasıl geçiyor).

## Çalışma düzeni
- Değişiklik sonrası: `python -m pytest -q tests` → `python tools/parity_check.py` → `python build_web.py` →
  (gerekirse Playwright ile tarayıcıda dene) → commit (Türkçe mesaj) → **ayrı dala push + çekme isteği (PR)**.
- **`main`'e doğrudan push yapma** (kullanıcı kararı, 06.12.2026). Her değişiklik `claude/<konu>` dalında, Türkçe
  başlık/açıklamalı bir PR olarak açılır; kullanıcıya PR bağlantısı verilir. Açıklamada sade dille: ne değişti, neden,
  test/parity sonucu, sitede nasıl görüleceği. Kullanıcı GitHub'da "Merge pull request" ile onaylar; birleştirme sonrası
  Pages yayınını kontrol et (`gh api repos/SPEMRT/lcms-eval/actions/runs`) ve Ctrl+F5 dedirt.
- Tarayıcı testi: `docs/` içeriğini geçici bir klasöre kopyala, `python -m http.server`, Playwright ile aç.
  cdnjs bu ortamda engelli olabilir: SheetJS'i `npm pack xlsx@0.18.5` ile alıp `page.route` ile sun.
