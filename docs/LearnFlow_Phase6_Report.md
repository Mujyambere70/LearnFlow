# LearnFlow 1.5 | Phase 6

I started from the Phase 5 commit 3e962f3 after checking its 129 passing tests on both databases. I added 14 Flask routes and 17 tables. The new pages use the existing sign-in, permissions, theme and navigation. The application version is available at /healthz.

## Tracks and evidence

At /paths an Instructor or Owner can create a track. A Manager needs paths.manage. Only the author edits a draft. Add stages in order, choose courses and Python exercises and undo the last stage if needed. Publishing requires at least two stages and one published course. It freezes the requirements so a later edit cannot change the rules for current learners. The optional empty-database demo includes Python Backend Engineer Track and International Academic Success Track.

Joining checks existing course certificates and solved problems. If a student finishes stage 3 before stage 2, the stage 3 badge waits until the gap closes. A unique database key prevents a repeated completion from issuing a second certificate. ReportLab creates the combined PDF. Its Segno QR code opens /verify/track/<code> with links to the recorded course completions and a separate list of browser-reported problem solves.

Anyone with the verification link can check the record. The link proves LearnFlow issued it. A course can include practice lessons. Python runs in the learner's browser and the server cannot independently confirm the test result.

## Cohorts and reviews

Instructors, Owners and Managers with cohorts.manage can host rooms. The host can replace or revoke the invite. The server stores its digest. Every room request checks membership. Sharing a personal deck or note creates a snapshot. Later private edits stay private.

Assignments have UTC deadlines. Work starts private, including when a student replaces it. The author chooses whether to share a submission for review. A peer can leave one review with accuracy, clarity and evidence scores from 1 to 5 and written feedback. Students cannot review themselves. The host can hide shared work, remove feedback or block a member. Hosting gives no access to private submissions.

The leaderboard totals positive XP from Monday UTC through today, starting no earlier than the member's joining day. Awards earlier on that same UTC day count. XP includes practice and is unsuitable for independent grading.

## Reading the SVG charts

Students see their own data at /analytics. The Owner and Managers with analytics.view and any additional page permission see aggregate results at /admin/analytics. Staff totals cover active student accounts. Select 7, 28 or 84 UTC days including today. Empty count buckets show zero. Missing rates show No data. Collection of study minutes, quiz events and recall events starts at upgrade. I did not estimate older events.

| Measure | Calculation |
|---|---|
| Weekly study hours | Distinct active minute records divided by 60, grouped by Monday. Partial weeks use only the selected days. A focused learning page checks for recent activity once a minute. This estimates study time and misses offline time. |
| Retention | Self-ratings of at least 3 divided by all recorded reviews. Offline reviews use sync time. |
| Python topic accuracy | Passed cases divided by all reported cases in that topic. Retried submissions count. |
| GPA | All saved semester averages in save order, weighted by credits. Each grading scale has a separate chart. |
| Enrollment funnel | Lifetime distinct students, then those enrolled, then those with a certificate for an enrollment. |
| Course completion | Lifetime certified enrollments divided by all enrollments. |
| Quiz pass rate | Perfect on-time attempts divided by submitted non-typing attempts in the period. |
| Daily activity | Distinct students with an active minute that UTC day. |
| Top problems | Eight problems with the most submissions during the period, including retries. |

## Portfolio and assistant

At /portfolio a student can save projects, skills and language scores privately and download a PDF resume with certificate QR links. Publishing shares the name, profile, self-reported details, certificates and current and future Python solves with anyone holding the link. Saving changes or revoking sharing invalidates that link. Earlier downloads and separate certificate links remain available.

Ask LearnFlow ranks matches locally across published courses the user can study or teaches, personal notes and flashcards, built-in cards, visible FAQs and navigation guidance. Local use requires no model key. The server allows 15 requests per user per minute and up to 3 external requests within that limit.

Each external question needs explicit consent. The request can contain the redacted question and up to three matched course or FAQ titles. Lesson bodies, note text, card content, grades and submissions are excluded from retrieval for transfer. Redaction uses patterns and can miss sensitive text. Keep private details out of questions. Titles are treated as untrusted data. The assistant has no tools and results appear as plain text. Provider calls use 3-second connection and 8-second read timeouts, reject redirects and fall back to local matches on failure. Model availability and pricing depend on the provider.

## Delivery and recovery

All four channels start off. At /notifications choose in-app, email, Telegram or Web Push. The worker checks scheduled cards daily, assignments within 24 hours and a weekly Owner summary. That summary combines the current lifetime funnel and completion rate with the previous UTC week's quiz rate. A new card without a review schedule does not trigger a reminder.

A unique account, channel and event key suppresses duplicate queue entries. SQLite serializes claims. PostgreSQL skips rows locked by another worker. A worker gets a 180-second lease and rechecks eligibility before delivery. Only the current lease can finalize the job. Failures wait 1, 5, 30 and 120 minutes. The fifth failure moves the entry to the dead-letter list in Notifications. Unsubscribing cancels outstanding entries for that channel. An external provider may already have accepted an in-flight message. A crash before confirmation can cause a duplicate.

