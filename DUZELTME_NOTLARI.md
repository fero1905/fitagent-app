# FitAgent: Groq 429 düzeltmesi ve yeni özellikler (23 Aralık 2026)

**Gerçek Groq API ile hiçbir test yapılmadı.** Çalışma ortamından `api.groq.com` adresine erişilemiyor. Aşağıdaki bütün Groq testleri taklit (mock) yanıtlarla yapıldı.

**Önce şunu kontrol et:** Gönderdiğin logda `prompt=workout-agent-v3` yazıyor, ama yüklediğin ZIP'teki kod `workout-agent-v2` yazdırıyor. Bilgisayarında ZIP'tekinden farklı (daha yeni) bir kod çalışıyor olabilir. Bu düzeltmeler ZIP'teki koda göre yapıldı; dosyaları kopyalamadan önce yedek al.

## 1. Kök nedenler

### 429 hatası (güçlü çıkarım, senin hesabında doğrulanmadı)
`qwen/qwen3.8-27b` için hesapta büyük olasılıkla ayrı bir **dakikalık çıktı token limiti (OTPM) ≈ 1000** var.

- İlk istek `max_completion_tokens=1024` ayırıyordu. 1024 > 1000 olduğu için Groq daha ilk çağrıda reddediyordu.
- `token_remaining=8000` yanıltıcıydı: bu başlık yalnız toplam TPM'i gösterir.
- Groq belgeleri bazı kuruluşlarda ayrı ITPM/OTPM limiti olabileceğini söylüyor: https://console.groq.com/docs/rate-limits
- 1000 rakamı başkalarının kayıtlı hata mesajlarından geliyor, örneğin: https://github.com/keptinventory/kept/blob/main/apps/server/src/ai/pacing.test.ts

Doğrulamak için: https://console.groq.com/settings/limits sayfasında TPM değerinin üzerine gel ("in / out" ayrımı görünür) veya yeni `groq_quota` log satırına bak.

### Koddan doğrulanan hatalar
1. OTPM hatası logda `limit_type=tpm` görünüyordu ("output tokens per minute" metni "tokens per minute" ifadesini de içeriyor).
2. 429'da hiç bekleyip tekrar deneme yoktu; `Retry-After` mobil uygulamaya iletilmiyordu.
3. Tek plan için arka arkaya birkaç model çağrısı yapılıyor, her biri 1024-2048 çıktı token'ı ayırıyordu.
4. Ham profil notu modele gönderiliyordu.
5. Not yorumlama hataları: "belki" bel kısıtı, "kolay" kol tercihi sayılıyordu; "omzum" ve "bileğim" tanınmıyordu; yalnız "squat istemiyorum" yazmak filtre uygulamıyordu; "bacak çalışmak istemiyorum" bacak tercihi sayılıyordu.
6. Dizi çok büken 4 hareket katalogda `knee_flexion` etiketi taşımıyordu.
7. ZIP'teki prompt dosyası, kodda bulunmayan bir protokolü anlatıyordu. Değişiklik yapmadan önce 5 backend testi başarısızdı.

**Tek linkle yayınlama** için `YAYINLAMA.md` dosyasına bak.

## 2. Ne değişti

- **Haftalık plan artık normalde tek model çağrısı.** Arama ve doğrulama sunucuda yapılıyor. Geçersiz yanıtta en fazla 2 düzeltme çağrısı var.
- Her istek en fazla 900 çıktı token'ı ayırıyor (`GROQ_MAX_OUTPUT_TOKENS`).
- Kısa 429 beklemeleri ve 500/502/503 hataları sınırlı sayıda tekrar deneniyor. Günlük limit, kimlik hatası ve zaman aşımı tekrar denenmiyor.
- Diz, bel, omuz, el bileği, ayak bileği, zıplama, hamle ve squat kısıtları sunucuda zorunlu filtre. Tanınmayan bir ağrı/sakatlık ifadesinde plan üretilmiyor, açık hata veriliyor.
- Mobil uygulama bekleme süresini, günün odağını, gerekçesini ve plan özetini gösteriyor.
- Veritabanında mevcut tablolar değişmedi; yalnız ağrı bölgeleri için yeni bir tablo (`workout_pain_areas`) otomatik eklenir.

