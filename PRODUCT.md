# Product

> Team-owned product intent. Written in the vibe-coder's language.
> Agents: record business rules the vibe-coder states in chat here (their words), and
> update the matching `docs/FEATURES.md` row in the same change-set.

## What this is

Yazılım ekiplerinin gereksinimlerini, sprintlerini ve testlerini takip ettiği bir web uygulaması.
Yönetici proje ve epic'leri açar, analist gereksinimleri ve kabul kriterlerini yazar, QA test
case'leri ve adımlarını yazıp çalıştırır. Bir adımın sonucu girildiği anda testin, gereksinimin
ve sprintin durumu yeniden hesaplanır.

## Who it is for

- **Manager / PM:** proje, epic ve sprint açar; gereksinimleri sprintlere koyar.
- **Business analyst:** epic'lerin altına fonksiyonel gereksinim ve kabul kriteri yazar.
- **QA analyst:** gereksinimlere bağlı test case ve adım yazar, testi çalıştırıp sonuç girer.

## Rules (agreed with the vibe-coder)

- **İzlenebilirlik:** epic → gereksinim → test case → adım → sonuç.
- **Üyeler ve roller:** kullanıcıların global rolleri admin, analyst, qa veya viewer'dır. Audit log'u admin, analyst ve qa okur; üyeleri ve rolleri yalnızca admin yönetir. Kullanıcı silinmez, erişimi pasifleştirilir.
- **İzlenebilirlik matrisi:** proje başına bir sayfa (`/projects/{id}/traceability`). Her gereksinim; epic'i, bağlı testleri, her testin en son çalıştırmasındaki sonucu ve kaç adımın geçtiğiyle tek satırda görünür. Hiç testi olmayan gereksinim "No test covers this requirement" ile işaretlenir (kapsama boşluğu). Kapsama oranı = en az bir testi olan gereksinim / toplam gereksinim. Matris saklanmaz, her açılışta hesaplanır.
- **Test durumu:** herhangi bir adım kaldıysa test kaldı; tüm adımlar geçtiyse test geçti.
- **Gereksinim durumu:** tüm testleri geçtiyse "verified"; herhangi bir testi kaldıysa "failed";
  bazı testleri henüz çalışmadıysa "waiting for tests".
- **Durum saklanmaz:** her zaman adım sonuçlarından hesaplanır (`app/status.py`).
- **Açık durumlar (öneri, ekip onayı bekliyor):**
  - Adımı olmayan ya da adımları henüz girilmemiş test → "not run".
  - Bir test kaldı, diğeri hiç çalışmadı → gereksinim "failed" (kırmızı öncelikli).
  - Hiç testi olmayan gereksinim → "no tests" (verified sayılmaz).