Use the README for setup. Run python reminder_worker.py separately from the web process or schedule its --once mode every minute. A cycle handles up to 250 jobs. Set a stable SECRET_KEY and the correct HTTPS PUBLIC_URL. Fly needs a running reminders machine or an independent scheduler and a shared database. No live deployment, secret changes or provider deliveries were performed.

Telegram accepts a private numeric chat ID without verifying ownership. Confirm destinations before enabling real delivery. Web Push accepts selected Google, Mozilla and Apple endpoints. The adapters and AI providers were tested with mocks. Check real provider configuration in staging before launch.

The new private tables are outside the earlier data manager and application snapshot. Back up the entire database and keep the encryption key safe. Pause workers during native recovery. Review consent, revoked links, memberships and queued events before enabling delivery again.

## Verification

I ran python -m unittest discover -s tests -v with SQLite, then checked the same suite against a disposable PostgreSQL 16.2 instance. All 150 tests passed on each engine, including 21 new tests in tests/test_phase6.py. The archive includes the verbose results.

I also seeded the Phase 5 code and started the new application twice on each database. I compared the users, courses, lessons, audit, settings and Owner guard rows. They matched the originals. No public portfolio or outbox entry appeared. The separate one-shot worker started and exited on a temporary local database.

Chromium checked 778 page loads across five access levels, six language settings and two layouts. I used 1200 px in light mode and 390 px in dark mode. The first run found a keyboard issue in the scrolling charts. I made the chart regions focusable and repeated the checks. The final run found no horizontal overflow or unexpected HTTP status. The 168 English axe checks found no violations under the selected WCAG 2.1 A and AA rules. The matrix bypassed the page script policy to inject axe. Automated tests cannot establish full accessibility. The new screens are mainly in English.

Separate checks covered local assistant search, anonymous portfolio revocation, notification settings, CMS permissions, offline sync, OCR and real browser Python execution including a timeout and isolation check. Voice selection and dictation used simulations. Pyflakes, Bandit and JavaScript syntax checks passed. I did not run a production deployment.

## Application inventory

The running Flask app registered 61 URL rules including static files. The initialized SQLite schema contained 54 tables.

| Method | Route |
|---|---|
| GET | `/` |
| GET, POST | `/admin` |
| GET, POST | `/admin/abilities` |
| GET | `/admin/analytics` |
| GET | `/admin/audit` |
| POST | `/admin/backup` |
| GET, POST | `/admin/catalog` |
| GET, POST | `/admin/cms` |
| GET, POST | `/admin/data` |
| POST | `/admin/export/<table>` |
| GET, POST | `/admin/my-profile` |
| GET, POST | `/admin/problems` |
| POST | `/admin/restore` |
| GET, POST | `/admin/team` |
| GET | `/analytics` |
| POST | `/api/ask` |
| POST | `/api/code/review` |
| POST | `/api/code/submit` |
| GET | `/api/offline` |
| GET | `/api/offline/session` |
| POST | `/api/offline/sync` |
| POST | `/api/study-minute` |
| POST | `/auth/<name>` |
| GET, POST | `/auth/<name>/callback` |
| GET, POST | `/builder` |
| GET, POST | `/builder/<cid>` |
| GET | `/certificate/<code>.pdf` |
| GET | `/code` |
| GET | `/code/<slug>` |
| POST | `/code/<slug>/hint` |
| GET | `/code/leaderboard` |
| GET | `/code/review/<slug>` |
| GET | `/code/runtime` |
| GET, POST | `/cohorts` |
| GET, POST | `/cohorts/<rid>` |
| GET, POST | `/course/<cid>` |
| GET | `/healthz` |
| POST | `/language` |
| GET, POST | `/lesson/<lid>` |
| GET | `/lesson/<lid>/<kind>` |
| GET, POST | `/login` |
| POST | `/logout` |
| GET | `/media/<filename>` |
| GET, POST | `/notifications` |
| GET | `/offline` |
| GET | `/p/<code>` |
| GET, POST | `/paths` |
| GET | `/paths/certificate/<code>.pdf` |
| GET, POST | `/portfolio` |
| GET | `/portfolio/resume.pdf` |
| GET | `/privacy` |
| GET, POST | `/profile` |
| GET, POST | `/register` |
| GET | `/static/<path:filename>` |
| GET | `/study` |
| GET, POST | `/study/<tab>` |
| GET | `/sw.js` |
| GET | `/terms` |
| GET, POST | `/unsubscribe/<token>` |
| GET | `/verify/<code>` |
| GET | `/verify/track/<code>` |

Tables in alphabetical order

`attempts`, `audit`, `badges`, `cards`, `catalog_order`, `certificates`, `cms_heads`, `cms_versions`, `code_submissions`, `completions`, `courses`, `deadlines`, `decks`, `enrollments`, `essays`, `feedback`, `files`, `hidden_items`, `identities`, `journeys`, `lessons`, `limits`, `manager_grants`, `media_assets`, `members`, `modules`, `notes`, `outbox`, `owner_guard`, `page_rules`, `portfolios`, `posts`, `preferences`, `problem_edits`, `profiles`, `questions`, `quiz_events`, `recall_events`, `reviews`, `rewards`, `rooms`, `semesters`, `sessions`, `settings`, `shares`, `stages`, `study_minutes`, `study_reviews`, `sync_receipts`, `tasks`, `track_certs`, `tracks`, `users`, `work`.