### Yeni özellikler
- **Birden fazla profil:** Ana ekranda profil isimleri ve "+ Yeni profil" var. Her profil ayrı bir anonim oturumdur; planı, takibi ve ağrı kayıtları kendine aittir. Eski tek profilin ilk açılışta listeye eklenir. Profil silme yoktur.
- **Oturum süresi:** Her kullanımda yenilenir; varsayılan 365 gün. `backend\.env` içinde `SESSION_DAYS=30` yazıyorsa `365` yap; yoksa 30 gün hiç kullanılmayan profil açılmaz.
- **Sade ekranlar:** Açıklama metinleri kaldırıldı. Özet ekranı ana ekranla birleşti.
- **Sağlık soruları:** Profile yedinci adım eklendi. İşaretlenen bölgeleri (diz, bel, omuz, el bileği, ayak bileği, boyun, dirsek, kalça) zorlayan hareketler plana alınmaz. Kalp, tansiyon veya hamilelik işaretlenirse (ya da notta yazılırsa) plan üretilmez ve revizyon yapılmaz; "doktoruna danış" denir. Daha önce oluşturulmuş planlar görünmeye devam eder.
- **Ağrı bölgesi:** Antrenman sonrası "Neresi ağrıdı?" sorulur. Seçilen bölgeler 28 gün boyunca yeni planlarda korunur. Planda "Korunan bölgeler" kartı görünür.
- **33 yeni hareket** (toplam 86) ve her hareket için iki karelik çizim. Plan ekranında her hareketin yanında küçük hareketli çizim görünür; **+** ile büyüğü ve açıklaması açılır. Telefonda "animasyonları azalt" ayarı açıksa çizim hareket etmez. Çizimler `scripts/draw_exercises.py` ile üretildi.
- **Değerlendirme betiği:** `backend/evaluation/evaluate.py`.

## 3. Değişen dosyalar

`fitagent-degisiklikler-6.zip` ilk ZIP'ine göre değişen **bütün** dosyaları içerir; önceki paketleri ayrıca uygulaman gerekmez. Dosya listesi için ZIP'e bak. Ana parçalar:

- `backend/app/`, `backend/data/exercises.json`, `backend/prompts/`, `backend/tests/`, `backend/evaluation/`
- `src/`, `tests/`, `assets/exercises/` (172 çizim), `scripts/draw_exercises.py`

`test_agent.py` içinden `test_ai_authors_schedule_and_structured_preferences` testi **silindi**: kodda olmayan protokolü test ediyordu. Eski araç döngüsü testleri, o döngüyü hâlâ kullanan akışa yönlendirildi. Katalog büyüdüğü ve profil iki yeni alan aldığı için birkaç mevcut testin beklentisi güncellendi.

## 4. Test sonuçları

