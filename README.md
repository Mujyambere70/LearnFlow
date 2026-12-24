# LearnFlow 1.0 · Phase 1

Jean Michel Mujyambere

LearnFlow is a learning platform built with Python 3.12, Flask 3, Jinja, CSS and browser JavaScript. One account covers course enrollment, lessons, discussions, reviews and certificates. The default local database is SQLite. The production configuration targets Neon PostgreSQL and the Fly app `michel-learnflow`.

[Desktop catalog](docs/catalog.png) · [Mobile catalog](docs/mobile.png) · [SQLite results](docs/sqlite.txt) · [PostgreSQL results](docs/postgresql.txt)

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

Visitors can browse published courses, search lesson titles and verify certificates. Ctrl+K or Cmd+K opens search. StudyMate and PyJudge are marked as upcoming. Phase 1 includes Python lab labels and a shared text and AST similarity engine. It does not execute student code.

![LearnFlow catalog](docs/catalog.png)

## Application structure

| File | Responsibility |
|---|---|
| app.py, core_store.py, sso.py | Sessions, login, account roles, TOTP, optional identity providers, CLI commands and request protection |
| db.py, store.py | Startup schema and indexes, transactions, backend selection and mixin order |
| lms_store.py, lms_views.py | Course authoring and approval state, access, quiz checks, Q&A and progress |
| admin_store.py, admin_views.py | Settings, moderation, redacted table downloads, activity records and encrypted snapshots |
| certificates.py, world.py, i18n.py | PDF generation, verification QR, localized dates and progress, six language catalogs |
| similarity.py | Shared cosine comparison of word sequences or Python AST node sequences |

A course returns to draft when edited, even after publication. An instructor must submit it again. Existing certificates retain the original learner name, course title and issue date. The public verification page exposes these details to anyone with the random code. Keep certificates private when needed.

Each lesson accepts Markdown text, an optional short-answer quiz, an HTTPS YouTube or Vimeo link, an MP4 upload up to 25 MB and a PDF, PNG or JPEG attachment up to 4 MB. Raw HTML is escaped. Embedded Markdown images and links are disabled. The application opens approved video links in the browser without fetching the URL on the server. Instructors should provide a transcript in lesson notes. Uploaded files are stored in the database, so large video libraries require a separate storage plan.

## Security and operations

Set a stable, random SECRET_KEY with at least 32 characters. Back it up separately. It protects sessions, TOTP secrets and encrypted backups. A new key cannot decrypt an old backup. For local work, Flask stores a generated key in the ignored instance folder. Production requires both SECRET_KEY and DATABASE_URL. Set PUBLIC_URL to the final HTTPS origin before issuing certificates or configuring sign-in providers.

Five consecutive failed password or authenticator attempts lock the account for 15 minutes. Sessions expire after an hour. TOTP enrollment and account changes revoke affected sessions. To enroll, copy the key shown in Profile into an authenticator and submit the current code. Use a fresh code on the next sign-in.

The admin database viewer displays up to 150 rows. CSV export includes the entire selected table with sensitive fields masked. Backups are encrypted JSON envelopes. They contain account data, media, course records and audit history. Sessions and temporary rate counters are excluded. Restore requires the original secret and an active admin present in the snapshot. Test a restore on a separate database first. Restore replaces application data in a transaction and clears sessions. The default restore request limit is 128 MiB. Set RESTORE_LIMIT_MB before importing a larger file and allow enough memory for decoding.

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

Use a disposable PostgreSQL database with permission to create schemas and a direct connection. Each test creates and removes its own schema. The suite checks both successful and rejected workflows, including concurrent completions, foreign course edits, expired sessions, untrusted uploads, wrong quiz answers and invalid backup files.

For browser QA, install Playwright, Chromium and axe-core separately. Pass the location of axe.min.js. A second argument can specify an existing directory for screenshots. Use disposable data only because the Profile screenshot shows a temporary authenticator key.

```sh
python -m pip install playwright pyflakes bandit
python -m playwright install chromium
npm install --prefix .venv/qa axe-core@4.10.2
python tools/release_check.py .venv/qa/node_modules/axe-core/axe.min.js
python -m pyflakes *.py tests/*.py tools/*.py
python -m bandit -q *.py
```

The browser script checks 14 role-specific views across six languages in light mode at 1200 by 1130 and dark mode at 390 by 844. It runs axe on the English pages in both configurations. Automated checks cannot establish full WCAG compliance. Admin SQL uses a fixed table allowlist. Two Bandit B608 exceptions mark the allowlisted table names for read and restore.

## Deployment preparation

The Dockerfile starts two Gunicorn workers under an unprivileged user. The Fly configuration forces HTTPS and checks /healthz. Provision the app name and a Neon database before deployment. Configure DATABASE_URL with TLS, SECRET_KEY, and optional provider secrets in Fly secrets. The Fly configuration sets PUBLIC_URL to https://michel-learnflow.fly.dev. Use `flyctl deploy` from this folder, then run `flyctl ssh console -C 'python -m flask --app app create-admin'` for initial setup. Confirm that /healthz returns version 1.0. No production credentials are included.
