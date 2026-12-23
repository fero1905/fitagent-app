# FitAgent

Kişiye özel haftalık antrenman planı, takvim görünümü, antrenman takibi ve geri bildirime göre değerlendirme.

**12 Aralık 2026 doğrulaması:** Node 58/58, lint, TypeScript, web export ve anahtarsız API demosu geçti. Backend testleri **226 geçti / 1 başarısız**; depodaki web smoke eski düğmeyi aradığı için durdu. Güncel kullanıcı akışının ek tarayıcı kontrolleri ve sınırları [§8'de](#8-son-sürüm-doğrulaması-ve-ders-demosu--12-aralık-2026). Bu tur yalnız README düzenlendi; hatalar düzeltilmedi, canlı Groq çağrılmadı.

[İlk kurulum](#5-macte-ilk-kurulum-ve-başlatma) · [Güncel kullanım](#6-güncel-arayüzü-adım-adım-kullan) · [Doğrulama sonuçları](#8-son-sürüm-doğrulaması-ve-ders-demosu--12-aralık-2026)

## Hızlı Başlat

İlk kez kullanıyorsanız önce [kurulumu](#5-macte-ilk-kurulum-ve-başlatma) tamamlayın. Daha önce kurulmuş projede:

**Terminal 1 — proje kökü:**

```sh
cd /projenin/bulundugu/fitagent-main
source backend/.venv/bin/activate
python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --no-access-log
```

**Terminal 2 — proje kökü:**

```sh
cd /projenin/bulundugu/fitagent-main
curl --fail http://127.0.0.1:8000/health
EXPO_NO_TELEMETRY=1 EXPO_PUBLIC_API_BASE_URL=http://localhost:8000 npm start
```

`/health` başarılıysa Expo terminalinde **w** → **Planımı Oluştur** → altı profil sorusu → **Kaydet ve Özeti Gör** → üretim yöntemi → **Planımı Oluştur** → haftalık takvim. Kayıtlı kullanıcı **Planımı Gör** ile devam eder. İki terminal açık kalsın. AI seçeneği yalnız backend'de tanımlanmış Groq anahtarı gerektirir; güncel küçük token bütçeleri henüz canlı doğrulanmadı.

## 1. FitAgent nedir?

FitAgent, “Hedefime, zamanıma ve elimdeki ekipmana uygun olarak haftanın hangi günlerinde ne yapabilirim?” sorusuna bir başlangıç planı sunan mobil uygulamadır. **Introduction to Agent AI** ve **Prompt Engineering** dersleri için hazırlanmıştır; bilgisayarda yerel backend ve Expo arayüzüyle demo yapılabilir. Backend, mobil uygulamanın veri ve plan işlemlerini yapan Python sunucusudur.

Plan; ana hedef, başlangıç/orta/ileri seviye, seçili günler, günlük 15/30/45/60 dakika, ev/salon ve bildirilen ekipmana göre hazırlanır. Isınma, soğuma, hareket ve dinlenme süreleri günlük sınıra dahildir. Hedef, ekipman veya hareket kısıtını geçersiz kılamaz. Uygun hareket yoksa kısıtları genişletmek yerine hata döner.

Profilde ek hedefler ve serbest not da saklanır; mevcut planlama araçları ana hedefi kullanır. Serbest not otomatik hareket kısıtına çevrilmez ve modele gönderilmez. Salon seçimi, bütün salon ekipmanlarına erişim sayılmaz: mevcut salon profili ekipmanları tek tek bildirmediğinden plan yalnız ekipmansız hareketleri kullanır. Uygulama tıbbi değerlendirme veya sonuç garantisi sunmaz.

## 2. Uygulama neler yapar?

- Profil oluşturur, düzenler ve SQLite'a kalıcı olarak kaydeder.
- UTF-8 JSON dosyasındaki **53 egzersizi** ortam, ekipman, seviye, kas ve hareket kısıtlarına göre filtreler. Katalog SQLite'a kopyalanmaz.
- **Kural tabanlı** veya **AI ile oluştur** seçenekleriyle haftalık plan üretir.
- **Haftalık Plan** ekranında yedi günlük şablon ve yalnız seçili günün hareketlerini gösterir. Set/tekrar/süre/dinlenme görünür; katalog açıklamaları açılır. **Takip / İlerleme** aynı rota içindeki bölümlerdir.
- Antrenmanları **Tamamlandı** / **Atlandı** olarak kaydeder; isteğe bağlı 1–5 zorluk puanı, ağrı/rahatsızlık bildirimi ve kısa not alır. Sonuç tekrar düzenlenebilir.
- **Haftalık ilerleme** ve **Antrenman geçmişi** gösterir; sonuç girilmeyeni kendiliğinden atlandı saymaz.
- **Planımı Değerlendir** ile geçmişe göre planı korur veya doğrulanmış yeni sürüm oluşturur. Gerçek farkları ve önceki sürüme erişimi gösterir.
- TR/EN dil seçimi sağlar. Yeniden açılışta aynı oturumun profili, plan bağlantısı ve sunucudaki geçmişi yüklenir.

Hesap/parola girişi yerine anonim demo oturumu kullanılır. Aynı cihazda birden fazla profil oluşturulabilir; her profil ayrı bir anonim oturumdur. Oturum varsayılan 365 gün geçerlidir ve kullanıldıkça yenilenir; token native uygulamada SecureStore, web'de localStorage içinde saklanır. Backend yalnız token özetini saklar. Tarayıcı verisi silinir, oturum değişir veya sona ererse eski kayıtlara otomatik erişim beklenmemelidir. Cihazlar arası hesap eşitleme yoktur.

## 3. Hangi diller ve teknolojiler kullanıldı?

| Teknoloji | Türü | Projedeki görevi |
| --- | --- | --- |
| TypeScript | Programlama dili | Mobil/web ekranları, form ve API servisleri |
| Python | Programlama dili | Backend, arama, planlama, doğrulama ve agent araçları |
| React Native 0.86 | Arayüz kütüphanesi | Ortak mobil arayüz bileşenleri |
| Expo SDK 57 | Uygulama geliştirme araçları/framework | Geliştirme sunucusu, platform modülleri ve web çalıştırma |
| Expo Router | Ekran yönlendirme kütüphanesi | `src/app/` dosyalarından ekran geçişleri |
| FastAPI | Python API framework'ü | HTTP adresleri ve Swagger `/docs` arayüzü |
| Pydantic | Veri doğrulama kütüphanesi | Profil, katalog, araç parametresi ve plan şemaları |
| SQLAlchemy | Veritabanı erişim kütüphanesi (ORM) | Python modelleriyle SQLite okuma/yazma |
| Uvicorn | ASGI sunucusu | FastAPI uygulamasını çalıştırma |
| SQLite | Dosya tabanlı veritabanı | Oturum, profil, plan sürümleri ve antrenman sonuçları |
| JSON | Veri biçimi | Tek kaynak egzersiz kataloğu ve API/araç mesajları |
| Groq API | Bulut model sağlayıcısının API'si | Backend'den LLM'ye bağlantı; istemci `httpx` kullanır |
| `openai/gpt-oss-20b` | Varsayılan LLM model kimliği | Groq üzerinde araç seçimi ve plan değerlendirme; `GROQ_MODEL` ile ayarlanır |

Groq bir programlama dili veya veritabanı değildir. Model adı `openai/` ile başlasa da bu uygulama istekleri Groq'a gönderir; mobilde doğrudan model bağlantısı yoktur.

## 4. Sistem nasıl çalışır?

### Plan üretimi

```text
Mobil profil → FastAPI /profile → SQLite'ta kayıtlı profil
  → uygun egzersiz araması → Python planlayıcısı
  → bağımsız Python doğrulaması → SQLite → Haftalık Plan ekranı
```

**Kural tabanlı mod**, arama ve planlamayı doğrudan Python kurallarıyla yapar; dış model çağırmaz. API'de `mode: "rule_based"`, sonuçta `generated_by: "rule_based"` kullanılır.

**Groq modu**, kayıtlı profilin yalnız gerekli planlama alanlarını modele verir. Model `search_exercises` → `create_workout_schedule` → `validate_workout_plan` araçlarını ister. Backend izinli araç adını ve parametrelerini denetler, gerçek Python fonksiyonunu çalıştırır, sonucu eşleşen `tool_call_id` ile modele geri gönderir. Sonuçta `generated_by: "llm_agent"` bulunur. Groq başarısız olduğunda otomatik kural tabanlı plana geçilmez; kullanıcı bu modu ayrıca seçebilir.

**`draft_id`**, bellekte tutulan tam taslağın yalnız ilgili agent çalışmasına ait kimliğidir. Model tam haftalık planı yeniden yazmaz; doğrulama aracına ve final yanıta bu ID'yi verir. Bilinmeyen veya başka çalışmadan gelen ID reddedilir. Sunucu seçilen tam taslağı yeniden doğrular; endpoint kaydetmeden hemen önce bağımsız doğrulamayı tekrar yapar. Mobil API yanıtında tam planı almaya devam eder.

### Güncel token azaltma yaklaşımı

Token, modelin metni işlerken kullandığı birimdir. Güncel kodda:

- Python önce kesin uygunluk filtrelerini uygular. Ardından varsayılan en fazla **12 aday**, birincil kas grubu dengesi, yeni kas kapsamı ve hareket türü dikkate alınarak seçilir; eşitlikte mevcut hedef/ID sırası kullanılır.
- Modele adayların yalnız ID, kas grupları ve egzersiz türü gider. Tam katalog, ad/açıklamalar, ekipman ayrıntıları ve hareket etiketleri tekrar gönderilmez; uygunluk sunucuda denetlenir.
- Planlama sonucu yalnız `draft_id` ve günlerin süre/set/egzersiz sayıları ile benzersiz egzersiz ID'lerini içeren kısa özettir. Tam taslak, reçeteler ve tam plan şeması sunucuda kalır. Revizyonda da eski planın kısa özeti gönderilir.
- Her istekte yalnız o aşamada kullanılabilecek araç sunulur. Başarılı doğrulamadan sonraki final isteğinde araç şeması gönderilmez. Doğrulama sonucu başarı veya kısa hata kodlarıdır.
- Çıktı bütçeleri aşamaya göre ayarlanır. `finish_reason=length` durumunda `groq_output_truncated` hatasıyla durulur; kesilmiş sonuç kaydedilmez. HTTP retry veya sessiz fallback yoktur.

Bu ayarların gerçek Groq token tasarrufu ve canlı bütçe yeterliliği ölçülmedi. Güncel birim/sahte istemci testleri bu tur çalıştırıldı; bir backend test beklentisi başarısızdır. Bunlar gerçek model testi değildir; ayrıntı §8'dedir.

### Geri bildirim ve revizyon

```text
Sonuç kaydet → SQLite geçmişi
  → kullanıcı “Planımı Değerlendir” der
  → get_workout_progress → keep / revise
  → gerekiyorsa arama + planlama + doğrulama
  → bağımsız son kontrol → yeni sürümü atomik kaydet, eskisini koru
```

Sonuç kaydetmek Groq'u kendiliğinden çağırmaz. Geçmiş aracı sunucunun belirlediği **son 28 UTC takvim gününü**, yalnız değerlendirilen sürüm için ve bugüne kadar olan planlı günleri özetler. Tamamlanan/atlanan/işaretlenmeyen ayrılır; zorluk puanları kullanılır. Serbest profil ve antrenman notları, ad, tam doğum tarihi ve oturum token'ı modele gönderilmez.

Puanlı bir tamamlanmış antrenman veya iki sonuç kaydı yoksa plan korunur. Kaydedilmiş ağrı bildirimi varsa otomatik revizyon sunucuda durdurulur. Yeterli geçmişte model gerçek geçmiş aracını çağırır ve `keep`/`revise` kararı verir; değişiklik gerekmiyorsa yeni sürüm oluşturulmaz. Hedef, günler, süre, ekipman ve hareket kısıtları değiştirilemez. Hata veya geçersiz taslak mevcut planı korur. Yeni sürüm ve etkin plan değişikliği tek veritabanı işlemiyle yapılır; eski plan ve sonuçları silinmez. Açıklama, iki planın gerçek farklarından üretilir.

Hafta pazartesi başlar; varsayılan hafta UTC tarihine göre seçilir. Antrenman tarihi saat içermeyen `YYYY-MM-DD` biçimindedir. `workout_id`, `plan_id:day:YYYY-MM-DD` biçiminde sunucuda üretilir ve mobil uygulama bunu `/progress` yanıtından alır. Aynı günün farklı haftaları ayrı kayıttır; aynı ID'ye tekrar gönderim mevcut sonucu günceller. Tamamlanma oranı tamamlanan/planlanan; planlanan sıfırsa `null` ve ekranda **Henüz veri yok** olur.

### Kavramı kodda bulma

| Kavram | Dosya / fonksiyon |
| --- | --- |
| Profil ve oturum | `src/context/profile-context.tsx`, `src/services/profile-service.ts`; `backend/app/routes.py`, `auth.py:current_session` |
| Merkezi API ve son plan bağlantısı | `src/services/api-client.ts`, `plan-service.ts`; `src/context/plan-context.tsx` |
| Katalog ve kesin filtreler | `backend/data/exercises.json`; `exercises.py:load_catalog`, `search_exercises` |
| Kural tabanlı planlayıcı ve bağımsız doğrulayıcı | `backend/app/plans.py:create_workout_schedule`, `validate_workout_plan` |
| Groq bağlantısı ve kesilme kontrolü | `backend/app/groq_client.py:GroqClient.complete` |
| Agent döngüsü, aday dengesi, kısa özet | `backend/app/workout_agent.py:generate_agent_plan`, `diverse_candidates`, `plan_summary`, `tool_schemas` |
| Kayıttan önce son doğrulama | `backend/app/plan_routes.py:generate_plan` |
| Sonuç kaydı ve Python geçmiş servisi | `backend/app/workouts.py:save_feedback`, `list_workout_history`, `get_progress` |
| Geçmiş aracı, revizyon ve gerçek farklar | `backend/app/revisions.py:get_workout_progress`, `revise_plan`, `plan_changes` |
| Sürüm ve etkin plan kaydı | `backend/app/plan_versions.py`; `backend/app/models.py` |
| Altı profil sorusu | `src/app/profile.tsx`; `src/components/fitagent/profile-steps.tsx:ProfileSteps` |
| Takvim, tek gün, kalıcı bölüm görünümü | `src/components/fitagent/plan-workspace.tsx:PlanWorkspace`; `compact-panels.tsx:KeptPanel`, `Disclosure` |
| Haftalık ekran, takip ve değerlendirme | `src/app/plan.tsx`; `src/components/fitagent/workout-tracking.tsx`, `plan-revision.tsx` |
| Promptlar ve bütçe ayarları | `backend/prompts/workout_*_v2.txt`; `backend/app/config.py:Settings` |

### Ana klasörler

| Konum | Görevi |
| --- | --- |
| `src/app/` | Açılış, profil, özet ve haftalık plan ekranları / Expo Router |
| `src/components/`, `src/context/` | Ortak arayüzler ve profil/plan/dil durum yönetimi |
| `src/services/`, `src/types/`, `src/i18n/` | API ve oturum saklama, TypeScript veri tipleri, TR/EN çeviriler |
| `backend/app/` | FastAPI, veri modelleri, Python araçları ve Groq istemcisi |
| `backend/data/` | JSON katalog ve varsayılan `fitagent.sqlite3` veritabanı |
| `backend/prompts/`, `backend/fixtures/` | Sistem promptları ve sentetik demo profilleri |
| `backend/tests/`, `tests/`, `scripts/`, `backend/scripts/` | Backend/servis testleri ve demo yardımcıları |
| `docs/` | Tarihli doğrulama raporları ve güvenli kanıt kayıtları |

### Önemli API adresleri

Backend varsayılan adresi `http://localhost:8000` olur. API, uygulamalar arasında JSON veri alışverişi yapan arayüzdür.

| Yöntem / adres | Görevi | Oturum gerekir mi? |
| --- | --- | --- |
| `GET /health` | Backend ve SQLite bağlantısı | Hayır |
| `GET /docs` | Swagger üzerinden API deneme | Hayır; korumalı işlemlerde token gerekir |
| `POST /sessions` | Anonim demo oturumu oluşturma | Hayır |
| `GET /profile`, `PUT /profile`, `DELETE /profile` | Oturumun profilini okuma/kaydetme/silme | Evet |
| `GET /exercises` | Katalog filtreleme, toplu ID sorgusu | Hayır |
| `POST /plans/generate` | Kayıtlı profilden plan üretme ve kaydetme | Evet |
| `GET /plans/{plan_id}` | Sahip olunan planı okuma | Evet |
| `GET /plans/{plan_id}/version` | Etkin sürüm ve önceki sürüm bilgisi | Evet |
| `POST /workouts/{workout_id}/feedback` | Sonuç kaydetme/güncelleme | Evet |
| `GET /progress` | Haftalık özet ve tarih aralığında geçmiş | Evet |
| `POST /plans/{plan_id}/revise` | Güncel planı değerlendirme | Evet |

Swagger'da önce `POST /sessions` çalıştırılır; dönen `accessToken`, **Authorize** alanına girilir. Ardından `PUT /profile` ve plan işlemleri denenebilir. Plan üretme gövdesi `{"mode":"rule_based"}` veya `{"mode":"groq"}` olabilir; profil tekrar gönderilmez. API ayrıca açık `avoid_movement_tags` listesini kabul eder; mobil formun serbest notu bu listeyi doldurmaz.

`/exercises` için `location`, `level`, `equipment`, `muscle_groups`, `avoid_movement_tags`, `goal`, `limit`, `ids` kullanılabilir. Çoklu değerler aynı parametre tekrarlanarak gönderilir: `/exercises?location=home&equipment=dumbbell&equipment=mat&limit=12`. `equipment` atlanırsa ekipman filtresi uygulanmaz; açık ekipmansız sorgu `equipment=none` kullanır. Geçerli ama eşleşmeyen sorgu 200 ve boş liste döndürür. `/progress` için isteğe bağlı `plan_id`, pazartesi tarihi olan `week_start` ve geçmişi sınırlayan `start_date`/`end_date` kullanılır.

## 5. Mac'te ilk kurulum ve başlatma

### Gerekenler

- **Node.js 22.18 veya daha yeni 22.x** bu rehber için uygun seçimdir. `package.json` bir Node/npm sürümü sabitlemez; `package-lock.json` içindeki React Native gereksinimi 22.x için en az 22.13.0'dır. npm, Node ile gelen paket yöneticisidir; bu proje `package-lock.json` ve `npm ci` kullanır.
- **Python 3.11+**: mevcut FastAPI ve Uvicorn bağımlılıklarının alt sınırıdır. Önceki backend doğrulaması Python 3.13 üzerinde yapılmıştır.
- Proje klasörü bilgisayarda bulunmalı. Web demosu için tarayıcı yeterlidir; telefon adımları ayrıca aşağıdadır.

**İlk kurulum, Terminal 1 — proje kökü.** `/projenin/bulundugu/fitagent-main` örneğini kendi klasörünüzün yoluyla değiştirin; `package.json` bu klasörde olmalıdır. Aşağıdaki ortam komutları mevcut dosyaların üzerine yazmaz:

```sh
cd /projenin/bulundugu/fitagent-main
node --version
npm --version
python3 --version
# Sanal ortam yoksa oluştur:
test -d backend/.venv || python3 -m venv backend/.venv
source backend/.venv/bin/activate
python -m pip install -r backend/requirements.txt
npm ci
test -f backend/.env || cp backend/.env.example backend/.env
test -f .env || cp .env.example .env
python -m backend.app.database
```

`backend/.venv/`, Python ve kurulu paketleri içeren **sanal ortam klasörüdür**. `backend/.env`, backend ayarlarını içeren **metin dosyasıdır**; `.venv` içine konmaz. Proje kökündeki `.env` ise Expo'nun herkese açık API adresini içerir. Bunlar farklı dosyalardır.

SQLite ayrıca kurulacak bir sunucu istemez. `python -m backend.app.database` gerekli tabloları hazırlar; backend açılışı da aynı hazırlığı yapar. Varsayılan dosya `backend/data/fitagent.sqlite3` olur. Hazırlık mevcut tabloları ve kayıtları korur; mevcut sütunları dönüştüren tam bir migration sistemi değildir. Bu rehberde komutlar daima proje kökünden çalışır.

### Groq ayarları (AI kullanacaksanız)

[Groq Console → API Keys](https://console.groq.com/keys) sayfasında hesabınıza girip anahtar oluşturun. **Yalnız yerel editörde `backend/.env` dosyasını** açın; `backend/.env.example` ile aynı klasördedir. Örnekteki yorumlu `# GROQ_API_KEY=` satırını etkinleştirerek veya eksikse satır ekleyerek ayarlayın:

```dotenv
GROQ_API_KEY=BURAYA_KENDI_GROQ_ANAHTARINIZ
GROQ_MODEL=openai/gpt-oss-20b
GROQ_TIMEOUT_SECONDS=20
```

Gerçek anahtar varsa üzerine örnek değeri yazmayın. Anahtarı terminale, örnek dosyaya, Git'e veya kök `.env` içindeki `EXPO_PUBLIC_` değişkenlerine koymayın. Bu rehber anahtar değerini okumaz veya doğrulamaz. Ayar değişince backend'i yeniden başlatın. Anahtarsız **Kural tabanlı** plan oluşturulabilir; plan değerlendirme yeterli geçmiş varsa Groq gerektirir.

Güncel isteğe bağlı ayarlar `backend/.env.example` ve `backend/app/config.py` içinde bulunur. Eksik ayarlar aşağıdaki varsayılanları alır:

| Ayar | Varsayılan | Görevi |
| --- | --- | --- |
| `GROQ_CANDIDATE_LIMIT` | `12` | Modele gönderilen en fazla aday; 3–50 |
| `GROQ_SEARCH_TOKENS` | `1024` | Arama aracı isteği üretirken çıktı bütçesi |
| `GROQ_SCHEDULE_TOKENS` | `2048` | Planlama aracı isteği üretirken çıktı bütçesi |
| `GROQ_VALIDATE_TOKENS` | `1024` | Doğrulama aracı isteği üretirken çıktı bütçesi |
| `GROQ_HISTORY_TOKENS` | `512` | Geçmiş aracı isteği üretirken çıktı bütçesi |
| `GROQ_FINAL_TOKENS` | `512` | Araçsız final yanıtının bütçesi |
| `CORS_ORIGINS` | `http://localhost:8081,http://127.0.0.1:8081` | Web arayüzünün izinli adresleri |
| `SESSION_DAYS` | `365` | Anonim oturumun geçerlilik süresi |
| `DATABASE_URL` | `backend/data/fitagent.sqlite3` dosyasına SQLite URL'si | Özel veritabanı konumu; örnek dosyadaki yorumlu satıra bakın |

Çıktı bütçeleri 128–8192 aralığında ayarlanabilir; modelin muhakeme tokenları da bütçeyi tüketebilir. Daha küçük bütçelerin güncel model akışında yeterli olduğu henüz doğrulanmadı. Varsayılan model değiştirilmedi.

### Sonraki çalıştırmalar: backend

**Terminal 1 — proje kökü.** İlk kurulum bittikten sonra her açılışta paketleri yeniden kurmanız gerekmez:

```sh
cd /projenin/bulundugu/fitagent-main
source backend/.venv/bin/activate
python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --no-access-log
```

Bu terminal açık kalır. Backend'i durdurmak için `Ctrl+C` kullanın.

**Terminal 2 — proje kökü; Expo'dan önce sağlık kontrolü:**

```sh
cd /projenin/bulundugu/fitagent-main
curl --fail http://127.0.0.1:8000/health
```

Beklenen yanıt `{"status":"ok"}`. Bu, backend ve veritabanını kontrol eder; **Groq anahtarını veya kotasını doğrulamaz**. Swagger: [http://localhost:8000/docs](http://localhost:8000/docs).

### Sonraki çalıştırmalar: Expo ve web

**Terminal 2 — proje kökü; sağlık kontrolü başarılıysa:**

```sh
EXPO_NO_TELEMETRY=1 EXPO_PUBLIC_API_BASE_URL=http://localhost:8000 npm start
```

Expo terminalinde **`w`** tuşuna basarak web arayüzünü açın. Terminalin gösterdiği adresi kullanın; varsayılan port 8081'dir. **İki terminal de açık kalmalıdır.** Expo'yu da `Ctrl+C` ile durdurabilirsiniz. API adresi değiştiğinde Expo'yu yeniden başlatın ve uygulamayı tam yeniden yükleyin.

Kök `.env.example` aynı `EXPO_PUBLIC_API_BASE_URL` ayarını içerir. `npm run reset-project` kurulum/başlatma komutu değildir; kaynak dosyalarını taşıyan/silen şablon sıfırlama aracıdır.

### Fiziksel telefon (ayrı doğrulama gerekir)

Bu projede fiziksel iOS/Android akışı henüz doğrulanmadı. Aşağıdaki adımlar [Expo SDK 57](https://docs.expo.dev/versions/v57.0.0/) ve [Expo cihaz kurulum rehberi](https://docs.expo.dev/get-started/set-up-your-environment/) esas alınarak yazıldı:

1. Mac ve telefonu aynı Wi-Fi ağına bağlayın. Backend Terminal 1'de `--host 0.0.0.0` ile açık kalsın.
2. Mac'in Wi-Fi yerel IP adresini Sistem Ayarları → Ağ bölümünden bulun. `ipconfig getifaddr en0` da kullanılabilir; ağ arayüzü her Mac'te `en0` olmayabilir.
3. Telefon tarayıcısında `http://MAC_IP_ADRESI:8000/health` açın. Örneğin `http://192.168.1.10:8000/health`. Önce bu bağlantı çalışmalıdır; telefonda `localhost` telefonun kendisidir.
4. Terminal 2'de aşağıdaki örnek IP'yi gerçek Mac IP'siyle değiştirin; Expo açıksa önce `Ctrl+C` ile durdurun.
5. Expo SDK 57 ile uyumlu Expo Go uygulamasında QR kodunu açın. Fiziksel iOS için güncel Expo rehberi, Expo CLI ve Expo Go'da aynı Expo hesabıyla giriş ister. Gerekirse proje kökünde `npx expo login` kullanın; [başlatma rehberine](https://docs.expo.dev/get-started/start-developing/) bakın.

**Terminal 2 — proje kökü, telefon için Expo:**

```sh
FITAGENT_LAN_IP=192.168.1.10
EXPO_NO_TELEMETRY=1 EXPO_PUBLIC_API_BASE_URL="http://${FITAGENT_LAN_IP}:8000" npm start -- --lan
```

Expo Go sürümü uyumlu değilse yerel bir **development build** (geliştirme araçları içeren uygulama derlemesi) gerekir. `expo-dev-client` şu an bağımlılıklarda yoktur. Aşağıdaki alternatif kurulum bağımlılık/native derleme oluşturur; temel web demosu için gerekmez ve bu projede cihaz üzerinde doğrulanmadı. iOS için Xcode ve cihaz imzalama; Android için Android Studio/SDK ve bağlı cihaz hazırlığı gerekir.

**İsteğe bağlı, Terminal 2 — proje kökü; Expo durdurulmuşken, tek platform seçin:**

```sh
npx expo install expo-dev-client
FITAGENT_LAN_IP=192.168.1.10
EXPO_PUBLIC_API_BASE_URL="http://${FITAGENT_LAN_IP}:8000" npx expo run:ios --device
# Android seçtiyseniz üstteki run:ios yerine:
# EXPO_PUBLIC_API_BASE_URL="http://${FITAGENT_LAN_IP}:8000" npx expo run:android --device
```

Sonraki açılışta kurulu development build için Terminal 2'de `EXPO_PUBLIC_API_BASE_URL="http://${FITAGENT_LAN_IP}:8000" npx expo start --dev-client --lan` kullanılır. `ios/` ve `android/` klasörleri araçlarca üretilir; elle oluşturulmaz. Bu README görevinde kurulum veya native derleme yapılmadı; web export çalıştırıldı.

## 6. Güncel arayüzü adım adım kullan

### Ana ekran: ilk kullanım ve tekrar kullanım

| Durum | Görülen eylemler ve davranış |
| --- | --- |
| Profil yok | **Planımı Oluştur**, mevcut `/profile` rotasındaki altı soruyu açar. Bu tıklama plan üretme isteği göndermez. |
| Kayıtlı profil var, yerel plan bağlantısı yok | Hedef/seviye/gün/süre özeti; **Planımı Oluştur** doğrudan `/summary` ekranına gider. **Kayıtlı profilimi gör →** ve **Tercihlerimi Düzenle** de bulunur. |
| Kayıtlı plan bağlantısı var | Ana eylem **Planımı Gör** olur. **Yeni plan oluştur** özete gider; kayıtlı planı açmak yeni plan üretmez. |
| Profil veya bağlantı kontrol ediliyor / hata var | Mevcut profil kapısı ve bağlantı yüklenme/hata durumu gösterilir; yokmuş gibi boş profil sunulmaz. **Tekrar dene** uygun alanda görünür. |

Ana ekran, mevcut yerel oturum kaydındaki plan ID'sini kontrol eder; planın kendisini veya gerçek ilerlemeyi yeni bir API isteğiyle çekmez. Bağlantının varlığı, planın sunucuda hâlâ bulunduğunu garanti etmez; kayıp plan/oturum hatası plan açılırken ayrıca gösterilir. Ana ekranda sahte ilerleme veya “bugünkü antrenman” bilgisi üretilmez.

### Altı profil sorusu

**Planımı Oluştur** ile aşağıdaki gerçek sırada ilerleyin. Örnek profil: ana hedef **Aktif kalma / genel fitness**, **Başlangıç**, pazartesi/çarşamba/cuma, **45 dk**, **Ev**, **Dambıl + Egzersiz matı**. Son adım için sentetik Demo Kullanıcı, 15.04.1990, 175,5 cm ve 72,5 kg kullanılabilir.

| Adım | Soru ve mevcut seçenekler |
| --- | --- |
| 1 / 6 | **Ana hedefin ne?** Tek ana hedef; aynı alanda isteğe bağlı ek hedefler. |
| 2 / 6 | **Antrenman deneyimin nasıl?** Başlangıç / Orta / İleri. |
| 3 / 6 | **Hangi günler antrenman yapabilirsin?** Haftanın günlerinden çoklu seçim. |
| 4 / 6 | **Bir antrenmana ne kadar zaman ayırabilirsin?** Yalnız 15 / 30 / 45 / 60 dk. |
| 5 / 6 | **Nerede ve hangi ekipmanla antrenman yapacaksın?** Ev / Spor salonu ve mevcut ekipman kuralları. |
| 6 / 6 | **Profil bilgilerini tamamlayalım** Ad, doğum tarihi, boy/kilo ve isteğe bağlı kişisel not. |

**Devam Et** yalnız ilgili adımı mevcut doğrulayıcıyla kontrol eder; seçim yapmak otomatik ileri geçirmez. Formun altındaki **Geri**, önceki soruya döner ve cevaplar korunur. Üst gezinme oku ise mevcut rota geri işlemidir; formun Geri düğmesiyle aynı işlem değildir. **Adım … / 6** çizgisi yalnız form ilerlemesidir; AI ilerleme yüzdesi değildir.

Son adımda **Kaydet ve Özeti Gör**, mevcut tam doğrulama ve profil kaydetme işleyicisini çalıştırır. Önceki bir alanda hata varsa ilgili adıma yönlendirilir. Seçim, ileri ve geri işlemleri profil/plan API'sine kayıt göndermez. Yüklenirken kayıt eylemi kapanır; mevcut çift gönderim koruması korunur. Ağ veya kayıt hatasında cevaplar silinmez. Kayıtlı profili düzenlemek aynı soruları mevcut cevaplarla açar. Yeni cihaz taslağı veya ek depolama eklenmez.

### Profil özeti ve üretim yöntemi

Özette hedef, seviye, süre, ortam, seçili gün şeridi ve ekipman kompakt gösterilir. **Kişisel bilgiler ve ek tercihler** açılır alanında doğum tarihi, mevcut yaş/boy/kilo, ek hedefler ve kişisel not bulunur. **Tercihlerimi Düzenle** profil sorularına gider; **Geri** mevcut gezinme işleyicisini kullanır.

**Plan üretim yöntemi** bölümünde varsayılan **Kural tabanlı** veya açıkça **AI ile oluştur** seçin, ardından **Planımı Oluştur** deyin. Yeni plan kayıtlı profilden üretilir; profil yeniden gönderilmez. Gerçek bekleme durumu **Planın hazırlanıyor…** olarak görünür; sahte yüzde/agent adımı yoktur. Hata olursa metin ve **Plan oluşturmayı tekrar dene** görünür; mod sessizce değişmez. **Planımı Gör** kayıtlı plan erişimidir ve başarısız yeni üretimde eski bağlantı korunur.

### Haftalık takvim ve seçili gün

Başarılı üretimde aynı `/plan` rotasında **Haftalık Plan** açılır. Üstte gerçek hedef, **Kural tabanlı / AI ile oluşturuldu** kaynağı ve oluşturulma tarihi bulunur. **Plan / Takip / İlerleme**, aynı rota içindeki görsel bölümlerdir.

**Plan** bölümünde pazartesi–pazar şeridi gösterilir. TR kısaltmaları **Pzt / Sal / Çar / Per / Cum / Cmt / Paz**, EN kısaltmaları **Mon / Tue / Wed / Thu / Fri / Sat / Sun** biçimindedir; erişilebilir etikette tam gün adı vardır. ● planlı antrenman, — plan yok, ▾ seçili gün anlamındadır. Seçim işareti tamamlanma durumu değildir.

İlk açılışta plandaki ilk planlı gün seçilir. Başka güne dokununca yalnız o günün detayları aynı panelde render edilir; diğer günlerin bütün egzersizleri alta eklenmez. Planlı olmayan gün için **Bu gün için antrenman planlanmamış.** gösterilir. Gün seçimi planı/profili değiştirmez, kayıt yapmaz veya yeni API isteği göndermez.

Seçili günde ısınma, kompakt egzersiz satırlarında ad/set/tekrar veya süre/dinlenme, ardından soğuma ve tahmini toplam süre vardır. Satırdaki **+** işaretiyle veya hareket satırına dokunarak mevcut katalog açıklaması açılır; bu bir egzersiz ekleme işlemi değildir. TR/EN değişince ad ve açıklamalar da değişir.

Takvim **haftalık şablondur, tarihli takvim değildir**. Tarih, “bugün” veya tamamlanma durumu uydurmaz. Normal telefonda yedi gün aynı satıra sığar; dar ekran/büyük yazıda hücreler satırlara ayrılır. Geniş ekranda seçili gün ile mevcut tarihli haftalık ilerleme yan yana görünür. Tarihli sonuçlar aşağıdaki takip kapsamındadır.

### Takip: tarihli sonuç girme ve düzenleme

1. Takvimde ilgili günü seçin ve **Takip** bölümüne geçin. Gösterilen tam gün ve **antrenman tarihini** kontrol edin.
2. **Sonuç gir: Pazartesi** gibi ilgili eylemi açın. **Tamamlandı / Atlandı**, isteğe bağlı **1 / 5 … 5 / 5** veya **Puan yok**, ağrı bildirimi ve notu girin; **Sonucu kaydet** deyin.
3. Kayıtlı sonucu **Sonucu düzenle: …** ile düzeltin. Aynı `workout_id` güncellenir; tekrar gönderim yeni kayıt oluşturmaz.
4. Hata olursa girdiler korunur; **Sonucu kaydetmeyi tekrar dene** mevcut işlemi tekrarlar. Başarı gelmeden tamamlandı animasyonu/başarısı üretilmez.

**Önceki hafta / Sonraki hafta**, takip ve geçmişte kullanılan haftayı değiştirir; plan şablonunu veya üretim tarihini değiştirmez. Varsayılan hafta UTC'ye göre, hafta başlangıcı pazartesi olarak mevcut servis tarafından belirlenir. Sonuçsuz gün otomatik atlanmaz; farklı haftaların aynı günleri ayrı kayıttır.

Gün veya bölüm değişirken açık form, ilk açıldığı gerçek `workout_id` ile bağlı kalır. Arayüz bunu açık mesajla belirtir; başka gün seçmek formun girdilerini başka antrenmana taşımaz. Bölüm değişimi takip/revizyon bileşenlerini yeniden mount etmez; ek istek veya form sıfırlaması oluşturmaz. Hafta değiştirme ise önceki uygulamadaki haftaya bağlı davranışı korur; kaydedilmemiş form için önce kaydetmeyi tamamlayın.

### İlerleme, geçmiş ve plan değerlendirmesi

**İlerleme** bölümünde gerçek yanıtın planlanan/tamamlanan/atlanan/işaretlenmeyen sayıları, tek ilerleme çubuğu ve oran gösterilir. `completion_rate == null` için **Henüz veri yok** kalır. **Antrenman geçmişi** açılır alanı seçili planın ilgili tarih aralığındaki mevcut kayıtlarını gösterir; gizlenmesi kayıtları silmez.

Aynı bölümde **Plan değerlendirmesi → Planımı Değerlendir** bulunur. Sonuç kaydetmek değerlendirmeyi otomatik başlatmaz. Gerçek yanıta göre **Planın değişmedi.** ve gerekçe veya **Yeni plan sürümü oluşturuldu.** ve farklar gösterilir. Yetersiz geçmiş/ağrı koruması planı korur; yeterli geçmişte Groq gerekir. Henüz gelmemiş günler agent değerlendirmesine dahil değildir.

Yeni sürüm oluşursa **Yeni planı aç** deyin. Yeni planda **İlerleme → Önceki planı görüntüle** ile eski plana; eski planda **İlerleme → Etkin planı aç** ile güncel plana dönülür. Eski planı görüntülemek onu etkinleştirmez. Hata halinde eski plan ve sonuçlar erişilebilir kalır.

Uygulamayı aynı oturumla yeniden açınca ana ekrandaki **Planımı Gör**, yeni plan üretmeden kayıtlı bağlantıyı okur. `/plan` URL'sinde `id` bulunmayabilir; servis oturumdaki son ID'yi kullanır. Profil, plan ve geçmiş sunucudan yüklenir; tarayıcı verisi silinirse veya oturum değişirse eski erişim otomatik geri gelmez.


## 7. Sık karşılaşılan sorunlar

| Belirti | Kontrol | Çözüm |
| --- | --- | --- |
| `/health` açılmıyor | Terminal 1'de hata var mı, proje kökünde misiniz? | Venv'i etkinleştirip Uvicorn'u tekrar başlatın; host/port ve SQLite dosyasına erişimi kontrol edin. |
| `Address already in use`, port 8000 dolu | `lsof -nP -iTCP:8000 -sTCP:LISTEN` ile dinleyen süreci görün. | Kendi eski backend terminalinizi `Ctrl+C` ile kapatın. Bilinmeyen süreci gelişigüzel sonlandırmayın; farklı port seçerseniz Expo API adresini de değiştirin. |
| Arayüz backend'e bağlanamıyor | Önce `/health`, sonra `EXPO_PUBLIC_API_BASE_URL` ve Expo terminali | Doğru backend adresiyle Expo'yu yeniden başlatıp tam reload yapın. Web başka origin/portta açıldıysa backend `CORS_ORIGINS` listesine bu tam adresi ekleyip backend'i yeniden başlatın. |
| Expo'da `w` ile web açılmıyor | Terminal hata metni, Node sürümü ve `npm ci` tamamlandı mı? | Kurulum adımını tamamlayıp `npm run web` ile doğrudan web başlangıcını deneyin veya terminal URL'sini elle açın. Bu alternatif bu README görevinde çalıştırılmadı. |
| Groq yapılandırılmamış / anahtar eksik | Dosya `backend/.env` mi; satır `GROQ_API_KEY` mi ve yorum işareti kaldırıldı mı? | Anahtarı yalnız bu dosyada yerel editörde düzenleyip backend'i yeniden başlatın; kök `.env` ve `.venv` içine koymayın. Anahtar değerini loglamayın. |
| HTTP 429 / AI kullanım sınırı | Groq Console kullanım/kota ekranı; güvenli hata kodu | Peş peşe tekrar basmayın; varsa bekleme süresine uyun. Kullanıcı seçimiyle **Kural tabanlı → Planımı Oluştur** kullanın. Önceki TPM 8000 bulgusu hesaba/koşuya aittir; `/health` Groq'u doğrulamaz. |
| `groq_output_truncated` / AI yanıtı kesildi | Güncel aşama bütçeleri çok küçük olabilir; canlı bütçe yeterliliği henüz doğrulanmadı. | Plan kaydedilmez; mevcut planı koruyun. Sonraki kontrollü doğrulamada ilgili `GROQ_*_TOKENS` ayarını gözden geçirin; otomatik retry yoktur. |
| Telefonda `localhost` çalışmıyor | Telefon tarayıcısından Mac'in LAN IP'si ile `/health` açılıyor mu? | API adresinde Mac IP'sini kullanın; aynı Wi-Fi, backend `0.0.0.0`, macOS güvenlik duvarı ve ağ istemci izolasyonunu kontrol edin. Expo tüneli backend'i kendiliğinden dışarı açmaz. |

## 8. Son sürüm doğrulaması ve ders demosu — 12 Aralık 2026

Bu bölüm **bu turda gerçekten çalıştırılan kontrolleri** anlatır. Başlangıçta takvim tasarımına ait yedi değişmiş ve iki yeni UI dosyası zaten vardı; bunlar korunmuştur. Bu görevde yalnız `README.md` düzenlendi. Bağımlılık kurulmadı; kaynak, test, paket, `.env`, Groq ayarı ve kullanıcı veritabanı değiştirilmedi. Tüm veri yazan kontroller sentetik profil/geçici SQLite kullandı; canlı Groq çağrısı yapılmadı.

Ortam: macOS, Node **26.5.0**, npm **11.17.0**, sanal ortam Python **3.13.14**, gerçek headless Chrome. Tarayıcıda 320/390 px telefon görünümü ve 1440 px geniş görünüm kullanıldı. Bunlar fiziksel iOS/Android testi değildir.

### Geçti

Aşağıdaki komutlar proje kökünde, mevcut bağımlılıklarla çalıştırıldı. `GROQ_API_KEY=` yalnız ilgili kontrol sürecinde anahtarı boş tutar; `.env` dosyasını değiştirmez. `PYTHONDONTWRITEBYTECODE=1` Python bytecode yazımını önler.

| Komut / kontrol | Sonuç ve kapsam |
| --- | --- |
| `npm test` | **58/58 geçti**. TypeScript servis/DTO/oturum/ilerleme testleri; native ekran testi değil. |
| `EXPO_NO_DOTENV=1 EXPO_NO_TELEMETRY=1 npm run lint -- --no-cache` | **Geçti**, hata/uyarı yok. |
| `npm run typecheck -- --incremental false` | **Geçti**. |
| `git diff --check` | **Geçti**; son README düzenlemesinden sonra da kontrol edildi. |
| `EXPO_NO_DOTENV=1 EXPO_NO_TELEMETRY=1 EXPO_PUBLIC_API_BASE_URL=http://127.0.0.1:18765 npx expo export --platform web --output-dir /private/tmp/fitagent-readme-audit/web` | **Geçti**; altı statik rota üretildi. Native build/cihaz testi değil. |
| `GROQ_API_KEY= PYTHONDONTWRITEBYTECODE=1 backend/.venv/bin/python -B -m backend.scripts.lesson_demo --mode rule_based --output /private/tmp/fitagent-readme-audit/api-demo.json` | **Geçti**. Gerçek API/TestClient/geçici SQLite: profil, doğrulanmış kural tabanlı plan, tamamlandı/atlandı/puan, anahtar eksikliğinde planın korunması, yeniden açılışta profil/plan/geçmiş. |
| `GROQ_API_KEY= PYTHONDONTWRITEBYTECODE=1 node /private/tmp/fitagent-calendar-preview.mjs /private/tmp/fitagent-readme-audit/web --lesson` | **Geçti**. Güncel takvim için geçici Chrome CDP kontrolü; aşağıdaki kullanıcı akışlarını doğruladı. Depodaki eski smoke testinin yerine geçmiş sayılmaz. |
| `GROQ_API_KEY= PYTHONDONTWRITEBYTECODE=1 node /private/tmp/fitagent-readme-audit/fake-revision-ui.mjs /private/tmp/fitagent-readme-audit/web --revision-test` | **Geçti — yalnız sahte Groq.** Mevcut `backend.tests.demo_revision_app` + `FakeRevision`, gerçek Python araçları/validator/API/SQLite; düzenleme, revizyon ve önceki/etkin sürümler, tarayıcı kapat/aç sonrası aynı plan/sonuç. Gerçek model çağrısı değil. |

Geçici CDP betikleri bu makinede `/private/tmp` altındadır; **depoda kalıcı bir test veya yeni kurulumda bulunacak araç olarak sunulmuyor**. Depodaki yardımcıların Chrome/HTTP iskeletini kullanıp güncel ekran kontrollerini uygularlar. Bu görevde depodaki hiçbir test betiği düzeltilmedi. Kalıcı smoke yenilenene kadar §6 akışı elle de denenebilir.

| Güncel kullanıcı kontrolü | Gözlenen sonuç |
| --- | --- |
| İlk açılış → profil → geri/ileri | Altı adım mevcut sırada açıldı; geri dönünce seçimler korundu. Geçersiz hedef/kişisel alan uyarısı görüldü; yalnız geçerli son kayıt PUT gönderdi. |
| Profil kaydında ağ hatası → tekrar deneme | Girdiler korundu; backend geri gelince kaydedildi. Çift basma bir profil kaydına dönüştü. |
| Kural tabanlı üretim → haftalık takvim | Tek plan POST'u; seçili gün dışında diğer günlerin hareketleri açık kalmadı. Salı boş durumu doğru gösterildi; açıklamalar açılıp kapandı. |
| Gün/bölüm/açılır detay değişimi | Ağ istek sayısı artmadı; yeni plan üretilmedi. |
| Açık pazartesi formunda başka gün/bölüm seçme | Not ve puan korundu. Ağ hatası ve tekrar deneme dahil POST hedefi aynı pazartesi `workout_id` değeri kaldı. |
| Hafta ve plan izolasyonu | Sonraki haftaya pazartesi sonucu taşınmadı; önceki haftaya dönüşte geldi. Yeni plan eski sonuçları devralmadı; eski plan kendi kaydını korudu. |
| Sonuç düzeltme ve yeniden açılış | Pazartesi kaydı 5 puandan 4 puana ve farklı nota güncellendi; sayaç şişmedi. Normal Chrome kapat/aç sonrası aynı plan GET ile okundu; düzenlenmiş not ve iki eski sonuç geri geldi. |
| Revizyon ve sürüm bağlantıları | Mevcut sahte Groq ortamı yeni sürüm oluşturdu. Önceki/etkin sürüm bağlantıları çalıştı; eski sonuçlar korundu. Bu canlı Groq testi değildir. |
| Dar/geniş görünüm, TR/EN, büyütülmüş yazı | 320/390/1440 px ve web'de %125 metin örneğinde sayfa yatay taşmadı; genişte iki panel ve dar ekranda günlerin satırlara ayrılması görüldü. Ekran görüntülerindeki örnekler incelendi; bütün olası metin/cihaz kombinasyonları test edilmiş değildir. |
| Klavye/hareket azaltma | Tab ile düğme odağı kontrol edildi; web `prefers-reduced-motion` emülasyonunda içerik/eylemler erişilebilir kaldı. Fiziksel klavye/ekran okuyucu/telefon klavyesi kapsamlı testi değil. |

### Başarısız — bu tur düzeltilmedi

| Komut | Kanıt | Etkisi / sonraki iş |
| --- | --- | --- |
| `GROQ_API_KEY= PYTHONDONTWRITEBYTECODE=1 backend/.venv/bin/python -B -m pytest backend/tests -q -p no:cacheprovider` | **226 geçti, 1 başarısız**, 1 mevcut Starlette TestClient deprecation warning. Başarısız: `backend/tests/test_agent.py::test_sequential_batch_and_duplicate_call_id`, satır 210: `assert order == [3, 4]`, gerçek `[50, 50]`. | Güncel agent, 50 aday üzerinde kesin filtre uygulayıp sonra çeşitli küçük listeyi seçiyor; test eski doğrudan-limit beklentisini kullanıyor. Testin amacı/yeni sözleşme birlikte incelenmeli. Bu ilk assert sonrası kontroller aynı testte çalışmadı; tüm backend paketi yeşil sayılmaz. Üretimde bir hata kanıtı olarak genellenemez. |
| `GROQ_API_KEY= PYTHONDONTWRITEBYTECODE=1 node scripts/smoke-web.mjs /private/tmp/fitagent-readme-audit/web --lesson` | **Başarısız**: `Timed out: button Profilimi oluştur  →`, `scripts/smoke-web.mjs:319`. | Yeni ana ekranın düğmesi **Planımı Oluştur**, profil altı adımlı ve plan artık bölümlü. Eski seçiciler/tek sayfa varsayımları güncellenmeden bu test yeni arayüzü doğrulamıyor. Takvim için ayrı geçici kontrol geçti; bu depo testinin başarısını göstermez. |

Geçici revizyon kontrolünün ilk denemesi yeniden açılan `/plan` URL'sinde `id` parametresi beklediği için durdu. Kodda bu rota, yerel oturumdaki ID ile gerçek GET isteği yapar; URL'de ID olmaması tek başına ürün hatası değildir. Geçici kontrol gerçek okunan plan ID'sini esas alarak tekrar çalıştırıldı; korumalı kaynak veya test dosyası değiştirilmedi.

### Çalıştırılamadı / doğrulanmadı

| Kontrol | Durum |
| --- | --- |
| Son küçük çıktı bütçeleriyle gerçek Groq planı/revizyonu | **Çalıştırılmadı**; kullanıcı talimatı gereği canlı istek yok. Sahte istemci, gerçek sağlayıcının token bütçesi/kota davranışını kanıtlamaz. |
| Temel/yapılandırılmış prompt canlı karşılaştırması | **Çalıştırılmadı**; kazanan/başarı yüzdesi yok. |
| Sıfırdan macOS bağımlılık kurulumu | **Çalıştırılmadı**; kurulum yasağı nedeniyle mevcut bağımlılıklar kullanıldı. Komut/dosya/ayar adları koddan kontrol edildi; temiz kurulum başarısı iddia edilmiyor. |
| Fiziksel iOS/Android, native SecureStore, telefon klavyesi | **Bu ortamda doğrulanmadı**. Chrome mobil görünümü cihaz testi değildir. |
| Depodaki `smoke-web.mjs --revision-test` akışının tamamı | Aynı eski ana ekran seçicisine takılacağından ayrıca başarılı sayılmadı; güncel akış yalnız geçici sahte istemci kontrolüyle ele alındı. |

Kontrol logları bu makinede `/private/tmp/fitagent-readme-audit/` altındadır: `backend-tests.log`, `node-tests.log`, `lint.log`, `typecheck.log`, `export.log`, `stock-smoke.log`, `current-ui.log`, `api-demo.json`, `fake-revision-ui-rerun.log`. Bunlar depoya eklenmedi. Güncel sentetik arayüz görüntüleri `/private/tmp/fitagent-calendar-mobile.png`, `fitagent-calendar-wide.png`, `fitagent-calendar-empty-day.png`, `fitagent-calendar-large-text.png` dosyalarına bu turda yeniden alındı; README'ye eski görüntü güncelmiş gibi gömülmedi. Geçici dosyalar başka makinede bulunmayabilir.

### Sınıf demosu ve ders kavramları

1. İki terminali açın, `/health` yanıtını ve profilesiz ana ekranı gösterin.
2. **Planımı Oluştur** → altı soru → formun **Geri / Devam Et** eylemleri → geçersiz alan düzeltme → **Kaydet ve Özeti Gör**.
3. Özette **Kural tabanlı → Planımı Oluştur**; gün şeridini, seçili günün hareketlerini ve plansız salıyı gösterin.
4. **Takip** bölümünde bir tamamlandı/puan ve bir atlandı sonucu kaydedin; mevcut kaydı düzenleyin. **İlerleme** sayıları, geçmişi ve hafta değişimini gösterin.
5. **Planımı Değerlendir** için gerçek Groq gerekiyorsa kotayı ayrı doğrulayın. Anahtarsız normal uygulama hatası başarı değildir. Sahte test ortamındaki revizyon, gerçek Python araçlarının/doğrulayıcının çalışmasını gösterir fakat canlı model sonucu sayılmaz.
6. Yeni sürüm varsa **İlerleme → Önceki planı görüntüle / Etkin planı aç** bağlantıları; normal tarayıcı kapat/aç sonrası kayıtlı plan/geçmiş erişimi.

Agent AI için `workout_agent.py` araç isteği/yürütme/sonucun modele iletilmesi olaylarını, `plan_routes.py` ve `revisions.py` kayıt öncesi bağımsız doğrulamayı gösterir. `draft_id`, tam taslağın yalnız o çalışmanın sunucu belleğinde kalmasını sağlar. Güvenli olaylarda ham profil/not, anahtar, token veya gizli model muhakemesi sunulmaz.

Prompt Engineering için `backend/prompts/workout_basic_v2.txt` ile `workout_agent_v2.txt`, aynı `backend/fixtures/demo_profiles.json` profilleri, model, temperature=0, aday sınırı, aşama bütçeleri, araçlar ve doğrulama kurallarıyla karşılaştırılır. Revizyon prompt'u `workout_revision_v2.txt` ayrı akıştır. `backend/scripts/compare_prompts.py` araç çağrısı, çıktı biçimi, bağımsız doğrulama ve taslak/onarım sayılarını kaydeder. Bu tur canlı karşılaştırma yapılmadı.

Önceki kayıtlar: [6 Aralık demo raporu](docs/DEMO_DOGRULAMA_RAPORU.md), [11 Aralık canlı plan raporu](docs/GROQ_ARAC_DOGRULAMA.md), [canlı planın güvenli kanıtı](docs/groq_draft_flow_evidence.json), [limit raporu](docs/GROQ_LIMIT_DOGRULAMA.md), [prompt karşılaştırma yöntemi](docs/PROMPT_KARSILASTIRMA.md). 11 Aralık'taki gerçek başarı eski 8192 bütçeli sürümdedir; güncel küçük bütçelerin canlı doğrulaması değildir. Eski 195/225 test sayıları veya `not_verified` durum dosyaları bu turun sonucunun yerine kullanılamaz.

Daha sonra kontrolleri tekrarlamak için proje kökünde mevcut bağımlılıklarla tablodaki komutlar kullanılabilir. pytest eksikse `backend/requirements-test.txt` gerekir; bu tur kurulum yapılmadı. Kalıcı smoke düzeltilene kadar geçici betiklere yeni kurulum bağımlılığı oluşturmayın; §6'yı elle uygulayın.

**Son karar:** README güncel; ancak tüm son sürüm kontrolleri bitmedi: backend test beklentisi ve eski kalıcı web smoke testi, izin verilen ayrı bir düzeltme turunda ele alınıp yeniden çalıştırılmalıdır. Kural tabanlı web/takvim ve sahte istemcili revizyon akışları geçti; canlı Groq ve fiziksel telefon ayrı doğrulama olarak kaldı.