| Kontrol (Linux, Python 3.12) | Önce | Sonra |
|---|---|---|
| Backend (pytest, Groq taklit) | 226 geçti, 5 başarısız | 287 geçti |
| Mobil (`npm test`) | 58/58 | 63/63 |
| TypeScript | geçti | geçti |
| ESLint | | geçti (Linux'ta temiz `npm ci` ile) |
| Android paketleme (`expo export`) | | geçti |

Taklit testlerde istek girdisi yaklaşık 4.500-4.700 karakter.

Yeni ekranlar tarayıcıda (web derlemesi, kural tabanlı plan) baştan sona denendi: profil, plan, çizim, ağrı kaydı ve sonraki planın o bölgeyi koruması. **Telefonda deneme yapılmadı.** Eski veritabanının bir kopyası yeni kodla açıldı; kayıtlı profiller ve planlar okunabiliyor.

## 5. Sınırlamalar

- OTPM 1000 ise dakikada yaklaşık **bir** plan üretilebilir. Hemen ikinci deneme 429 alabilir.
- Plan revizyonu hâlâ çok adımlı model döngüsü kullanıyor; bu limitte bekleyebilir veya 429 alabilir.
- 900 token'ın uzun Türkçe yanıtlara yetip yetmediği gerçek modelle ölçülmedi. Kesilen yanıt daha kısa olacak şekilde yeniden isteniyor, ama bu çağrı da dakikalık limite takılabilir.
- 3 günden uzun haftalarda en fazla 3 farklı seans dönüşümlü tekrar ediyor. Seansta en fazla 6 hareket olduğu için 60 dakikalık AI planı 60 dakikadan belirgin kısa olabilir.
- Not yorumlama anahtar kelimeye dayanıyor; her ifade anlaşılmaz. Güvenilir yol sağlık sorularındaki seçimlerdir. Listede olmayan durumlar (ör. diyabet, astım) sorulmuyor. Uygulama tıbbi değerlendirme yapmaz.
- Hangi hareketin hangi bölgeyi zorladığı, yeni 33 hareketin açıklamaları ve çizimler **bir fizyoterapist veya antrenör tarafından kontrol edilmedi**. Teslimden önce birine baktır.
- Çizimler basit çubuk figürlerdir; doğru tekniği öğretmek için yeterli sayılmamalı.
- Birden çok bölge seçilince seçenek azalır (diz + omuz + bel için evde ekipmansız 10 hareket kalır).

- Profiller sunucunun adresine bağlıdır. Bilgisayarının IP adresi değişirse kayıtlı profiller açılmaz; veriler silinmez, eski adres geri gelince açılır.
- Profil listesi yalnız bu cihazdadır. Uygulama silinirse profillere erişilemez.

## 6. Ayarlar

`backend\.env` dosyanı silme veya üzerine yazma. İçinde şunları güncelle (anahtarın aynen kalsın):

```
GROQ_MODEL=qwen/qwen3.8-27b
GROQ_MAX_OUTPUT_TOKENS=900
GROQ_MAX_RETRIES=2
GROQ_MAX_RETRY_WAIT_SECONDS=30
SESSION_DAYS=365
```

Senin ZIP'indeki `backend\.env` hâlâ `openai/gpt-oss-20b` yazıyor.

### Güvenlik
Gönderdiğin ZIP'te gerçek Groq anahtarı üç yerde duruyor: `backend\.env`, kökteki `.env` ve `.expo\dev\logs\start.log`.

- Kökteki `.env` dosyasından `GROQ_API_KEY` satırını sil. Backend onu okumuyor, ama Expo loga yazıyor.
- `.expo\dev\logs` klasörünü sil.
- Projeyi paylaştıysan veya teslim edeceksen Groq Console'dan anahtarı yenile.

## 7. Backend (Windows PowerShell)

Yedek al ve değişiklik paketini projenin üzerine aç:

```powershell
cd C:\Users\ferod\Desktop
robocopy fitagent-main fitagent-yedek /E /XD node_modules .venv .expo
Expand-Archive -Force "$HOME\Downloads\fitagent-degisiklikler-6.zip" -DestinationPath .\fitagent-main
```

Kur, test et, çalıştır:

```powershell
cd C:\Users\ferod\Desktop\fitagent-main
# Yalnız backend\.venv yoksa:  py -3.12 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-test.txt
.\backend\.venv\Scripts\python.exe -m pytest backend\tests -q
.\backend\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
```

Tam proje ZIP'ini yeni bir klasöre açarsan `.venv`, `node_modules`, `.env` dosyaları ve veritabanı içinde yoktur:

```powershell
py -3.12 -m venv backend\.venv
Copy-Item backend\.env.example backend\.env
Copy-Item .env.example .env
npm ci
```

Sonra `backend\.env` içine anahtarını yaz. Eski kayıtların için eski `backend\data\fitagent.sqlite3` dosyasını kopyala.

## 8. Expo

```powershell
cd C:\Users\ferod\Desktop\fitagent-main
ipconfig    # Wi-Fi IPv4 adresini bul
notepad .env    # EXPO_PUBLIC_API_BASE_URL=http://<IPv4>:8000
npm install
npx expo start -c --lan
```

## 9. Son doğrulama

1. Telefonun tarayıcısında `http://<IPv4>:8000/docs` açılmalı. Açılmazsa Windows Güvenlik Duvarı'nda 8000 portuna özel ağ izni ver.
2. Profilde sağlık adımında "Diz" seç ve AI ile **bir** plan oluştur.
3. Backend logunda şunları ara:
   - `agent_start prompt=workout-agent-v4` (v2 veya v3 görünüyorsa eski kod çalışıyor)
   - `agent_request call=1`
   - `groq_usage prompt_tokens=... completion_tokens=...`
   - `plan_final_validation valid=True`
4. Planda squat, hamle ve zıplama olmadığını; günlerin odağını ve özeti kontrol et.
5. Uygulamayı kapatıp aç; aynı plan görünmeli.
6. 429 olursa `groq_quota limit_type=... limit=... used=... requested=...` satırını not al. `request_too_large=True` ve `limit` 900'den küçükse `GROQ_MAX_OUTPUT_TOKENS` değerini limitin biraz altına indir.
7. `groq_output_truncated` görürsen limitin izin verdiği ölçüde `GROQ_MAX_OUTPUT_TOKENS` değerini yükselt.

## 10. Değerlendirme (rapor için)

20 sentetik profille kural tabanlı ve AI planlarını karşılaştırır. Kendi veritabanına dokunmaz.

```powershell
cd C:\Users\ferod\Desktop\fitagent-main
.\backend\.venv\Scripts\python.exe -m backend.evaluation.evaluate --mode rule_based
.\backend\.venv\Scripts\python.exe -m backend.evaluation.evaluate --mode groq
```

`groq` modu gerçek API çağrısı yapar ve kotandan harcar; hız limiti yüzünden yaklaşık 25 dakika sürer. Önce `--limit 2` ile dene. Sonuçlar `backend\evaluation\results\` klasörüne yazılır (`summary.md` karşılaştırma tablosu).

Kural tabanlı sonuç (burada çalıştırıldı): 20/20 beklenen sonuç, 0 güvenlik ihlali, 0 ekipman ihlali, süre doluluğu %95, tercih edilen kaslara uyum %60. AI sütunu henüz **yok**.

Güvenlik ihlali sayımında kullanılan riskli hareket listesini yapay zekâ asistanı yazdı; katalog etiketlerini de o yazdığı için 0 ihlal bağımsız bir güvenlik kanıtı **değildir**. Listeyi bir uzmana onaylatıp raporda bunu belirt.
