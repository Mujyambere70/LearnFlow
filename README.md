# LearnFlow 1.5.1 · Continuity update

[![LearnFlow release on main](https://github.com/Mujyambere70/LearnFlow/actions/workflows/deploy.yml/badge.svg?branch=main)](https://github.com/Mujyambere70/LearnFlow/actions/workflows/deploy.yml)

Jean Michel Mujyambere

LearnFlow is a learning platform built with Python 3.12, Flask 3, Jinja, CSS and browser JavaScript. One account covers course enrollment, lessons, discussions, reviews and certificates. The default local database is SQLite. The production configuration targets Neon PostgreSQL and the Fly app `michel-learnflow`.

[SQLite results](docs/v151/sqlite.txt) · [PostgreSQL results](docs/v151/postgresql.txt) · [Browser results](docs/v151/browser.txt)

## Verification and deployment

LearnFlow_v1.5.1_source.zip contains 61 Flask URL rules including static files and 55 tables with 259 fields. Run `python tools/release_files.py` from the reviewed commit to export into ../output/v1.5.1. The previous logs in docs/ describe earlier releases. See [PROGRESS.md](PROGRESS.md) for current evidence and outstanding checks.

The archived 1.5.1 build passed 168 tests on both SQLite and PostgreSQL. The browser check covered 778 page loads and 72 expected denials. Automated checks cannot establish full WCAG compliance.

### Changes in 1.5.1

- A course containing a Python lab needs all lessons complete and at least one separate server-checked question or deck result before a new certificate can be issued. The check can come from another lesson in that course. Add a check to coding-only courses. Old certificates are preserved. A new track cannot rely on a legacy coding course without evidence.
- The V151Mixin migration adds lesson_checks. Back up the entire database before upgrading. Existing practice records provide no evidence for the new table.
- Offline copies, drafts and pending operations belong to one account. Sync before signing out. Offline devices cannot detect remote revocation until they reconnect. Use a private browser profile.
- Install production dependencies on Linux x86-64 with Python 3.12 using `python -m pip install --require-hashes -r requirements.lock`. Verify Fly region, memory, PostgreSQL media persistence and the separate notification process before setting FLY_DEPLOY_ENABLED. Keep credentials outside the repository.

### Automatic pushes and deployment

The 1.5.1 source was published to [GitHub](https://github.com/Mujyambere70/LearnFlow/commit/cf2f991aaac9d1620bfc8c0c957d4e22c64f8834). The [release workflow](https://github.com/Mujyambere70/LearnFlow/actions/workflows/deploy.yml) verifies pushes to main and pull requests. Only the current main commit can deploy. The live health check compares the served revision with the tested Git SHA. A failed smoke check marks the run failed. It does not roll back database changes.

**One-time setup in a trusted clone** with Bash, Python 3, Git, gh and flyctl. Sign in with an account that can administer this repository and deploy michel-learnflow. Check that the [production environment](https://github.com/Mujyambere70/LearnFlow/settings/environments) exists and restrict it to main. Keep any existing reviewer requirements. Confirm that the Fly PostgreSQL DATABASE_URL uses TLS, SECRET_KEY has at least 32 characters, and a native backup is available. Verify the database region, the Singapore 512 MB machine plan and the cost of hourly temporary machines. Deployments can incur charges.

```bash
gh auth login
gh auth setup-git
flyctl auth login
bash tools/enable_auto_push.sh
bash tools/enable_deploy.sh --confirm-production
```

The first script checks Git write access, preserves existing hooks and installs a post-commit hook in this clone only. It accepts the project's standard HTTPS or SSH origin. Pass github as the argument if that is the remote name. Every main commit pushes the branch including any earlier unpushed commits. Use feature branches for drafts. Check staged changes for private data. Use LEARNFLOW_NO_PUSH=1 for a local commit or run `git config --local --unset learnflow.pushremote` to disable the hook. A failed push leaves the commit local.

The second script checks Fly secret names and a passing main run. It preserves any existing production FLY_API_TOKEN or creates an app-only token valid for 90 days. Rotate it before expiry. It sets the repository variable FLY_DEPLOY_ENABLED to true and starts a fresh verified release. To pause future deployments, run `gh variable set FLY_DEPLOY_ENABLED --body false -R Mujyambere70/LearnFlow`. Inspect the web machine and scheduled reminder workflow after the first deployment. Revert a bad code change with a new commit after checking database compatibility.

### Earlier release recovery

The separate sanitized bundle contains one snapshot with no older history. Inspect it using the following commands.

```sh
git clone LearnFlow_v1.5.1_sanitized.bundle learnflow-review
cd learnflow-review
git status
```

For an existing repository, copy the reviewed snapshot into a clean checkout of the authorized repository, preserving its .git directory. Check for local configuration before staging. Do not force-push an unrelated root commit.

```sh
git switch -c release/learnflow-phase7
git add -A
git diff --cached --stat
git commit -m "Verify LearnFlow and prepare Phase 7 release"
git push -u origin release/learnflow-phase7
```

For a direct deployment from the app folder, first confirm the target, take a native database backup and provision production secrets. Use an authenticated Fly CLI with app deployment access. These commands create or update billable resources.

```sh
flyctl status --app michel-learnflow
flyctl deploy --ha=false --remote-only --app michel-learnflow
flyctl scale count web=1 --app michel-learnflow
flyctl status --app michel-learnflow
python - <<'PY'
import requests
for path in ('/healthz', '/', '/login', '/register', '/static/manifest.json'):
    response = requests.get('https://michel-learnflow.fly.dev' + path, timeout=30, allow_redirects=False)
    print(path, response.status_code)
    if response.status_code != 200 or (path == '/healthz' and response.json() != {'ok': True, 'version': '1.5.1'}):
        raise SystemExit(1)
PY
```

Keep FLY_DEPLOY_ENABLED disabled until the production environment is ready. Test and CI account values are synthetic. Never reuse them as production credentials.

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
- For a new installation, run `python -m flask --app app create-admin` to create a Manager. Then run `python -m flask --app app designate-owner` and confirm the intended account. Existing installations must designate the first Owner explicitly. Public registration creates students.

```sh
read -rs -p "Local demo password: " DEMO_PASSWORD
export DEMO_PASSWORD
python -m flask --app app seed
unset DEMO_PASSWORD
```

All three accounts use the same password you entered at the local prompt. There is no default password. Running the seed command again will leave existing passwords unchanged. On the live site, register your own account. The demo logins are local only.

| Demo account | What to try |
|---|---|
| student@learnflow.demo | Enroll in Python Programming from Scratch. Answer 75 in the first lesson and 100 in the second. Download the certificate. |
| instructor@learnflow.demo | Open Builder, save a new course, add a module and lesson, and submit for approval. |
| admin@learnflow.demo | The local demo explicitly makes this account Owner. Open Admin, preview the pending course, approve it and inspect the audit log. |

Visitors can browse published courses, search lesson titles and verify certificates. Search for PyJudge to find lessons with Python exercises and linked lessons. Search opens a lesson directly for enrolled students, its instructor and admins. Other visitors see the course outline. Resume lesson opens the first unfinished lesson in module order. Ctrl+K or Cmd+K opens search. Signed-in users can open StudyMate from search or the main menu. Open PyJudge from the same menu or press Ctrl+K to find a problem.


## Phase 6

Open Paths to build a draft or join a track. The empty database demo includes Python Backend Engineer Track and International Academic Success Track. Instructors and Owners can create tracks and cohorts. Managers need the separate paths.manage and cohorts.manage abilities. Grant analytics.view for aggregate reports. Check any extra page rules under Abilities.

The student menu includes personal analytics, Portfolio and Notifications. Portfolio links are private until published. Ask LearnFlow runs locally by default. See [the Phase 6 report](docs/LearnFlow_Phase6_Report.md) for calculation rules, permissions, privacy limits and the route inventory.

## Run reminders separately

Start the worker with the same database, SECRET_KEY and PUBLIC_URL as the web process. A local demo needs a shared, stable key. The first command runs continuously. The second runs a single cycle for an external scheduler.

```sh
python reminder_worker.py
python reminder_worker.py --once
```

The Singapore web machine can stop when idle. With FLY_DEPLOY_ENABLED set and the app deployment token configured, GitHub Actions starts a temporary Fly console machine each hour at minute 17 UTC. It runs one batch using the current release and the same Fly secrets. Delivery and retries wait for the next scheduled run. Jobs can be delayed. Monitor the reminders workflow and use its manual trigger for a catch-up run. No continuously running worker is provisioned. The monthly budget is an estimate, not a spending cap.

Set credentials through Fly secrets. Never put real keys in this repository. Leave optional providers unset for local search and in-app reminders only. Opt in under Notifications.

| Feature | Configuration |
|---|---|
| Gemini | GEMINI_API_KEY and GEMINI_MODEL |
| Groq | GROQ_API_KEY and GROQ_MODEL |
| Brevo | MAIL_FROM and BREVO_API_KEY |
| SMTP with implicit TLS | MAIL_FROM, SMTP_HOST, SMTP_PORT (default 465), SMTP_USER and SMTP_PASSWORD. Leave BREVO_API_KEY unset. |
| Telegram | TELEGRAM_BOT_TOKEN and the user's own private chat ID in settings |
| Web Push | HTTPS, VAPID_PRIVATE_KEY, VAPID_PUBLIC_KEY and VAPID_SUBJECT. Use a URL-safe public key. |

Before upgrading, take a native database backup and save the application key securely. The built-in export and restore tools do not include Phase 6 tables. Run a full database recovery offline with workers paused. Reconcile revocations, delivery history and consent before restarting. Do not replay old queued messages without checking the current recipients.

## Phase 5

Read the [release and migration guide](docs/LearnFlow_Phase5_Report.md) before upgrading. Keep a database-native backup and preserve the application secret. Existing Admins become Managers with no grants and must sign in again. The only initial Owner is the account explicitly selected in the server console. The application stores processed images in its database. Use persistent PostgreSQL storage in production.

- `/admin/my-profile` edits staff details and 2FA. A personal filter changes the activity display. Audit events remain append-only.
- `/admin/team` and `/admin/abilities` are Owner-only. Manage roles, check permissions, set UTC expiry and require additional page permissions.
- `/admin/cms` manages versioned pages, notices, six-language label overrides, graphics, KPI cards, schedules and uploaded images. Draft, publish and roll back per slot.
- `/admin/catalog` and `/admin/problems` manage courses, modules, lessons, attached quizzes and browser exercises.
- `/admin/data` provides table search, sorting, CSV updates with a signed preview, confirmation and redacted audit events. See the migration guide for eligible columns and access rules.
- `/admin/audit` shows recent immutable events. Owners retain the overview, masked CSV downloads and encrypted content restore.

## Phase 4

See the [release audit](docs/LearnFlow_Phase4_Report.md) for all 36 route patterns, 27 database tables, exercises and verification results. Back up the database before upgrading. Startup adds the deadlines and sync receipts tables and five indexes.

- Open the student dashboard at `/` to resume work, check deadlines and grades, find due cards and start the daily exercise.
- In Notebook, select **Summary → cards → quiz** after scanning or dictating. The saved deck and quiz use the corrected text.
- In Builder, choose a problem or one of your nonempty or built-in decks and optionally set a deadline. Practice-only lessons complete on a full pass. Required questions are checked separately. Browser Python scores are self-reported, including when a lesson contributes to a certificate.
- On a private device open `/offline` over HTTPS or localhost. Choose **Save for offline use** and wait for setup. Local copies are readable in the browser profile. Open the workspace to refresh your saved notes, cards and Python exercises. When reconnected, keep LearnFlow open with the same account until all changes sync. Sign-out, account changes or clearing site storage can remove pending work.

## PyJudge

Open `/code` to search 27 exercises with 111 public test cases, nine exercises per difficulty. I wrote these as small functions inspired by Ken Youens-Clark's [Tiny Python Projects](https://github.com/kyclark/tiny_python_projects). The exercise text and hints are in English. Navigation and feedback use the six interface languages. The 24 function exercises accept one argument through `solve` and check the returned type and value. Roll call, Running balance and Word podium use a zero-argument `solve()`. For those three problems the worker supplies a fresh input stream per case and checks printed text exactly, including the final newline. Output is capped at 4,096 characters per console case. Two examples appear up front. All test inputs and expected values are visible to the browser.

- Review code sends the source to Flask for a read-only AST and symbol table check. The complexity estimate starts at one and counts branches and Boolean choices. Naming, unused variable and nesting checks are suggestions. They can miss scope-specific cases.
- Run tests creates a disposable worker inside an opaque sandbox. Pyodide 0.27.7 loads from local assets. After startup, a separate timer terminates the worker after five seconds. Network access is blocked in the frame and worker. Browser memory use is still limited by the device.
- Submit runs the suite and sends a signed review ticket, source, duration and a pass flag for each case. The server checks the account, problem, revision, source digest, expiry and replay. It never runs the source. A modified browser can forge results. Treat all claims as practice only.
- Each student starts with 6 XP. A hint costs 2 XP once. The first complete solve earns 10, 20 or 30 XP. A perfect quiz and typing at 90% accuracy or better earn 5 XP each once per UTC day. The leaderboard ranks active learners by solved problems, current streak and balance. It shows display names.
- In Builder, choose a Python practice lab when editing a lesson and submit the course for approval. Students need a recorded solve and any existing quiz answer before completing the lesson. Previous free-text lab labels remain optional. Solving an exercise once counts for all lessons that link it.
- Instructors can open Review matches on a problem to review practice results for their enrolled learners. Owners can review across the site. PyJudge takes up to 100 qualifying successful submissions per problem, considering one per learner before second and third attempts. It shows the strongest earlier match in that comparison order for each submission. It compares normalized syntax and token sequences, ignoring comments and identifier names. Matches above 85% need human review, especially for short tasks with few possible solutions. Stored submissions are included in encrypted backups. CSV and database previews mask source.


## StudyMate

Open `/study` after signing in. The five tabs share the same session, search, language, theme and course permissions. Migrations run at startup. Make an encrypted backup before upgrading. An older Phase 1 backup restores with empty study tables.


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
| flow_store.py, flow_views.py | Dashboard queries, linked quizzes, completion, offline data and reconciliation |
| lms_store.py, lms_views.py | Course authoring and approval state, access, quiz checks, Q&A and progress |
| admin_store.py, admin_views.py | Settings, moderation, redacted table downloads, activity records and encrypted snapshots |
| roles.py, enterprise_schema.py | Staff grants, profile and role changes, migration and database guards |
| records.py, cms_store.py | CSV transactions, website versions, media processing and catalog management |
| ecosystem_schema.py, ecosystem_views.py | Phase 6 tables, indexes and HTTP routes |
| paths.py, cohorts.py | Ordered stages, badges, study rooms and peer feedback |
| insights.py, portfolio.py | UTC charts and student resume export |
| assistant_search.py | Scoped search and opt-in external answers |
| reminders.py, reminder_worker.py | Notification preferences, outbox and scheduler |
| certificates.py, world.py, i18n.py | PDF generation, verification QR, localized dates and progress, six language catalogs |
| judge_store.py, judge_views.py, problems.py | Exercises, course gates, reported scores, XP, hints and leaderboards |
| code_reviewer.py | Static review of Python syntax without execution |
| similarity.py | Shared cosine comparison of word sequences or Python AST node sequences |

A course returns to draft when edited, even after publication. An instructor must submit it again. Existing certificates retain the original learner name, course title and issue date. The public verification page exposes these details to anyone with the random code. Keep certificates private when needed.

Each lesson accepts Markdown text, an optional short-answer quiz, an HTTPS YouTube or Vimeo link, an MP4 upload up to 64 MB and a PDF, PNG or JPEG attachment up to 4 MB. Raw HTML is escaped. Embedded Markdown images and links are disabled. The application opens approved video links in the browser without fetching the URL on the server. Instructors should provide a transcript in lesson notes. Uploaded files are stored in the database, so large video libraries require a separate storage plan.

## Security and operations

Set a stable, random SECRET_KEY with at least 32 characters. Back it up separately. It protects sessions, TOTP secrets and encrypted backups. A new key cannot decrypt an old backup. For local work, Flask stores a generated key in the ignored instance folder. Production requires both SECRET_KEY and DATABASE_URL. Set PUBLIC_URL to the final HTTPS origin before issuing certificates or configuring sign-in providers.

Five consecutive failed password or authenticator attempts lock the account for 15 minutes. Sessions expire after an hour. TOTP enrollment and account changes revoke affected sessions. To enroll, copy the key shown in Profile into an authenticator and submit the current code. Use a fresh code on the next sign-in.

The admin database viewer shows 150 rows per page. Use Previous and Next to browse older entries. The Activity page shows 100 events per page and supports filters by event and account ID. CSV export includes the entire selected table with sensitive fields masked. Backups are encrypted JSON envelopes. They contain account data, media, course records, private study records and audit history. Sessions and temporary rate counters are excluded. Restore requires the original secret, a current Owner present in the snapshot and matching account IDs, roles and activation states. Live credentials, grants, page rules and security history stay in place. Test a restore on a separate database first. Restore replaces application data in a transaction and clears sessions. The default Owner restore request limit is 512 MiB. Older single-token archives are limited to 128 MiB. Set RESTORE_LIMIT_MB before importing a larger file and allow enough memory for decoding.

## Registration and lesson videos

Email registration asks for a full name and password confirmation. Phone and learning goals are optional and editable from Profile. Both registration and login offer configured providers. Use Profile > Sign-in methods to connect a configured provider to an existing account. Enter the current LearnFlow password and a fresh authenticator code if enabled. A successful connection keeps the same courses, role, progress, certificates and user ID. Other devices are signed out. A new email registration can go directly to the connection page.

On the first sign-in through a provider, choose Connect existing account or create a student account. A verified Owner email opens the Owner confirmation step described below. A new student can add email and password immediately. For older provider-only accounts, open /connections, choose Add email and password and confirm the same provider again. Use an unused email. After adding a password you can connect more providers, remove one, review recent access and end other sessions. Students and instructors can also change their password here. Staff use their back-office profile for password changes.

To move a provider between profiles, sign in to its current profile first. Establish a separate password login on it before disconnecting. Then connect the provider from the desired profile. Each profile keeps its own records. There is no automatic data merger or transfer of grades, permissions or certificates.

In Builder, choose a Lesson video or supply an external video URL. Ten original English micro-lessons with synthetic narration and WebVTT captions are bundled in static/lessons. These clips are public assets. Keep restricted videos in the authenticated MP4 upload feature. Save the lesson and submit the course for approval.

## Optional identity providers

Set both `<PROVIDER>_CLIENT_ID` and `<PROVIDER>_CLIENT_SECRET` for the providers you want. Unconfigured buttons stay hidden. The callback path is case sensitive.

| Variable prefix | Production redirect URI |
|---|---|
| GOOGLE | https://michel-learnflow.fly.dev/auth/Google/callback |
| GITHUB | https://michel-learnflow.fly.dev/auth/GitHub/callback |
| MICROSOFT | https://michel-learnflow.fly.dev/auth/Microsoft/callback |
| YANDEX | https://michel-learnflow.fly.dev/auth/Yandex/callback |
| APPLE | https://michel-learnflow.fly.dev/auth/Apple/callback |
| FACEBOOK | https://michel-learnflow.fly.dev/auth/Facebook/callback |

Register the full callback URL with the provider. Microsoft defaults to personal accounts. Set MICROSOFT_TENANT to the specific directory ID for an organization. Apple requires a signed client secret with a valid expiry and a production HTTPS callback. A provider is identified by its name and stable subject. Matching names or email claims cannot link profiles. A provider-only student receives an internal address under sso.invalid until adding password sign-in. The login_proofs table holds short-lived, single-use requests for at most five minutes of validity. No provider access tokens are stored. Expired requests are removed on provider callbacks and outstanding requests are cleared on restore. This table is outside backup, CSV and dashboard data.

Run python tools/connection_check.py to exercise the Authlib redirect, callback and repeat login against a local simulated provider. Production checks require real provider credentials and the account holder's consent.

## Tests

```sh
python -m unittest discover -s tests -v
TEST_DATABASE_URL='postgresql://localhost/learnflow_test' python -m unittest discover -s tests -v
```

The suite includes 31 platform tests, 32 StudyMate tests, 31 PyJudge tests, 14 Phase 4 tests, 21 Phase 5 tests, 21 Phase 6 tests 8 Phase 7 tests and 11 continuity tests. Run the OCR check with Chromium and DejaVu Sans installed. It checks a generated bilingual page, local asset requests, saved text, simulated local dictation, language pack installation, voice selection and Russian typing.

Use a disposable PostgreSQL database with permission to create schemas and a direct connection. Each test creates and removes its own schema. The suite checks both successful and rejected workflows, including concurrent completions, foreign course edits, expired sessions, untrusted uploads, wrong quiz answers and invalid backup files.

For browser QA, install Playwright, Chromium and axe-core separately. Pass the location of axe.min.js. A second argument can specify an existing directory for selected demonstration screenshots. Use disposable data only.

```sh
python -m pip install playwright pyflakes bandit
python -m playwright install chromium
npm install --prefix .venv/qa axe-core@4.14.1
python tools/ocr_check.py
python tools/judge_check.py
python tools/office_check.py
python tools/learning_check.py
python tools/focus_check.py /tmp/learnflow-focus
python tools/offline_check.py .venv/qa/node_modules/axe-core/axe.min.js
python tools/release_check.py .venv/qa/node_modules/axe-core/axe.min.js
python -m pyflakes *.py tests/*.py tools/*.py
python -m bandit -q *.py
```

The browser script checks 61 role-specific views across six languages in light mode at 1200 by 1130 and dark mode at 390 by 844. English checks add the remaining exercise workspaces and a missing page. The suite injects axe in every language and checks 72 restricted requests. Run the separate focus test with the normal content security policy. Automated checks cannot establish full WCAG compliance. Admin SQL uses a fixed table allowlist. Bandit B608 annotations cover reviewed table, column and trigger identifiers from fixed internal lists.

## Deployment preparation

The Dockerfile starts two Gunicorn workers under an unprivileged user. The Fly configuration forces HTTPS and checks /healthz. Provision the app name and a Neon database before deployment. Configure DATABASE_URL with TLS, SECRET_KEY, and optional provider secrets in Fly secrets. The Fly configuration sets PUBLIC_URL to https://michel-learnflow.fly.dev. Use `flyctl deploy` from this folder, then run `flyctl ssh console -C 'python -m flask --app app create-admin'` followed by `flyctl ssh console -C 'python -m flask --app app designate-owner'` for initial setup. Confirm that /healthz returns version 1.5.1. No production credentials are included.

### Container and release checks

```sh
docker build -t learnflow:1.5.1 .
bash tools/container_check.sh
```

The check starts a temporary container with production settings and a disposable SQLite database. It verifies the non-root user, version, login page and OpenCV asset. For a build behind a trusted TLS proxy, pass `--secret id=build_ca,src=/etc/ssl/certs/ca-certificates.crt` to Docker. The build mounts the CA file for package installation only.

The release workflow in `.github/workflows/deploy.yml` verifies both databases, browser layouts, accessibility, OCR and the container. Production deployment is disabled until you provision the Fly app and configure its secrets. Set the GitHub Actions secret `FLY_API_TOKEN` to an app-scoped deploy token in the production environment. Set the repository variable `FLY_DEPLOY_ENABLED` to `true`, then run LearnFlow release on main. Keep provider credentials in Fly secrets only.

On a device with a supported browser, open Notebook and select a language. If Dictate offers Install local dictation, click it to download that language pack, then select Dictate again. Voice playback uses local system voices only.

## Recovery and account changes

Pause reminders and let running batches finish before restoring content. Restoring signs users out, clears pending verification codes, cancels pending and leased deliveries, and restores server-check evidence when the archive contains it. Older archives cannot recreate missing evidence. The snapshot is not a full database image. Use a native database backup and review sharing and notification consent before reopening a recovered installation.

Telegram requires TELEGRAM_BOT_TOKEN on the server. Start a private chat with the configured bot. Under Reminders request a verification code, then tick Telegram and enter the same chat ID and the eight digits within five minutes. Leave both blank to keep an already verified destination. SSO-only placeholder addresses cannot receive email.

Run `python tools/load_check.py` for a disposable SQLite sample. Use `python tools/access_check.py chromium firefox webkit` after installing the Playwright engines to check keyboard order, localized errors and reflow.

## Editing courses and uploading video

Open Admin > Catalog > Open Builder. Owners and Managers with catalog access can edit any course. Instructors edit their own courses and submit drafts for approval. Select a different module in a lesson to move it inside the same course. Use Save and publish to publish the complete course in one transaction. Other save buttons return it to draft. Catalog contains the ordering, feature, approval, unpublish and protected deletion controls.

Choose the spoken language and select an MP4 (maximum 64,000,000 bytes). Automatic transcription starts on selection. For a saved upload, use Transcribe video. Keep the tab open. Check names, numbers, punctuation and timing before saving. For timed captions, enter one line per cue, for example `0 4 Hello` followed by `4 8 Welcome back` on the next line. Times are seconds, ordered without overlap. Plain paragraphs also work as a transcript without timed captions. Students can open Transcript and download timed captions in WebVTT format.

Speech recognition runs in a local browser worker. The first use downloads about 64 MB of model and runtime files from this site. No external transcription API receives the video. The saved upload and text go to LearnFlow. Use a current browser with WebAssembly SIMD and a supported audio codec. Automatic transcription is limited to 45 minutes per clip and a 15 minute timeout between progress updates. Split long recordings, or enter text manually. Device memory, audio quality and language affect results. External links are not transcribed. Replacing an upload clears its previous transcript.

Docker installs the pinned, checksum-verified assets automatically. For a local checkout, run `python tools/speech_assets.py` from the repository root before using speech recognition. Run `python tools/video_check.py` with Playwright Chromium installed. This uses synthetic accounts and a bundled lesson.

### Video size, captions and recovery

New uploads use 1 MiB database blocks. The player reads only blocks that intersect a requested byte range. Earlier single-file media remains readable. These are stored on the configured database and count toward its storage and transfer limits. The 64 MB limit is per upload. Base64 storage adds about one third. Avoid uploading an entire video library without reviewing database capacity. A slow connection can still time out during an upload.

Transcription transfers one 60-second section at a time after browser audio decoding. A slow or low-memory device may require shorter clips. Review the output and check the boundaries between sections. To reuse existing captions, select a video first and import a UTF-8 WebVTT, SRT or plain text file. Importing captions stops the active transcription. Check timestamps before saving. Undo restores one previous transcript. The transcript limit is 60,000 characters. Search and jump to a timestamp from an enrolled lesson. Playback speed and text export are in the Transcript section.

Archives containing video blocks store the encrypted application data and an ordered series of encrypted file records. Restore needs this release or newer. Keep the downloaded JSON unchanged. A missing, reordered or invalid file record aborts the transaction. This export still does not replace a native PostgreSQL backup. GitHub Actions uses two disposable PostgreSQL databases to test native export, restore, table counts and last Owner protection. It never uses the production database for this rehearsal.

## Python studio

The three Python courses each contain four modules, 14 labs including two projects and a final exam. Watch the trace, open the transcript, submit all four practice cases, then complete ten multiple-choice questions and a written question. Each final requires all earlier lessons, the written answer and at least eight correct choices out of ten. Full project extensions use a self-review rubric. A certificate records course completion with server-checked questions. Browser practice and local project quality are not independently verified.

Builder accepts additional lines in the form `prompt | correct | other | other`. Put `!final` on a separate first line to create an exam. The source and example tests are public educational material. These are open study checks, unsuitable for proctored grading.

The production installer runs once with LEARNFLOW_PYTHON_CATALOG=python-studio-1 and the existing disabled catalog instructor. An audit receipt prevents overwriting later edits. No student enrollment changes are needed. Do not enable the flag on an empty database.

The Docker build uses a separate Linux x86-64 stage for the videos. It verifies the [Piper LJ Speech model](https://huggingface.co/rhasspy/piper-voices/tree/main/en/en_US/ljspeech/medium) and uses offline neural speech synthesis, FFmpeg and Pillow. No voice runtime is needed on the web machine. For a local rebuild, run `docker build --target films -t learnflow-films .` from the project root. Dependencies and model files are downloaded before rendering. Keep the rendering step isolated with `RUN --network=none` even though the code requests that ONNX Runtime disable telemetry. A local run triggered an outbound connection warning. Avoid running the model directly on a networked host.

The build preserves the ten original videos in Git. It generates 45 new films and new narration for six originals in a separate directory. Each retry starts from lossless speech and adjusts gain before limiting peaks. FFmpeg checks the decoded AAC after each pass. Clips outside the accepted loudness range or with a nonnegative true peak still fail the build.

## Finding a submission

Open /results from Today or My progress. Course quiz results use the course's enrollment and access checks. PyJudge shows personal practice submissions and elapsed time. StudyMate lists completed quizzes, flashcards and typing tests. The practice result card moves into view after Submit, including on narrow screens. A failed save can leave the browser test count visible. Check Results before repeating a request when a save is unconfirmed.

StudyMate removes the answer key when a new attempt is graded. Starting a new exercise clears prompts from completed attempts older than one day and removes unfinished attempts older than one day. Scores survive this cleanup. Previously deleted records cannot be recovered from this page.

The Owner overview shows reminder queue counts and whether required channel settings are present. A configured channel still needs working credentials and a reachable provider. The scheduled job checks for due work hourly, so a retry may be delivered later than its earliest eligible time.

## Practice access and operations

StudyMate course practice uses ordinary lesson questions. Final exams stay inside the lesson flow. Opening or grading an unfinished course or deck attempt checks current access and the question set again. Restart unfinished attempts created before course references were added. The original owner of a completed attempt can still view the score after the course closes. Obsolete prompts are hidden. Repeating Finish in the browser returns the original score.

In Admin, open Reminders to check the start time, last completed batch, pending queue and failed deliveries. The first run after upgrade initializes the status. A two-hour gap triggers a warning. A completed batch can include cancelled jobs or retry attempts. It does not confirm that an external provider delivered messages. Users with an existing Web Push subscription can move it to their current browser in Reminders.

Run `python tools/load_check.py` against disposable SQLite data. Release CI uses 16 synthetic PostgreSQL readers and checks a native restore. The workload covers lesson reads, a graded submission and receipt, results, StudyMate, PyJudge, reminders, learning paths, analytics and the dashboard. Timings cover Flask test-client operations and exclude public network latency.

## Checking a release and quiz receipts

Owners can open **Admin > Running release** to compare the commit served by the current machine with GitHub Actions. A failed verification blocks its own deployment. The red entry stays in the history after a later release succeeds. During rollout, check the revision header on more than one request if several machines are serving traffic. A checkout without a valid build revision displays "Revision unavailable".

A theory quiz opened in the browser has a fresh attempt ID. Sending the same answers again from that form returns the saved result, including after a lost response. Changing an answer or loading a fresh form counts as a new attempt. The receipt contains a score, with no raw answers. Older forms without an attempt ID can still submit, but lack replay protection.

For a longer caption check, install FFmpeg with libx264, the local speech assets and Playwright Chromium, then run `bash tools/check_pause.sh`. This builds a temporary 44-minute, 59-second fixture with narration at the start and at minute 44. It checks for captions during the quiet interval and tests the student transcript tools. Continuous speech and noisy classrooms need separate review.

## Results, offline recovery and video checks

Students can open **Results** in the main navigation for the latest PyJudge and StudyMate scores and the three latest theory attempts, then **Theory quiz** for paginated lesson and exam receipts. Only current enrollments in published courses appear. The links open the saved score or return directly to the assessment.

When an offline change is rejected because the original no longer exists or its format has changed, open the offline workspace. Review the saved text, use **Save a separate copy** for a note, or select **Sync** to retry. Removing a pending item requires confirmation. A conflicting note edit creates a separate copy. Sign-out still clears private local data, including pending work.

In Builder, clear **Transcribe on upload** before selecting a video to import existing captions without loading the speech model. Automatic transcription defaults to off when the browser reports data saving or at most 2 GB of device memory. Other browsers start with it enabled. When enabled, it still decodes the full recording in the browser.

The GitHub and Fly builds render independently. Each build decodes the 55 bundled films and validates caption timing before packaging. The Owner can open **Admin > Running release > Video and caption checks** to see durations, caption counts and SHA-256 digests of the bundled files. These checks cover media integrity. They cannot establish that the narration is clear or that a translation is accurate. The report excludes privately uploaded lessons.

## Returning to your work

- From **Results > PyJudge**, select **Open this submission** to edit a particular saved answer. It uses today's tests. Opening the page never executes Python or changes XP. Tab indents a selection, Shift+Tab removes one level and Escape then Tab leaves the editor.
- On lesson videos, **Save position on this device** stores one playback point for the lesson and account. Use **Resume video** or **Remove**. Replacing an uploaded video invalidates the position. Clearing local data or signing out removes it. This is independent of lesson completion.
- Ask LearnFlow searches transcripts from accessible published courses locally. Transcript text is excluded from external provider context. A question about code, theory or StudyMate results can open the corresponding Results tab.
- **Reminders** shows unread items, pages of 20 messages, and external delivery history in pages of ten. The retry timestamp is the earliest eligible time. The scheduled worker may run later. A service accepting a message does not establish that anyone received or opened it.
- For an optional long browser check, use `bash tools/check_narration.sh` after installing local speech assets and Playwright Chromium. FFmpeg combines existing lesson audio into a 44:59 test video and repeats it as needed. This checks processing and playback, not the accuracy of every word. The fixture is temporary and never uploaded to production.


## Reviewing and recovering work

- **Theory quiz** shows missed question numbers for new attempts. A failed quiz links to its saved score. Reopen the current lesson to retry. If the questions or grading key changed after the form opened, review the new version before submitting again.
- **PyJudge** links to the exact saved submission. **Save draft on this device** and **Load draft** share one local copy per account and problem with the offline workspace. Loading is manual in the online editor. Drafts do not award XP. Use a private browser profile. Signing out clears all local drafts, bookmarks and pending changes. Cancel the warning and open **Offline workspace** to sync pending changes first.
- **Builder** can download edited captions before you save the lesson. Timed lines export as WebVTT. Plain text exports as TXT. If a transcription fails or you cancel it, the editor keeps the text present when transcription started.

When two tabs edit one StudyMate note, the older tab keeps your unsaved text in the editor. Open **Review** to compare the newer note and use **Save a separate copy** to keep your version. If the network drops during offline conflict recovery, repeating the same operation returns the existing copy while it is still available.

## Study planner and attempt filters

Students can open **Study planner** from the menu or dashboard. **Upcoming deadlines** and **Overdue** include unfinished lessons in published courses and assignments in joined cohorts. A saved private submission counts as submitted. Sharing it with the cohort is optional. Submitting the same text again keeps its current visibility and feedback. Changing the text replaces the submission, removes earlier reviews and makes the replacement private. If an older tab conflicts or the deadline passes while you write, copy your text from the recovery box before leaving.

**Download upcoming deadlines** creates an iCalendar snapshot. Lesson dates are all-day events. Assignments use UTC, so calendar apps may display them in local time. The file contains upcoming titles and links. Keep it private. It has no automatic updates. An imported event can remain in your calendar after you finish a lesson or submit an assignment.

In **Results > Theory quiz**, select **Needs review** or **Passed** to filter individual attempts. A failed attempt stays in history after a successful retry. **Progress** shows the pass rate for each assessment type over 7, 28 or 84 days, including retries in published courses where you are currently enrolled.

If you subscribe to reminders and LearnFlow has no completed batch in the last two hours, **Reminders** displays current counts for due flashcards and unfinished assignments due within 24 hours. Opening the page checks your data directly. It sends no messages. The scheduled workflow can run late, so use **Study planner** to check upcoming work.

## Larger practice banks and long transcripts

In **StudyMate > Practice**, select a range of up to 20 questions. The course list follows the instructor’s quiz order and excludes final exams. Personal topic questions are sorted by question text. Open **Recent unfinished quizzes** to find up to five recent untimed quizzes. Each remains available for 24 hours if you still have access to its material. Returning to a quiz restores the questions. Submit your answers before leaving if you want a score.

After a written course practice quiz, **Retry missed questions** opens a separate attempt for up to 24 hours. The original score stays in Results. The questions must still be accessible and have unambiguous answers in the current course. A retry uses the current answer key. Lesson exams and card-based completion requirements are separate from this practice tool.

Long transcripts display 50 lines at a time. Search covers the full text. Clear the search to return to the first page. In Builder, you can undo a replacement to retrieve edited caption text after selecting a new video. Check the timing before saving it with the new recording.

## Weekly goals and personal tasks

Open **Study planner > Set weekly goal** to choose a target in minutes. The week runs from Monday to Sunday in UTC. Only distinct minutes recorded by LearnFlow count. Today shows the goal, minutes left and active study days. Removing the goal keeps the activity history.

Use **Add personal task** for your own deadlines. Change the date, mark the task complete or reopen it from **Completed tasks**. If another tab changes the same task, check the latest version before saving again. Deletion requires confirmation and is permanent. Personal tasks do not trigger outgoing reminders. Upcoming task titles and links appear in your downloaded calendar. Keep that file private.

The two new tables, weekly_goals and personal_tasks, are created at startup. Use a database-native backup for full recovery. Like other Phase 6 data, these tables are outside the application content export.

## Quiz drafts, review and reports

- On a lesson quiz or an untimed StudyMate quiz, choose **Save draft on this device** and later **Load draft**. The copy is local to this browser and account. Signing out or clearing site data removes it. A draft earns no credit and cannot extend an attempt. Save your answers before leaving and submit to receive a score.
- **Results > Review list** groups unsuccessful attempts by unfinished lesson or unsolved PyJudge problem. Passing removes the item from the list and keeps the earlier scores in Results.
- Use **Download scores** in Theory quiz, StudyMate or PyJudge to export all available pages in that tab. Theory filters apply to the CSV. Files omit answers and source code. PyJudge scores are client-reported practice. Download your own source separately and inspect it before running it.
- **My certificates** includes links to issued course and path awards. Print a personal progress summary or save it as a PDF. The summary is unofficial. Use the verification links to check individual awards.
- Open **Builder > Course progress** for lesson totals and a CSV. Owners can see every course and instructors can see their own. Only active enrolled students count. A learner with three attempts and one pass contributes three attempts, one learner who tried and one who passed. Small groups may still be identifiable from totals.

## Moving study materials

In Notebook, filter titles or download the current editor text, including unsaved changes. In Flashcards, download a deck as JSON and import it under a new title. Each import accepts up to 500 unique pairs and 2 MB of UTF-8 JSON. Review schedules, account details and course links stay out of the file. Check the text before sharing it.

## Recovering work and checking practice results

In **Notebook**, choose **Save draft on this device** to keep the title and note text in this browser. Use **Load draft** to recover them. If the saved note has changed, loading the local draft makes the next save create a separate note. You can also choose **Save a separate copy** directly. Sign-out clears local drafts.

In **Writing**, **Save draft** stores a private text copy on your account. Open **Saved drafts** to load, download or permanently delete a copy. Saving an edited draft creates a new entry. Saving the same text twice reuses its existing entry. The latest 30 saved drafts are included in similarity checks and can match your own work. References are excluded from saved draft text.

New topic quizzes keep the topic name. **Retry missed questions** uses the current answers in that personal topic, for up to 24 hours after submission. Changing a question's answer invalidates an unfinished attempt containing the old answer. Start a fresh attempt to use the new key. Older unnamed topic scores remain available. Assigned deck quizzes still use the full sample.

**Results** filters apply to both the visible pages and the CSV. StudyMate and PyJudge offer **Passed** and **Needs review**. StudyMate also separates timed-out quizzes and typing. A timed-out quiz counts as needing review. Typing has speed and accuracy rather than a quiz grade. StudyMate exports can contain your topic names.

**My progress > Daily activity** shows the last 7, 28 or 84 UTC days and exports the same rows, including days with no activity. Counts cover recorded minutes, flashcard reviews, completed StudyMate attempts, submitted code and theory attempts in current published enrollments. Each retry counts. Only recorded minutes contribute to the weekly goal.

In **Builder > Course progress**, select **Needs review** to put lessons with the most learners who tried without passing first. This view and its CSV include counts of failed attempts with written or multiple-choice errors. The two counts can overlap. Older receipts may lack missed choice positions.

## Finding courses, managing grades and checking feedback

- **My courses** at `/learning` lists your published enrollments. Filter by active or completed courses, or search by title, author or tag. The main catalog now pages through matching lessons in groups of 50. Signed-out visitors can still search public lesson titles.
- In **Flashcards**, use **Browse cards** to search both sides and filter by review status. Due includes new cards. You can change or delete your own cards outside assigned decks. Changing the text resets just that card's review schedule. An unchanged save keeps its rating. Sync the offline workspace before editing and refresh its saved copy afterwards. Earlier cohort snapshots stay separate.
- For more than 20 cards, choose a numbered practice set or keep using the random quiz. The numbered sets cover the deck in its stored order. Adding, editing or deleting cards can change where a set starts. Assigned quizzes keep their normal sample and grading rules.
- Open **Grades > Semester history** to correct a saved semester, remove it with confirmation or download subject grades and credits. The **Cumulative target** uses all saved semesters on the selected scale. Required averages round up to two decimal places. This is a planning estimate. Check institutional rules separately.
- **My submissions** at `/submissions` links to your current cohort work. You can filter for feedback and download your own text. A host's **Review progress** page and CSV count work shared by current members, excluding the host. Withdrawing sharing removes a submission from those counts. Your previously received feedback stays visible to you.
- To check a GitHub screenshot, open **Admin > Running release** and paste 7 to 40 hexadecimal characters from the start of its commit ID. A match compares that prefix with the build serving your request. Use the full ID for an exact comparison. A different ID alone cannot tell you the order of two builds. Check the deployment step in the linked workflow history.

## Planning a study week

In **Study planner > Add personal task**, expand **Repeat task**. Choose 1 to 16 dates and an interval of one day, one week or two weeks. The first date is included. These are separate tasks. Changing one date leaves the others alone. Retrying the same form with the same dates and title does not create another set. Open a fresh form to intentionally create another set.

**Next 7 days** starts today in UTC. Move through up to 12 seven-day windows. The calendar download includes all upcoming entries in the selected window, even when they span several pages. **Calendar alerts** requests a display reminder one day before each event. Your calendar app decides how to handle imported alerts. Past alarm times can be skipped. The file contains task titles and does not update after import.

## Comparing your Python submissions

On **PyJudge**, filter by progress, difficulty and search text. A previous solve still counts if a later attempt fails. Open a problem and choose **Submission history**. Pick A, then B. The comparison runs from A to B in the order you chose. Expand either version to see the saved code. Changing the page keeps A selected. Comparisons use your own submissions for the same available problem. The original scores are browser reports against the tests at submission time.

## Scanning notes on a phone

Select **Use less memory for the next photo** before choosing an image. The preview uses at most 1,280 pixels on the long side and skips automatic cropping. The browser still needs to decode the original image. If it reports at most 2 GB of device memory or data saving is enabled, LearnFlow starts in this mode and selects a single language. Choose English, Russian or both before extraction.

Stop cancels insertion of a pending scan. **Undo last insertion** restores the text before the last scan or dictation segment, until you edit the form again. If the note is full, copy the extra text from the separate box before leaving. It stays on this page only.

## Reviewing reminders

In **Reminders**, mark a message unread to return to it later. This does not resend anything. Owners can open **Admin > Reminders > Reminder report** for the current status of entries created in the last 7 or 28 days. The CSV groups totals by channel without addresses or content. In-app counts cover posted notices. External acceptance cannot establish whether a recipient saw the message.

## Choosing what appears in a portfolio

Open **Portfolio**, save your headline privately and select the sections to share. A new public copy includes your name and headline. Projects, language results, course certificates, learning paths and Python practice are optional. Learning path verification can reveal the courses and programming problems in that path.

**Private preview** shows the selected content before publication. **Selected sections · PDF** downloads that selection without publishing it. **Download PDF resume** still exports the complete private resume. If you change a saved portfolio, the previous link stops working. A published copy does not pick up later profile changes, awards or solves. You can replace or revoke it at any time. Copies downloaded by other people remain on their devices.

New links last 7, 30 or 90 days, with 30 days selected initially. The server checks the deadline on every request. The reminder worker removes expired copies. Older live links still include all sections and future updates. The portfolio page identifies these links so their owners can replace them. Public copies are stored outside the general database preview and the application content archive. Include the new `portfolio_links` table when making a native database backup.

## Managing learning paths

Students can search path and stage titles, filter by enrollment or completion, and jump to the next stage. A check on an individual requirement does not skip the earlier stages. Badge order and the evidence required for a certificate remain unchanged.

Draft authors can edit stage names and requirements or move a stage up and down. If another tab changed the draft, review the current order before resubmitting. Publishing locks the stages. **Path progress** and its CSV show active learner totals, badges earned and the number working toward each next badge. Owners can view every published path. Instructors can view their own. Managers need their own path, active path management and analytics grants, and any additional analytics page permission.

## Finding and downloading notes

Use **StudyMate > Notebook > Search and export notes**. Search matches the saved title or body. Select up to 15 notes on one page to download a private ZIP with numbered UTF-8 text files. Each file starts with the original title. Refresh your selection if a saved revision changes. Local drafts and unsynced edits are not included.

## Sign-in settings

Owners can open **Admin > Sign-in methods** to see each callback URL and the names of missing settings. An empty or whitespace-only value does not enable a provider. The page never prints credential values. A configured provider still needs a real sign-in test with the registered callback.

## Reviewing missed questions

Open **Results > Theory quiz > Saved result**. For new attempts, **Questions to review** lists missed prompts and links each one to the matching field in the lesson. An old score stays available when questions change. LearnFlow hides the prompts if the saved quiz version no longer matches or the exam is locked.

In **Builder > Course progress > Question analysis**, an instructor can see which questions learners missed most often. The CSV and the page show both incorrect attempts and the number of distinct learners who missed a question. The report covers active students enrolled in the course. It includes retries and mistakes on passing exams. It omits raw responses and answer keys. Older scores without a version stay out of this report. A change to the lesson quiz, practice requirement or application secret can change which attempts match.

## Daily schedule and alerts

Open **Study planner > Today** and choose a date in UTC. The schedule lists unfinished personal tasks, lessons and cohort assignments, including closed assignments. Downloads include upcoming items on the selected day across all pages.

To receive a daily alert, select both **In-app** and **Daily planner alert** in **Reminders** and save. The scheduled worker adds one private inbox entry per UTC date when a personal task or lesson is due and unfinished. The entry links to the date and contains no task titles. It stays in the inbox after completion. The current schedule reflects any changes. The worker must run during that day for the entry to appear. This option sends nothing to email, Telegram or web push.

Cohort hosts can choose **Extend deadline** on an assignment, including one that has closed. Choose a later UTC date in the future. Submissions, feedback and sharing choices stay in place. LearnFlow cancels queued reminders for the former date. An external message already being sent can still arrive. Each new deadline has its own reminder window for members who have yet to submit. Download a new calendar to get the changed time.

## Restricting an older portfolio link

Under **My portfolio**, choose the sections and expiry, select **Keep the old address and stop live updates**, then preview and publish. Existing recipients can use the same link until expiry. It now shows a fixed copy. Leave the box clear to create a different address and invalidate the old one. If you take no action, older live links retain their previous behavior.

The new quiz_editions, planner_alerts and task_extensions tables are installed on startup. Use a native database backup for full recovery. The content archive does not include these tables.

## Planning another attempt

Open **Results > Review list** after an unsuccessful quiz or PyJudge submission. Use **Schedule review** to pick today or a later UTC date. Each unfinished item has one private review date. The same panel lets you change it or remove it. Passing the quiz or solving the exercise clears it from the planner. The original course deadline and attempt record stay in place.

Reviews appear on the dashboard, in the day and week views, and in calendar downloads. Download a fresh calendar after changes. The optional daily in-app alert now covers due reviews too. It groups them with other work for that date and leaves the titles out of the message.

## Recovering notebook text

Open a saved note in **StudyMate > Notebook > Version history** and choose **Enable history for this note**. History starts when you turn it on. It keeps up to five earlier versions as you save changes, including edits that sync from offline mode. Unsaved drafts stay outside the history. Open any earlier version to read it. Restoring it saves a new revision. Confirming **Turn off history** removes the earlier versions and keeps the current text.

For a sideways photo, select **Rotate right** before extracting text. You can stop automatic cropping. If cropping fails, you can still use the original preview. If the note fills up, download the extra text as a TXT file before leaving the page. A smaller preview reduces memory use, but the browser still has to decode the photo.

## Course edits and recovery

Reload any Builder tabs opened before the upgrade to get the new edit check. If another editor changes the course first, Builder keeps their save and shows your submitted text on a conflict page. Copy what you need, open the latest version, and select any files again. The check applies to the whole course, even when two editors work in different modules. Moderation, confirmed CSV edits and content restores also invalidate open forms.

The application creates review_plans, course_edits, note_history_settings and note_versions at startup. Use a native database backup for full recovery. These tables are outside the content archive. Restoring content keeps existing history for matching notes with the same owner and advances their revision. Notes missing from the archive and their histories are removed.

## Editing another member

Under **Admin > Team**, search by name, role or email. Open the member and choose **Edit personal details**. The Owner can correct the name, phone, learning goals or bio, replace or remove a photo, change the activity filter for staff and correct an existing password account's login email. The page also supports clearing a temporary login lock and signing a member out on all devices. Role, activation and deletion controls remain in Team. Managers cannot edit another member's profile.

Confirm with your own Owner password. A concurrent change returns the latest details for review. Changes end the member's sessions and pending account connections. An email change cancels pending email reminders and removes the old subscription. The member can subscribe again. Audit events record field names without copying their private contents. The member can see the change in recent sign-in activity.

Students and instructors can change their passwords in **Sign-in methods**. Staff use **My profile**. The Owner can also help a member recover access under **Admin > Team > Manage sign-in**.

## Checking live integrations

**Admin > Sign-in methods** shows the last completed sign-in or connection per provider since this feature was installed. An attempted redirect, a cancelled login and a pending choice do not count. To connect an existing account, start from **Sign-in methods** while signed in. Use the exact callback addresses in the table above. Client IDs and secrets belong in the host's secret settings. Leave unregistered providers disabled. Do not purchase memberships or enable billable plans for this configuration.

**Reminders > Delivery settings** offers Web Push on the production HTTPS site. With no VAPID environment settings, the app generates an identity once, encrypts the private key in the database and shares it with the scheduled worker. Existing operator settings take priority. Partial settings disable automatic setup. Preserve the application secret and a native database backup together in secure storage. Changing the secret without migrating encrypted data can disable push and other features.

Select Web Push, save, grant browser permission and choose **Send test to my subscribed browser**. Enter the eight digits shown in the notification within ten minutes. Only that confirmation marks receipt. Each account can request one test per minute. Changing the subscription clears the previous confirmation. Tests use the saved browser destination. They send no course data. Email and Telegram still need their own operator settings.

**StudyMate > Notebook > Test scanner on this device** runs a local OCR sample with the selected language. It shows the elapsed time in milliseconds and leaves the note and preview intact. The first run may include model loading. A sample result cannot measure the memory needed for a particular camera photo. Use the smaller preview for large photos.


## Owner sign-in and existing student accounts

Sign in with the Owner email and password to open **Admin**. Open **My profile > Sign-in methods** and connect each available provider once. Complete that provider's sign-in and confirm your LearnFlow Owner password and authenticator code if enabled. A provider with a verified email matching the Owner account can also show this confirmation directly on sign-in. LearnFlow uses the provider's account ID for later visits. A matching display name or email alone grants no privileges.

If a provider is already attached to a student profile that uses only that provider and has no second factor, you can keep both profiles. Confirm the Owner connection to open Admin on normal sign-ins. Expand **Open original student profile** on the login page for the original coursework. Disconnecting the provider from the Owner account removes this shortcut. Existing student records stay with the student. Accounts with their own password or authenticator keep their separate sign-in. No records are merged automatically.

## Helping a member recover access

The Owner can manage sign-in for students, instructors and managers. Search **Admin > Team**, expand the member and open **Manage sign-in**. Check the member's identity before making changes. Each operation requires the Owner password and any enabled authenticator code. It ends the member's sessions, invalidates pending account confirmations and records the action.

- Set or correct the login email and issue a unique temporary password. Give it to the member privately. It expires in 24 hours. The member must replace it before opening the account. Reissue it if it expires.
- Disable password sign-in when a usable connected provider remains. Changing the email or disabling the password also stops email reminders.
- Block or allow a provider for one account. Disconnect removes the link. Restoring a disconnected link requires the member to authenticate with the provider again.
- Reset a lost authenticator. The member should enroll a new authenticator in their profile right away.

Owners use their own **My profile** and **Sign-in methods** pages. No form displays saved passwords, provider tokens or two-step keys. The system keeps account recovery settings, provider restrictions and Owner links in the private password_resets, provider_blocks and owner_routes tables. Use a native database backup to preserve these settings.

Before making a member an Owner, review blocked providers and finish any pending password replacement. A student who shares a sign-in method with an Owner needs the Owner to disconnect the shortcut before moving to a staff role.

## Compare study periods

Open **My progress > Daily activity** to compare the last 7, 28 or 84 completed UTC days with the previous period of the same length. An active day has a recorded minute, a flashcard review, a finished StudyMate attempt, a PyJudge submission or a theory attempt. The longest streak counts consecutive active days within each period. A change of -2 means two fewer than in the previous period.

The comparison CSV includes both date ranges and the change for each measure. The separate daily CSV still includes today. Both downloads use the signed-in student's records.

## Disable or enable a team member

Sign in as an Owner and open **Admin > Team**. Choose **Active** or **Disabled**, then search for the member or filter by role. Expand the member and choose **Disable member** or **Enable member**. Review the name, email, sessions and recent status changes. Confirm with your Owner password and a fresh authenticator code if enabled.

Disabling a member blocks password and linked sign-ins and ends all server sessions. It cancels queued reminders and invalidates the member's cohort invitations. A message already handed to a provider cannot be recalled. Courses, notes, submissions, feedback and login methods stay on file. Feedback from a disabled account is hidden from the cohort and its review counts.

An offline device can still display locally saved work while disconnected. The updated workspace checks the session on reconnection or when the tab becomes visible online. Revocation clears the workspace, including unsynced local changes. Ask the member to sync first if their work needs to be saved and access can safely continue until then.

Enabling the member requires a fresh sign-in. Earlier sessions and invitation codes stay invalid. A manager needs new permissions in **Admin > Abilities**. Role changes are separate from account status. Owners cannot disable their own account.

## Sign-in help

Use **Sign in** with the same method you used to join. For a Google or GitHub account, select the correct identity when the provider opens. A provider-only member can sign in with that button and use **Profile > Sign-in methods > Add email and password** to set a LearnFlow password. An existing Owner connection opens Admin. Use **Open original student profile** for separate coursework on the same Google account.

- If another user is signed in, sync local work and use **Switch account** on the login page. Switching signs out this device.
- If two-step verification is on, enter the current six digits on the next screen. The second step expires in five minutes. Each code works once.
- If you received a temporary password, enter it on the login page and again when setting your new password. It expires after 24 hours. Five failed login attempts on a password account lock it for 15 minutes.
- On **Need help signing in?**, enter your LearnFlow email or full account ID. The public page gives the same answer for all identifiers. The form never sends a password or a code. It does not change your credentials.

Owners can open **Admin > Team > Sign-in requests**. A request can be made by anyone. Verify the member independently before changing access. Check for an active account, a temporary lock, a pending or expired password and available providers. Use **Manage sign-in** for a new temporary password or lost authenticator. Use **Edit personal details** to clear a temporary lock. Deliver temporary passwords privately. Close unrelated requests without making changes.

There is one pending request per eligible active member for up to seven days. The queue is private to Owners. It requires no email provider. Owners should keep another connected method available for their own account.

### Activate an instructor account

While signed out, open [Sign in with a temporary password](https://michel-learnflow.fly.dev/login/activate). Enter the email shown under **Admin > Team** and the latest temporary password supplied privately by the Owner. Enter a different password of at least 12 characters twice. If the account uses an authenticator, enter a fresh code. Choose **Change password and sign in** to open Builder.

A temporary password is valid for 24 hours. An expired password needs a replacement from the Owner. The activation link contains no account details or secrets. Sharing the link alone does not grant access. To use Google or GitHub later, connect it from **Profile > Sign-in methods** after activation.

## Course checks, revision and practice history

Open **Builder > Course checks** to see a lesson-by-lesson review and download a CSV. Instructors can check their own courses. Owners and managers with catalog access can check the courses they manage. The review counts theory questions and Python tests, checks for missing video blocks and timed captions, and flags unavailable exercises. A coding course needs a server-checked question or deck for certificate eligibility. The report never exports answer keys or student submissions.

These checks are advisory. A reading can be useful without a video. Play uploaded videos, listen to the sound and review captions in context. The external video flag asks an instructor to open the link manually. The server does not contact outside video hosts during a review.

Students can open **My courses** from the navigation bar. Previous and Next follow the syllabus. Moving between lessons gives no credit. **Track reading for 5 minutes** counts quiet reading while the lesson has focus. It stops on tab changes, window blur, leaving the page or after five minutes. Activity, video playback and reading share one record per student per UTC minute. This is an estimate of participation. It cannot measure attention.

Open **Multiple-choice practice** from an enrolled course or **StudyMate > Practice**. Work through ten questions at a time, see each result and revisit the linked lesson. The server checks the current answers. Changed questions require a fresh attempt. Practice excludes final exams, awards no XP and cannot complete lessons. The original short-answer practice is still available.

**PyJudge > Submission history** shows the failed test numbers for new attempts. Earlier attempts retain their saved totals. Course instructors see the best percentage with the test count from that same submission. The editor can download the current text as a Python file without submitting it. Keep this file private on shared devices.

Practice tests run on the learner's device. The stored test outcomes are browser reports. Only use them as practice feedback. A certificate records the course requirements met in LearnFlow. It cannot establish independent authorship.

### Verification before a release

- Run the unit suite on both databases. Run tools/learning_check.py to check mobile practice, keyboard focus, reading controls and a draft download. The release workflow checks both new pages with axe, including the manager's catalog permissions.
- Use an isolated copy for tools/load_check.py. This sample measures the application and database on the test host. It cannot predict public traffic, network latency or simultaneous video streaming.
- For human review, use one student and one instructor on test accounts. Follow a lesson with TalkBack or VoiceOver, change the language, submit an incorrect answer and return to the lesson. Check that the selected answer, result and navigation are announced clearly. Record the device, browser, language and any missed announcements. Check the same flow on a low-memory phone before claiming device support.
