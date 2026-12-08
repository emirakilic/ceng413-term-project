# AI use log

Course rule: for each use, write which tool, for what task, what we changed, and one
mistake the AI made. Add a new entry every time, while working (not at the end).

| Date | Who | Tool | Task | What we changed / checked | A mistake the AI made |
|------|-----|------|------|---------------------------|-----------------------|
| 2026-12-07 | Emira | Claude (claude.ai) | Explained the term project brief and VibeHub; guided the VibeHub project setup (repo, postgres component, access settings) | Set up the project ourselves in the VibeHub UI, step by step | Said the VibeHub login proxy could be used for the optional roles feature; the wizard showed no SSO provider is set up for our tenant |
| 2026-12-08 | Emira | Claude (claude.ai) | Generated the project skeleton: FastAPI app, health probes, DB schema, status rules with tests, Dockerfile, pipeline, docs | (fill: what we reviewed or changed) | First suggested port 8000 from the VibeHub Python sample; our VibeHub service uses 8080, so the app was changed to 8080 |
