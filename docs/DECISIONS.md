# Decisions

> Lasting tradeoffs only — newest first. Record one when you choose an auth approach,
> a storage model, a library over the platform default, or anything a later session
> could undo by accident. Supersede old entries instead of stacking essays.

## Template

### YYYY-MM-DD — Title

- **Context:**
- **Decision:**
- **Consequences:**
- **Status:** accepted | superseded

### 2026-12-22 — Times are stored in UTC, shown in Türkiye time

- **Context:** The database and the server run on UTC, so every time on the pages was 3 hours behind the clock in Türkiye.
- **Decision:** Times stay in UTC in the database. Pages show them in Türkiye time (fixed UTC+3) with the `local` template filter in `app/templating.py`, which uses the same `LOCAL_TIME` as the sprint progress chart.
- **Consequences:** No table or query changed. A template that shows a time must use `(value | local).strftime(...)`.
- **Status:** accepted

### 2026-12-21 — The prototype's look, colours only

- **Context:** Baran's prototype (`docs/design/pebble-prototype.html`) has a warmer look and a sign-in page with a pebble crew. The demo is the next day, so changing page layouts was too risky.
- **Decision:** Only the colours, type, corners and shadows in `base.html` change (stone greys with an amber accent, light and dark), and the sign-in page gets the prototype's two-panel layout with the crew: their eyes follow the cursor, they turn away while a password is typed, one peeks when the password is shown, they shake after a wrong password. The crew is decoration (`aria-hidden`), keeps still with "reduce motion", and the prototype's demo accounts and shared password are left out. No outside fonts: the prototype's Google Fonts are replaced by the system font. Every page keeps its markup, so no route or test changed.
- **Consequences:** The app looks like the prototype without new risk. The prototype's new layouts (home, requirement trace, step-by-step run) stay for after the demo.
- **Status:** accepted

### 2026-12-21 — One click saves once (double submit)

- **Context:** In other groups' demos, pressing "Save" several times quickly created the same row many times, and the teacher tries this.
- **Decision:** Two layers. In the browser (base.html), a POST form is sent once until the next page arrives. On the server (middleware in `app/main.py`), a POST with the same user, path and body as one in the last 1.5 seconds is not run; the browser goes back to the form's page. The key is a SHA-256 of the three, kept in memory; for a file upload the random multipart boundary is taken out first, so the same file sent twice gives the same key. A POST bigger than 6 MB (one 5 MB file plus fields) or without a length is refused with 413 before it is read, so the guard never loads a large request into memory.
- **Consequences:** Works without JavaScript and against scripts too. The memory is per app instance, which is enough with our one instance; with several instances a database table would be needed. Pressing the same "move up" button twice within 1.5 s counts once.
- **Status:** accepted

### 2026-12-21 — Text logs (.txt, .log) as evidence files

- **Context:** The teacher asks for "screenshots or log files" as evidence; only PNG, JPEG, WebP and PDF were accepted. Text has no fixed first bytes, so the first-bytes rule below cannot recognise it.
- **Decision:** A file that is not an image or a PDF counts as text only when all three hold: its name ends in `.txt` or `.log` (any case), it has no zero byte, and it reads as UTF-8. It is stored as `text/plain` and always sent as a download (`text/plain; charset=utf-8`, `nosniff`, sandbox CSP), never shown inside the site. Other text names (`.html`, `.csv`, `.js`) are refused. The table already existed on the live site, so `schema.sql` drops and re-adds the type CHECK on every start (approved by Emira).
- **Consequences:** A pasted log or a saved console output can be attached as it is. A text file with HTML in it cannot run in our site, because it is only downloaded. Logs in other encodings (for example UTF-16) are refused; save them as UTF-8.
- **Status:** accepted

### 2026-12-21 — Evidence files in Postgres, type from the file's first bytes

- **Context:** The teacher expects screenshots as evidence. On VibeHub the disk is wiped on every restart; object storage (MinIO) would be a new component and a new package two days before the demo.
- **Decision:** An `attachments` table with the file in a BYTEA column, one row per file on one step of one run. Only PNG, JPEG, WebP and PDF up to 5 MB; the type is read from the first bytes, never from the name or the browser. Files are served with `nosniff` and `Content-Security-Policy: default-src 'none'; sandbox`; images inline, PDFs as downloads. Only the latest run gets new files or loses them (same rule as results); evidence of older runs stays. File names keep letters of any language. A step with files cannot be deleted.
- **Consequences:** Files survive restarts and are backed up with the rest of the data, with no new component. Fine for screenshots; large or many files would make the database grow, so MinIO is the next step if that happens.
- **Status:** accepted

### 2026-12-20 — Sign-in with a signed cookie; permissions in one table

- **Context:** The brief's optional part asks for roles, and the teacher expects a sign-in page. Baran's plan gives the role table: everyone reads; Admin and Analyst write epics and requirements; Admin, Analyst and QA write tests; Admin and QA run tests; only Admin deletes.
- **Decision:** `app/auth.py`. Passwords: scrypt with a random salt per user, compared with `hmac.compare_digest`. Session: a cookie "user id . time . HMAC(SESSION_SECRET)", HttpOnly, SameSite=Lax, Secure on HTTPS, 12 hours; the user is loaded on every request, so making someone inactive signs them out at once. One middleware in `app/main.py` sends anyone without a valid cookie to `/login` (the probes stay open) and checks every form against the `PERMISSIONS` table on the server (403 otherwise). Projects and sprints count as planning (Admin, Analyst), like epics. A form not in the table is admin-only, and a test fails if a new form is added without a rule. One error message for a wrong e-mail or password. The first admin comes from `ADMIN_EMAIL` / `ADMIN_PASSWORD`, once. Without a database there are no accounts and no data, so no sign-in is asked.
- **Consequences:** Route files did not change: the whole permission story is one table that can be read in a minute. Buttons are not hidden yet for roles that cannot use them; pressing one shows "Not allowed" and changes nothing. No sign-in attempt limit yet.
- **Status:** accepted

