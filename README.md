# LearnFlow 1.2 · PyJudge (Phase 3)

Jean Michel Mujyambere

LearnFlow is a learning platform built with Python 3.12, Flask 3, Jinja, CSS and browser JavaScript. One account covers course enrollment, lessons, discussions, reviews and certificates. The default local database is SQLite. The production configuration targets Neon PostgreSQL and the Fly app `michel-learnflow`.

[Desktop catalog](docs/catalog.png) · [Mobile catalog](docs/mobile.png) · [SQLite results](docs/sqlite.txt) · [PostgreSQL results](docs/postgresql.txt) · [Browser results](docs/browser.txt)

## First run

From the repository folder on Linux or macOS, use a Python 3.12 environment.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m flask --app app run
```

Open http://localhost:5000. The database starts empty. Before starting the server you can choose one of the following setups.

- For an empty local demo, set a password of at least 12 characters. Run the commands below. The seed command skips databases that already contain users. It is disabled in production.
- For a real installation, run `python -m flask --app app create-admin` and enter credentials at the prompt. New public registrations are students. An administrator can promote instructors.

```sh
read -rs -p "Local demo password: " DEMO_PASSWORD
export DEMO_PASSWORD
python -m flask --app app seed
unset DEMO_PASSWORD
```

| Demo account | What to try |
|---|---|
| student@learnflow.demo | Enroll in Python Programming from Scratch. Answer 75 in the first lesson and 100 in the second. Download the certificate. |
| instructor@learnflow.demo | Open Builder, save a new course, add a module and lesson, and submit for approval. |
| admin@learnflow.demo | Open Admin, preview the pending course, approve it and inspect the audit log. |

Visitors can browse published courses, search lesson titles and verify certificates. Search for PyJudge to find lessons with Python exercises and linked lessons. Search opens a lesson directly for enrolled students, its instructor and admins. Other visitors see the course outline. Resume lesson opens the first unfinished lesson in module order. Ctrl+K or Cmd+K opens search. Signed-in users can open StudyMate from search or the main menu. Open PyJudge from the same menu or press Ctrl+K to find a problem.

![LearnFlow catalog](docs/catalog.png)

## PyJudge

Open `/code` to search 24 exercises, eight per difficulty. I wrote these as small functions inspired by Ken Youens-Clark's [Tiny Python Projects](https://github.com/kyclark/tiny_python_projects). The exercise text and hints are in English. Navigation and feedback use the six interface languages. Each exercise accepts one argument through `solve` and expects a return value of the specified type. Two examples appear up front. All test inputs and expected values are visible to the browser.

- Review code sends the source to Flask for a read-only AST check. The complexity estimate starts at one and counts branches and Boolean choices. Naming, unused variable and nesting checks are suggestions. They can miss scope-specific cases.
- Run tests creates a disposable worker inside an opaque sandbox. Pyodide 0.27.7 loads from local assets. After startup, a separate timer terminates the worker after five seconds. Network access is blocked in the frame and worker. Browser memory use is still limited by the device.
- Submit runs the suite and sends a signed review ticket, source, duration and a pass flag for each case. The server checks the account, problem, revision, source digest, expiry and replay. It never runs the source. A modified browser can forge results. Use the grades for practice only.
- Each student starts with 6 XP. A hint costs 2 XP once. The first complete solve earns 10, 20 or 30 XP. A perfect quiz and typing at 90% accuracy or better earn 5 XP each once per UTC day. The leaderboard ranks active learners by solved problems, current streak and balance. It shows display names.
- In Builder, choose a graded Python lab when editing a lesson and submit the course for approval. Students need a recorded solve and any existing quiz answer before completing the lesson. Previous free-text lab labels remain optional. Solving an exercise once counts for all lessons that link it.
- Instructors can open Review matches on a problem to see grades for their enrolled learners. Admins can review across the site. PyJudge checks up to 100 recent qualifying successful submissions per problem. It compares normalized syntax and token sequences, ignoring comments and identifier names. Matches above 85% need human review, especially for short tasks with few possible solutions. Stored submissions are included in encrypted backups. CSV and database previews mask source.

[Problem library](docs/pyjudge.png) · [Mobile workspace](docs/pyjudge-mobile.png)

## StudyMate

Open `/study` after signing in. The five tabs share the same session, search, language, theme and course permissions. Migrations run at startup. Make an encrypted backup before upgrading. An older Phase 1 backup restores with empty study tables.

[Flashcards on desktop](docs/study-cards.png) · [Notebook on mobile](docs/study-notes-mobile.png)

| Tab | How to use it |
| --- | --- |
| Flashcards (`/study/cards`) | Review 48 Russian and English pairs in two starter decks. Search words and synonyms in the bundled dictionary. Russian search accepts е in place of ё. Select your own deck to add a word directly from a result. Open a course to link a new private deck. Each review updates that learner's interval and ease using an SM-2 variant. |
| Notebook (`/study/notes`) | Choose a PNG, JPEG or WebP up to 12 MB. OpenCV finds the page outline when possible, corrects perspective and enhances contrast. Tesseract reads English and Russian together. Edit the text before saving. Save and open in Writing sends the latest revision to the summary and comparison tools. Concurrent edits are checked by revision. |
| Writing (`/study/writing`) | Open a saved note or paste text. TF-IDF ranks unique sentences and keeps up to five in reading order. Short inputs may yield fewer than three. Save the generated fill-in-the-blank prompts as a deck. |
| Practice (`/study/practice`) | Review course questions or build a personal topic. Answer three trivia questions in 60 seconds. Type in English or Russian to see words per minute, accuracy, highlighted corrections and frequent errors. Five correct characters count as one word. Extra spaces count as errors. |
| Grades (`/study/gpa`) | Enter each subject, grade and credits. Set a target and remaining credits to see the average needed. The history shows a cumulative average for each scale, weighted by credits from all saved subjects. |

Similarity compares your draft with pasted references, the chosen published course you own or attend, and your last 30 saved drafts. Save a draft for comparison only by opting in. The engine ranks sources by cosine similarity and highlights matching word triples. The originality estimate counts unmatched words, counting overlapping matches once. It cannot prove authorship or check the public web.

US grades use 0 to 4, Russian grades use 2 to 5 and percentages use 0 to 100. ECTS calculations use illustrative percentage values A 95, B 85, C 75, D 65, E 55, FX 45 and F 0. Check the rules at your university before relying on a conversion.

Photos and microphone audio stay on the device. OCR assets load from this app on demand. See `static/vendor/LICENSES.txt` for versions. Use HTTPS or localhost. Pronunciation needs an installed English (US) or Russian voice. Dictation requires a browser that supports local speech recognition and an installed language pack. When those are missing, type or paste text into the same editor. Saving sends the note text and title to the server.


## Application structure

| File | Responsibility |
|---|---|
| app.py, core_store.py, sso.py | Sessions, login, account roles, TOTP, optional identity providers, CLI commands and request protection |
| db.py, store.py | Startup schema and indexes, transactions, backend selection and mixin order |
| study_store.py, study_views.py | Study records, review scheduling, summaries, practice and grade planning |
| lms_store.py, lms_views.py | Course authoring and approval state, access, quiz checks, Q&A and progress |
| admin_store.py, admin_views.py | Settings, moderation, redacted table downloads, activity records and encrypted snapshots |
| certificates.py, world.py, i18n.py | PDF generation, verification QR, localized dates and progress, six language catalogs |
| judge_store.py, judge_views.py, problems.py | Exercises, course gates, reported scores, XP, hints and leaderboards |
| code_reviewer.py | Static review of Python syntax without execution |
| similarity.py | Shared cosine comparison of word sequences or Python AST node sequences |

A course returns to draft when edited, even after publication. An instructor must submit it again. Existing certificates retain the original learner name, course title and issue date. The public verification page exposes these details to anyone with the random code. Keep certificates private when needed.

Each lesson accepts Markdown text, an optional short-answer quiz, an HTTPS YouTube or Vimeo link, an MP4 upload up to 25 MB and a PDF, PNG or JPEG attachment up to 4 MB. Raw HTML is escaped. Embedded Markdown images and links are disabled. The application opens approved video links in the browser without fetching the URL on the server. Instructors should provide a transcript in lesson notes. Uploaded files are stored in the database, so large video libraries require a separate storage plan.

## Security and operations

Set a stable, random SECRET_KEY with at least 32 characters. Back it up separately. It protects sessions, TOTP secrets and encrypted backups. A new key cannot decrypt an old backup. For local work, Flask stores a generated key in the ignored instance folder. Production requires both SECRET_KEY and DATABASE_URL. Set PUBLIC_URL to the final HTTPS origin before issuing certificates or configuring sign-in providers.

Five consecutive failed password or authenticator attempts lock the account for 15 minutes. Sessions expire after an hour. TOTP enrollment and account changes revoke affected sessions. To enroll, copy the key shown in Profile into an authenticator and submit the current code. Use a fresh code on the next sign-in.

The admin database viewer displays up to 150 rows. CSV export includes the entire selected table with sensitive fields masked. Backups are encrypted JSON envelopes. They contain account data, media, course records, private study records and audit history. Sessions and temporary rate counters are excluded. Restore requires the original secret and an active admin present in the snapshot. Test a restore on a separate database first. Restore replaces application data in a transaction and clears sessions. The default restore request limit is 128 MiB. Set RESTORE_LIMIT_MB before importing a larger file and allow enough memory for decoding.

## Optional identity providers

Set both `<PROVIDER>_CLIENT_ID` and `<PROVIDER>_CLIENT_SECRET` for the providers you want. Unconfigured buttons stay hidden. The callback path is case sensitive.

| Variable prefix | Callback path |
|---|---|
| GOOGLE | /auth/Google/callback |
| GITHUB | /auth/GitHub/callback |
| MICROSOFT | /auth/Microsoft/callback |
| YANDEX | /auth/Yandex/callback |
| APPLE | /auth/Apple/callback |
| FACEBOOK | /auth/Facebook/callback |

Register the full callback URL with the provider. Microsoft defaults to personal accounts. Set MICROSOFT_TENANT to the specific directory ID for an organization. Apple requires a signed client secret with a valid expiry and a production HTTPS callback. First sign-in creates a student identified by provider and subject, with an internal address under sso.invalid. Matching names or emails never merge accounts automatically.

## Tests

```sh
python -m unittest discover -s tests -v
TEST_DATABASE_URL='postgresql://localhost/learnflow_test' python -m unittest discover -s tests -v
```

The suite includes 31 platform tests, 32 StudyMate tests and 22 PyJudge tests. Run the OCR check with Chromium and DejaVu Sans installed. It checks a generated bilingual page, local asset requests, saved text, simulated local dictation, language pack installation, voice selection and Russian typing.

Use a disposable PostgreSQL database with permission to create schemas and a direct connection. Each test creates and removes its own schema. The suite checks both successful and rejected workflows, including concurrent completions, foreign course edits, expired sessions, untrusted uploads, wrong quiz answers and invalid backup files.

For browser QA, install Playwright, Chromium and axe-core separately. Pass the location of axe.min.js. A second argument can specify an existing directory for screenshots. Use disposable data only because the Profile screenshot shows a temporary authenticator key.

```sh
python -m pip install playwright pyflakes bandit
python -m playwright install chromium
npm install --prefix .venv/qa axe-core@4.10.2
python tools/ocr_check.py
python tools/judge_check.py
python tools/release_check.py .venv/qa/node_modules/axe-core/axe.min.js
python -m pyflakes *.py tests/*.py tools/*.py
python -m bandit -q *.py
```

The browser script checks 30 role-specific views across six languages in light mode at 1200 by 1130 and dark mode at 390 by 844. It runs axe on the English pages in both configurations. Automated checks cannot establish full WCAG compliance. Admin SQL uses a fixed table allowlist. Two Bandit B608 exceptions mark the allowlisted table names for read and restore.

## Deployment preparation

The Dockerfile starts two Gunicorn workers under an unprivileged user. The Fly configuration forces HTTPS and checks /healthz. Provision the app name and a Neon database before deployment. Configure DATABASE_URL with TLS, SECRET_KEY, and optional provider secrets in Fly secrets. The Fly configuration sets PUBLIC_URL to https://michel-learnflow.fly.dev. Use `flyctl deploy` from this folder, then run `flyctl ssh console -C 'python -m flask --app app create-admin'` for initial setup. Confirm that /healthz returns version 1.2. No production credentials are included.

### Container and release checks

```sh
docker build -t learnflow:1.2 .
bash tools/container_check.sh
```

The check starts a temporary container with production settings and a disposable SQLite database. It verifies the non-root user, version, login page and OpenCV asset. For a build behind a trusted TLS proxy, pass `--secret id=build_ca,src=/etc/ssl/certs/ca-certificates.crt` to Docker. The build mounts the CA file for package installation only.

The release workflow in `.github/workflows/deploy.yml` verifies both databases, browser layouts, accessibility, OCR and the container. Production deployment is disabled until you provision the Fly app and configure its secrets. Set the GitHub Actions secret `FLY_API_TOKEN` to an app-scoped deploy token in the production environment. Set the repository variable `FLY_DEPLOY_ENABLED` to `true`, then run LearnFlow release on main. Keep provider credentials in Fly secrets only.

On a device with a supported browser, open Notebook and select a language. If Dictate offers Install local dictation, click it to download that language pack, then select Dictate again. Voice playback uses local system voices only.
