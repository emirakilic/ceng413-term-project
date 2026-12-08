# AI use log

Course rule: for each use, write which tool, for what task, what we changed, and one
mistake the AI made. Add a new entry every time, while working (not at the end).

| Date | Who | Tool | Task | What we changed / checked | A mistake the AI made |
|------|-----|------|------|---------------------------|-----------------------|
| 2026-12-07 | Emira | Claude (claude.ai) | Explained the term project brief and VibeHub; guided the VibeHub project setup (repo, postgres component, access settings) | Set up the project ourselves in the VibeHub UI, step by step | Said the VibeHub login proxy could be used for the optional roles feature; the wizard showed no SSO provider is set up for our tenant |
| 2026-12-08 | Emira | Claude (claude.ai) | Generated the project skeleton: FastAPI app, health probes, DB schema, status rules with tests, Dockerfile, pipeline, docs | Checked that the GitHub Actions pipeline is green, deployed on VibeHub, opened /healthz and /readyz, created a test project on the live site. Team code review: (fill) | First suggested port 8000 from the VibeHub Python sample; our VibeHub service uses 8080, so the app was changed to 8080 |
| 2026-12-08 | Emira | Claude (claude.ai) | Read the VibeHub image-scan log; found 5 medium CVEs in pip inside the runtime image | Removed pip from the runtime image in the Dockerfile; checked the new scan | The first Dockerfile it wrote left pip in the runtime image, although the VibeHub Node sample removes npm for the same reason |
| 2026-12-08 | Emira | Claude (claude.ai) | Wrote the sprints feature (FR-14 to FR-17): list, create, add/remove requirements, state changes, with tests | Read sprints.py and the tests; ran pytest locally (39 passed); created a sprint, moved it to closed and tried an end date before the start date in the browser | The install steps used `pip install`, which fails on Windows when pip must upgrade itself; changed to `python -m pip install` |
| 2026-12-09 | Pınar | ChatGPT | Proje detay sayfası ve testleri | Ruff geçti, 42 test başarılı, toplam coverage %97,20 | İlk VibeHub yönlendirmesinde Sayfa kapsamı ekranını uygulama önizlemesi sandı |
| 2026-12-09 | Pınar | ChatGPT | Proje detayından epic oluşturma | Başarılı kayıt, boş başlık ve geçersiz öncelik testlerini çalıştırdım | Önceki adımda Ruff ve pytest komutlarını proje ortamını kurmadan önce verdi |
| 2026-12-09 | Pınar | ChatGPT | Epic detayından gereksinim oluşturma | Projeden epic’e geçişi, gereksinim kaydını, boş başlığı ve 404 davranışını test ettim | Bu adımda doğrulanmış hata yok |48 test geçti, toplam coverage %96,39