### 2026-12-20 — Own accounts with global roles; an append-only audit log

- **Context:** The teacher expects sign-in with roles and an audit log. VibeHub's login proxy needs an SSO provider, and none is set up for our tenant (seen while creating the project on 2026-12-07). The demo also needs one account per role, which we can create ourselves.
- **Decision:** A `users` table with our own e-mail + password accounts (the sign-in itself comes in its own change) and one global role per person: admin, analyst, qa or viewer. People are never deleted, only made inactive. `audit_log` only grows: a trigger in the database refuses every UPDATE and DELETE, and `user_id` uses `ON DELETE RESTRICT` so a log entry can never lose its author. E-mails are stored in lower case (a CHECK enforces it).
- **Consequences:** Works the same locally, in CI and on VibeHub. Roles are not per project, which is enough for one team. If the login proxy is ever set up, accounts can be linked to it later. Tests can still empty the log with TRUNCATE, which the trigger does not block.
- **Status:** accepted

### 2026-12-20 — Cancelled runs never count; sprint progress is calculated

- **Context:** Runs can now be cancelled (with a reason). The home page also needs a daily "verified" line per sprint.
- **Decision:** `test_runs.status` says whether a run was cancelled. Statuses come from the newest run that was not cancelled (`counted_run_id`); `latest_run_id` stays the newest run of all, so only that one can be changed and cancelling never reopens an older run. Sprint progress is calculated from the run history with the same rules (`app/progress.py`); nothing is stored and the day ends at midnight Türkiye time (fixed UTC+3).
- **Consequences:** One rule for every page. The chart uses today's links and the results runs have now, so a past day can change if a result is edited later; fine for a sprint view, not an audit record.
- **Status:** accepted

### 2026-12-12 — Lists first, forms open from a button

- **Context:** Every page started with a long form and put the list under it; actions were plain links stacked one per line. The team found this hard to scan.
- **Decision:** Pages show the list first. Actions are buttons in one row (links inside `.actions` are styled as buttons, so their markup and the tests stay the same). "+ New ..." forms are hidden until their button is pressed and open by themselves when there is an error to show. Epics are ordered by priority.
- **Consequences:** Same routes and forms, so the server code barely changes. Opening a form needs a few lines of JavaScript in base.html; the form is in the page either way.
- **Status:** accepted

### 2026-12-12 — Pebble look: one stylesheet in base.html, no external assets

- **Context:** The plain first layout looked unfinished for a demo; the team wanted a cleaner look with a light and a dark theme. Many tests check exact HTML (class names, `type="radio"` counts).
- **Decision:** All CSS stays in `app/templates/base.html` with CSS variables for both themes. The theme follows `prefers-color-scheme`; the theme button stores the choice in the browser (`localStorage`), never on the server. No CDN fonts, icon fonts or scripts: icons are inline SVG, the font is the system font.
- **Consequences:** Pages keep their markup and class names, so the existing tests keep working; nothing new to scan or to load from outside. The theme choice is per browser.
- **Status:** accepted

### 2026-12-12 — No delete for projects, epics and requirements; archive instead

- **Context:** The brief asks for archive (FR-01..04), not delete. Every table is linked with `ON DELETE CASCADE`, so deleting an epic would also remove its requirements, their test links, their sprint entries and, through them, the evidence of what was verified.
- **Decision:** Projects can be archived and unarchived; epics and requirements can be edited but not deleted. Same reason as the earlier rule that a step with results cannot be deleted.
- **Consequences:** Traceability and run history stay intact. Wrong entries are corrected by editing; a whole project that is no longer needed is archived.
- **Status:** accepted

### 2026-12-12 — Traceability matrix is calculated on each request

- **Context:** The brief (slide 4) names the chain epic → requirement → test case → step → result. The data already exists in the links and runs.
- **Decision:** `/projects/{id}/traceability` reads it live through `app/status_queries.py`; nothing new is stored.
- **Consequences:** The matrix always agrees with the board and the requirement pages. One query per requirement and test; fine for course-sized projects.
- **Status:** accepted

### 2026-12-08 — Python + FastAPI, server-rendered pages

- **Context:** Course labs use Python; VibeHub ships a FastAPI sample; 15 days to the demo.
- **Decision:** One FastAPI service with Jinja2 templates; no separate frontend.
- **Consequences:** Less code and one deployable; pages reload instead of live updates.
- **Status:** accepted

### 2026-12-08 — Statuses are calculated, not stored

- **Context:** The brief asks for a live status as soon as QA records a result.
- **Decision:** `app/status.py` derives test / requirement / sprint status from step results on each request.
- **Consequences:** No stale status; the rules are pure functions with unit tests.
- **Status:** accepted

### 2026-12-08 — Port 8080, short-lived DB connections

- **Context:** The VibeHub service was created with port 8080; components can restart.
- **Decision:** Listen on `PORT` (default 8080); open a new DB connection per call.
- **Consequences:** Matches the platform; reconnects by design. Fine for this load.
- **Status:** accepted
