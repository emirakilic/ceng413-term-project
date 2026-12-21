# Features

> Thin capability index for agents — **one line per capability**.
> New or changed capability → add/update one row in the same change-set as the code.
> `ssot` = the code path that is the source of truth (not a doc essay).
> Summaries may use the product language; ids, headers and status values stay English.

| id | status | summary | path | depends_on | conflicts_with | ssot |
|----|--------|---------|------|------------|----------------|------|
| HEALTH | shipped | `/healthz` (canlılık), `/readyz` (veritabanı cevap veriyor mu) | `app/main.py` | — | — | `app/main.py` |
| STATUS | shipped | Adım sonuçlarından test ve gereksinim durumu hesaplama; veritabanından toplama `status_queries.py`'de; sprint sayfasında gereksinim durumu | `app/status.py`, `app/status_queries.py` | — | — | `app/status.py` |
| FR-01..04 | shipped | Proje listeleme, oluşturma ve detay sayfası hazır. Proje adı ve açıklaması düzenlenebilir. Proje detayından epic oluşturulabilir ve epic öncelikleri görüntülenebilir. Projeler arşivlenebilir ve arşivden çıkarılabilir. Arşivlenen projeler isteğe bağlı olarak listelenir ve rozetle gösterilir. Epic başlığı, açıklaması ve önceliği düzenlenebilir. | `app/routers/projects.py`, `app/routers/epics.py` | — | — | `app/schema.sql` |
| FR-05..08 | shipped | Epic detayından gereksinim oluşturulabilir. Gereksinim detayında kabul kriteri, bağlı testler ve güncel durum gösterilir. Gereksinim başlığı, açıklaması ve kabul kriteri düzenlenebilir. Gereksinimler başlığa ve epic’e göre filtrelenebilir. | `app/routers/requirements.py` | FR-01..04 | — | `app/schema.sql` |
| FR-09..13 | shipped | Test case listele, oluştur, detay; başlık ve açıklama düzenlenebilir (`/tests/{id}/edit`); adım ekle/düzenle/sil/sırala; gereksinime bağla; kopyala (adımlar ve bağlantılarla, "Copy of ...") | `app/routers/test_cases.py` | FR-05..08 | — | `app/schema.sql` |
| FR-14..17 | shipped | Sprint oluştur, gereksinim ekle/çıkar, sprint durumları (planned → active → closed) | `app/routers/sprints.py` | FR-05..08 | — | `app/routers/sprints.py` |
| TRACE | shipped | İzlenebilirlik matrisi (`/projects/{id}/traceability`): her gereksinim, bağlı testleri, en son çalıştırmanın sonucu ve geçen adım sayısıyla; testi olmayan gereksinim işaretlenir, üstte kapsama oranı | `app/routers/traceability.py` | STATUS, FR-05..11 | — | `app/status_queries.py` |
| UI | shipped | Pebble arayüzü (Baran'ın prototipinin renkleri: taş grisi + amber; giriş sayfasında gözleriyle imleci izleyen, şifre yazılırken arkasını dönen taş karakterler): sol menü (proje sayfalarında proje menüsü), açık/koyu tema (bilgisayarın ayarını izler, tema butonu seçimi tarayıcıda saklar), ana sayfada sayılar ve aktif sprintlerin ilerlemesi; sprint sayfası ve panoda gereksinim adları detaya link; sayfalarda önce liste gelir, işlemler butondur, "+ New ..." formları butonla açılır (hata varsa açık gelir); epic'ler önceliğe göre ve gereksinim sayısıyla; gereksinim filtresi yatay araç çubuğu | `app/templates/base.html`, `app/routers/home.py` | STATUS, FR-14..24 | — | `app/templates/base.html` |
| FR-18..24 | shipped | Test çalıştır (`/tests/{id}/runs`), adım sonucu ve kanıt gir (`/runs/{id}`), durum rozeti; sprint panosu (`/sprints/{id}/board`) ve test geçmişi (`/tests/{id}/history`) | `app/routers/runs.py`, `app/routers/board.py` | STATUS, FR-09..17 | — | `app/status.py` |
| PROGRESS | shipped | Ana sayfada her aktif sprint için günlük ilerleme grafiği: her günün sonunda kaç gereksinim verified (çalıştırma geçmişinden hesaplanır, saklanmaz); iptal edilen çalıştırmalar hiçbir durumda sayılmaz (`test_runs.status`) | `app/progress.py`, `app/routers/home.py` | STATUS, FR-14..24 | — | `app/status_queries.py` |
| AUTH | shipped | Giriş (`/login`) ve çıkış; imzalı oturum çerezi; giriş yapılmadan sayfa açılmaz (`/healthz`, `/readyz` hariç); her form rol tablosuna göre sunucuda kontrol edilir; ilk admin ortam değişkenlerinden | `app/auth.py`, `app/routers/login.py`, `app/main.py` | — | — | `app/auth.py` |
| ONE-SAVE | shipped | Çift tıklamaya karşı koruma: tarayıcıda bir form sayfa yenilenene kadar bir kez gönderilir; sunucuda aynı kişi + aynı adres + aynı içerik 1,5 sn içinde tekrar gelirse işlenmez | `app/main.py`, `app/templates/base.html` | AUTH | — | `app/main.py` |
| FILES | shipped | Çalıştırmanın her adımına kanıt dosyası (PNG/JPEG/WebP/PDF, en fazla 5 MB, tür ilk byte'lardan; TXT/LOG: ad .txt/.log + boş byte yok + UTF-8, her zaman indirilir): run sayfasında küçük resimler, ekleme Admin/QA, silme Admin, audit log'a yazılır; dosyalar veritabanında | `app/routers/attachments.py`, `app/templates/run.html` | FR-18..24, AUTH | — | `app/schema.sql` |
| MEMBERS | wip | Admin üye oluşturur, global rol ve aktifliği yönetir; hesaplar silinmez, giriş yapmış üye kendi rolünü veya hesabını kapatamaz | `app/routers/admin_pages.py`, `app/templates/members.html` | AUTH | — | `app/schema.sql` |
| AUDIT | wip | Audit log: kim, ne zaman, neyi değiştirdi (eski → yeni değer); uygulama işlemleri aynı transaction içinde kayıt yazıyor, Admin/Analyst/QA filtreli sayfadan okuyor | `app/audit.py`, `app/routers/admin_pages.py` | AUTH | — | `app/schema.sql` |

## Status values

`planned` · `wip` · `shipped` · `deprecated`

