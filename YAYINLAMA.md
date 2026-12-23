# Yayınlama: tek link

Sonuç: `https://fitagent-xxxx.onrender.com` gibi bir adres. Telefonda ve bilgisayarda tarayıcıdan açılır.
Ücretsiz: Render (sunucu) + Neon (veritabanı).

## 1. Veritabanı (Neon)
1. https://neon.com adresinde hesap aç, yeni proje oluştur (bölge: Frankfurt).
2. **Connect** düğmesindeki `postgresql://...` adresini kopyala. Bu adres şifre içerir; kimseyle paylaşma.

## 2. Kod (GitHub)
1. GitHub Desktop: **File > Add local repository** ile `fitagent-main` klasörünü seç.
2. Değişiklikleri **Commit** et.
3. Depo başkasının hesabındaysa ve yazma iznin yoksa: **Repository > Repository settings > Remote** adresini silip **Publish repository** (Private) de.
   İzin varsa **Push origin** yeterli.

`backend\.env` ve `.env` GitHub'a gitmez (`.gitignore`).

## 3. Sunucu (Render)
1. https://render.com adresine GitHub ile giriş yap.
2. **New > Blueprint**, depoyu seç.
3. İki değeri gir: `DATABASE_URL` (Neon adresi) ve `GROQ_API_KEY` (yeni bir anahtar).
4. **Apply** de ve kurulumun bitmesini bekle. Verilen `onrender.com` adresi hocaya göndereceğin linktir.

## Bilmen gerekenler
- 15 dakika kimse girmezse sunucu uyur; ilk açılış yaklaşık 1 dakika sürer. Hocaya göndermeden hemen önce linki bir kez aç.
- Linki bilen herkes AI planı isteyebilir; ücretsiz Groq kotası dolabilir. Kural tabanlı plan çalışmaya devam eder.
- Profiller tarayıcıya bağlıdır: başka cihazdan aynı profil açılmaz.
- Bilgisayarındaki eski profiller yayındaki siteye taşınmaz.
- Herkese açık yayında yaş, kilo ve sağlık bilgisi toplandığı için KVKK aydınlatma metni gerekir. Demo sırasında gerçek sağlık bilgisi girilmesin.
- Kod güncellenince GitHub'a göndermen yeterli; Render kendisi yeniden kurar.

Bu kurulum burada gerçek Render veya Neon üzerinde denenmedi. Aynı dosya düzeni yerel bir PostgreSQL ile denendi; Docker imajı derlenmedi.