- **Geçmiş:** her test çalıştırması ayrı kaydedilir; durum en son çalıştırmaya göre hesaplanır.
- **Hiç çalışmamış test** → "not run". En son çalıştırmada sonucu girilmemiş adım (sonradan eklenen adım dahil) "not run" sayılır.
- **Sprint:** adı zorunlu; tarihler isteğe bağlı ama bitiş başlangıçtan önce olamaz.
- **Sprint durumu:** sadece ileri gider: planned → active → closed. Kapanan sprint değiştirilemez (gereksinim eklenmez, çıkarılmaz).
- **Sprint kapsamı:** bir sprinte sadece kendi projesinin gereksinimleri eklenebilir.
- **Sprint panosu:** sprintteki her gereksinim durumuna göre dört sütundan birinde görünür: Failed, Waiting for tests, No tests, Verified. Üstte özet sayılar ve doğrulanmış (verified) oranı vardır.
- **Test geçmişi:** bir testin bütün çalıştırmaları en yeniden eskiye, her birinin kendi durumuyla listelenir.
- **Test case düzenleme:** bir test case'in başlığı ve açıklaması düzenlenebilir ("Edit test"); kopyalanan testin "Copy of ..." başlığı da böyle değiştirilir. Başlık zorunlu ve en fazla 120 karakter. Düzenlemek Admin, Analyst ve QA'da. Bir değişiklik audit log'a eski ve yeni değeriyle yazılır; hiçbir şey değişmediyse yazılmaz.
- **Test çalıştırma:** "Run this test" yeni bir çalıştırma açar (adımı olmayan test çalıştırılamaz). Her adım için passed / failed / not run ve kanıt notu girilir; boş bırakılan adım "not run" kaydedilir. Geçersiz bir sonuç değeri gelirse hiçbir şey kaydedilmez. Aynı çalıştırma tekrar kaydedilirse sonuçlar güncellenir.
- **Giriş:** her sayfa giriş ister (`/healthz` ve `/readyz` hariç). Yanlış e-posta da yanlış şifre de aynı mesajı verir: "Wrong email or password". E-posta büyük/küçük harfe bakmaz. Oturum 12 saat sürer; pasif yapılan kullanıcı hemen çıkış yapmış olur.
- **Roller (her proje için aynı):** hepsi her şeyi görebilir. Proje, sprint, epic ve gereksinim yazmak: Admin, Analyst. Test case, adım ve bağlantı yazmak: Admin, Analyst, QA. Test çalıştırmak ve sonuç girmek: Admin, QA. Silmek: sadece Admin. Viewer sadece okur. İzni olmayan bir form "Not allowed" (403) alır ve hiçbir şey değişmez.
- **Kanıt dosyaları:** bir çalıştırmanın her adımına ekran görüntüsü, PDF ya da log dosyası eklenebilir (PNG, JPEG, WebP, PDF, TXT, LOG; en fazla 5 MB). Resim ve PDF'in türü adından değil içeriğinin ilk byte'larından anlaşılır. Metin dosyasının sabit ilk byte'ları olmadığı için o ancak adı .txt ya da .log ile bitiyorsa, içinde boş byte yoksa ve UTF-8 olarak okunabiliyorsa kabul edilir; metin dosyaları ve PDF'ler sayfada açılmaz, her zaman indirilir. Dosya eklemek Admin ve QA'da, silmek sadece Admin'de; giriş yapan herkes görebilir. Dosya sadece en son çalıştırmaya eklenir ve sadece oradan silinir: eski çalıştırmaların kanıtı geçmiştir, kalır. Dosyası olan adım silinemez. Dosyalar veritabanında saklanır, sunucu yeniden başlayınca kaybolmaz. Ekleme ve silme audit log'a yazılır.
- **Bir tıklama = bir kayıt:** bir butona hızlıca birkaç kez basılsa da kayıt bir kere yapılır. Tarayıcı aynı formu sayfa yenilenene kadar ikinci kez göndermez; sunucu da aynı kişinin aynı formu aynı içerikle 1,5 saniye içinde tekrar göndermesini yok sayar ve formun sayfasına geri döner.
- **Sadece en son çalıştırma değiştirilebilir:** eski çalıştırmalar geçmiştir ve salt okunurdur; yoksa geçmişteki kırmızı bir sonuç sonradan sessizce yeşile çevrilebilirdi.
- **İptal edilen çalıştırma sayılmaz:** iptal edilen bir çalıştırma geçmişte kalır ama durumu etkilemez; testin durumu iptal edilmemiş en son çalıştırmadan gelir (hiç yoksa "not run"). İptal edilen çalıştırma yine de en son çalıştırmadır, yani iptal etmek eski bir çalıştırmayı tekrar düzenlenebilir yapmaz.
- **Saatler:** veritabanında UTC saklanır, sayfalarda Türkiye saatiyle (UTC+3) gösterilir.
- **Sprint ilerlemesi:** ana sayfada her aktif sprint için, sprintin başlangıcından bugüne kadar her günün sonunda kaç gereksinimin "verified" olduğu küçük bir grafikte görünür. Saklanmaz, çalıştırma geçmişinden aynı kurallarla hesaplanır. Gün Türkiye saatine göre biter. Sınırlar: sprintteki gereksinimler ve bağlı testler bugünkü haliyle alınır; bir çalıştırma başlatıldığı andan itibaren, bugünkü sonuçlarıyla sayılır. Başlangıç tarihi olmayan sprint oluşturulduğu günden sayılır.
- **Sonucu olan adım silinemez:** silmek eski sonuçları da silerdi ve kalmış bir test sessizce "passed" olabilirdi.
- **Proje, epic ve gereksinim silinmez:** projeler arşivlenir (geri alınabilir). Şemada her şey `ON DELETE CASCADE` ile bağlı olduğu için silme; bağlı testleri, sprint kayıtlarını ve sonuç geçmişini de götürür, izlenebilirlik bozulurdu.
- **Sonucu olan adımı düzenlemek:** izinli, ama eski sonuçlar artık yeni metne göre okunur. Adımın anlamı değişecekse eskisini düzenlemek yerine yeni adım eklenmeli.

## Out of scope (for now)

- Audit log: kim, ne zaman, neyi değiştirdi (eski → yeni değer); giriş ve üyelerle birlikte opsiyonel özellik olarak geliştiriliyor.
- Bu opsiyonel özelliklerin tıklanabilir tasarım prototipi `docs/design/pebble-prototype.html` dosyasında. Sahte veriyle çalışır, arka ucu yoktur; tarayıcıda açılır.
- AI özellikleri (opsiyonel).
