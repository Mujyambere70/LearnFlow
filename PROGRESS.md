# LearnFlow 1.5.1 | Continuity and security

Base commit 1a3ff8d was clean. The Phase 7 archive, ten-chapter DOCX, PDF, report.py, graphs.py and browser tools were located before changes. Earlier deliverables stay in place. The next output directory is output/v1.5.1.

## Work in this increment

- [x] Inspect Flask entry point, store chain, schemas, tests, locale catalogs, shared templates and responsive CSS.
- [x] Require independent evidence for coding courses while keeping practice progress.
- [x] Bind offline storage and sync to an account. Retest the isolated runtime.
- [x] Exercise upgrades and PostgreSQL parameter binding on both engines.
- [x] Review browser evidence, extend the report, inspect two PDF passes and verify the source export.
- [ ] Operator gate remains closed for production credentials, deployment permissions and workload sizing.

## Verification commands

Run from the repository root with a disposable database. Do not mix the two database settings.

```sh
python -m unittest discover -s tests -v
TEST_DATABASE_URL=postgresql://127.0.0.1:54841/postgres python -m unittest discover -s tests -v
python -m pyflakes *.py tests/*.py tools/*.py
python -m bandit -q *.py
python -m bandit -q *.py tools/*.py
python tools/release_check.py ../.qa/node_modules/axe-core/axe.min.js ../shots8
python tools/focus_check.py ../shots8
python tools/offline_check.py ../.qa/node_modules/axe-core/axe.min.js
python tools/judge_check.py
python tools/learning_check.py
python tools/office_check.py
python tools/ocr_check.py
```

## Results for 1.5.1

| Check | Exit | Observation |
|---|---:|---|
| SQLite | 0 | 168 passed in 92.480 s |
| PostgreSQL 16.2 | 0 | 168 passed in 152.322 s, including backend identity and rollback |
| bash ../upgrade8.sh | 0 | Upgraded 1a3ff8d and restarted on both engines. Nine record groups unchanged. See docs/v151/migration.txt |
| Browser matrix | 0 | 389 desktop light and 389 mobile dark loads, 72 expected denials. Zero reported axe violations or overflow failures |
| Focus, offline, judge, learning, office, OCR | 0 each | Chromium, synthetic accounts |
| Pyflakes, application Bandit, JS syntax | 0 each | Existing targeted Bandit exclusions retained |
| Bandit with tools | 1 | 64 assertions and 5 subprocess findings, all low. No medium or high findings |
| Dependency installation | 0 | Hash-checked Python 3.12 Linux packages |
| bash render8 | 0 | Two LibreOffice passes, 42 pages, 10 chapter starts, 9 URLs returned HTTP 200 |
| curl -fsS https://michel-learnflow.fly.dev/healthz | 22 | HTTP 503. Local health returned 200 |

Additional commands used during verification and release

```sh
python -m pip install --ignore-installed --require-hashes --no-compile --target ../qa8/packages -r requirements.lock
export PYTHONPATH="$PWD/../qa8/packages"
for file in static/*.js; do node --check "$file" || exit 1; done
python tools/release_files.py
git bundle verify ../output/v1.5.1/LearnFlow_v1.5.1_sanitized.bundle
python -m unittest discover -s tests -p test_phase7.py -v
python -m unittest discover -s tests -p test_v151.py -v
```

The initial 167-test runs passed before the legacy track test was added. The browser matrix preceded the final server-side legacy track filter. Chromium 131.0.6778.0 used axe 4.14.1 with CSP bypass for instrumentation. Manual WCAG review is incomplete. External providers were simulated. Full production performance and remote offline revocation remain unverified.

The report scripts under docs/v151 document this build. They use the previous DOCX, local shots8 and qa8 evidence folders, and refs8.json (see references.txt). The separate report embeds the images. These working folders and disposable PostgreSQL scripts are outside the source archive.

## Production gate

Git origin points to a local bundle. GitHub required reauthentication. Fly access did not include app deployment. No deployment token, flyctl or Docker was available. A tag lookup was rate-limited. Reviewed all three action manifests by pinned SHA instead. Hosted CI, container startup, live secrets, database region, machine sizing, persistent media and worker operation still need verification. Keep deployment disabled until these checks and the public health failure are resolved. See README.md for operator commands.

## Automatic release preparation after 1.5.1

GitHub received the original release as cf2f991. The older access notes above describe the offline build. The current checkout tracks github/main and retains the old local branch. The GitHub connection can publish commits. Command-line Git still needs its own login for the post-commit hook.

- [x] Added a revision header test, stale-commit protection and one-time setup scripts. See the automatic deployment section of README.md.
- [x] Repeated both unittest discovery commands above. SQLite passed 169 tests in 84.112 seconds and PostgreSQL passed 169 in 138.100 seconds. Both exited 0.
- [x] Pyflakes and application Bandit exited 0. Existing Bandit suppression warnings remain. Ran bash syntax checks and exercised hook routing with a temporary local repository. Simulated missing Fly secrets, failed CI, stale releases, missing deployment credentials and revision mismatch. These checks used test doubles.
- [ ] Authenticate Git locally in each development clone, review production capacity, backup and secrets, and activate the production environment. The Fly connection available during preparation lacked app access. Live deployment and worker operation remain unverified.

### Offline reconnect regression

GitHub Actions run 51656847736 failed in tools/offline_check.py before the Docker check. Reproduced on Chromium 152 with three pending operations even though the session endpoint was reachable. Chromium 131 passed the original test. Added account-scoped retry delays from 2 to 65 seconds and refreshed the public service-worker cache. Both browsers passed the original check after the fix. The regression test now blocks the online event and still requires all three operations to sync within 15 seconds.

```sh
CHROMIUM=/tmp/chromium python tools/offline_check.py ../.qa/node_modules/axe-core/axe.min.js
CHROMIUM="$PWD/../qa8/chrome151/browser" python tools/offline_check.py ../.qa/node_modules/axe-core/axe.min.js
```

The second local path contains Chromium 152. The Playwright 151 download was unavailable locally. GitHub Actions uses its own Playwright browser.

Both commands exited 0 with the missing-event regression enabled. The original 15-second deadline and database assertions are unchanged.

## Recovery, accessibility and reminders · 28 December 2026

Chapter 8 and 9 follow-up. The archived reports describe the installation at the time of writing. Run 52235414817 subsequently passed hosted verification and deployed revision 70b16d5. The public revision check and independent reminder workflow have been exercised. New builds use the release workflow on main.

- Synthetic recovery restores saved lesson evidence, keeps a revoked portfolio unavailable, ends old sessions and prevents stale queued deliveries. Pause the scheduled worker and drain active sends before any real recovery. A send already accepted by a provider cannot be recalled.
- Application backup covers course content and lesson checks. The live ecosystem records, channel consent, security history and authorizations remain separate. Keep native PostgreSQL backups for full recovery. Never restore a production snapshot to a public development deployment.
- Telegram destination changes require a five-minute verification challenge. The encrypted challenge table is outside backup, CSV and admin preview. Old, unverified chat destinations must be verified before sending resumes. Tests use a mock bot.
- The six locales now cover more navigation, assistant consent and learner controls. Captions are also available as readable English transcripts. Long videos count as activity while playing with focus. This still estimates time, not attention.
- Local benchmark on Linux, SQLite, Flask test clients and eight synthetic students. Across 160 requests the median was 70.1 ms, p95 was 193.7 ms and peak RSS was 104.7 MiB. All eight in-app reminders finished within 669 ms of scheduling. These measurements exclude real network delays, the hourly wake-up delay and Fly cold starts.
- Pending human review includes native-language proofreading, screen readers and speech navigation, and production-like staging load. Browser tests do not establish WCAG conformance.

Commands for the follow-up

```sh
python -m unittest discover -s tests -p test_recovery.py -v
python -m unittest discover -s tests -v
python tools/load_check.py
CHROMIUM="$PWD/../qa8/chrome151/browser" python tools/access_check.py
python tools/access_check.py chromium firefox webkit
```

The four focused tests, local load sample and Chromium 152 registration check passed. The release workflow records the three-engine results, both full database suites and container checks.

## Course management and captions

- Added all-course Builder access for authorized staff, module moves, publishing with validation, media removal, upload checks, in-browser Whisper transcription, private captions and downloadable VTT. No new database tables. Course files include transcript data in the existing backup.
- Local checks passed with six focused tests and four real timed cues from variables.mp4. The 390px Chromium workflow opens the student transcript and waits for the caption track. Manager tests sign in again after grant changes invalidate sessions.
- Commands: `python -m unittest discover -s tests -p test_lesson_media.py -v`, `python -m unittest discover -s tests -v`, `CHROMIUM="$PWD/../qa8/chrome151/browser" python tools/video_check.py`.
- Hosted release checks run the complete suite on SQLite and PostgreSQL and repeat real transcription with Docker assets. Check the Actions run for the commit before treating it as deployed.
- Pending evaluation includes speech accuracy across languages, real low-memory phones and human accessibility testing. The sample had word errors. Editors should correct captions before publishing.

## Video, accessibility and recovery follow-up

- Tested the upload boundary with a padded MP4 in an isolated SQLite app. 64,000,000 bytes succeeded. 64,000,001 bytes was rejected. The last ten bytes matched. Peak local process RSS was 104.6 MiB.
- Chromium at 390px transcribed the bundled English sample, imported SRT, undid the replacement, published the lesson, then checked student search, speed, seeking and text export.
- The eight-client local SQLite sample made 160 requests. Median 46.6 ms, p95 192.2 ms, peak 104.8 MiB. The last in-app reminder finished after 590.4 ms. These are synthetic results.
- Commands: `python -m unittest discover -s tests -v`, `python tools/load_check.py`, `CHROMIUM="$PWD/../qa8/chrome151/browser" python tools/video_check.py`. Hosted checks also run `python tools/load_check.py seed` and `python tools/load_check.py verify` around a native PostgreSQL restore. See the matching workflow for actual results.
- Pending: human screen-reader testing, native-language speech review, low-memory phone and full-length video testing, and production traffic measurements. Keep secrets and native backups separate from application archives.

## Linked sign-in methods

- Replaced automatic creation on the first provider callback with an explicit existing-account connection or new student registration. Existing provider mappings remain valid. No automatic account merge. Provider-only learners can enable password sign-in after fresh provider verification.
- Added /connections, single-use /auth/finish requests, revocation of stale sessions, recent activity and learner password changes. Added a multilingual link from both staff and learner profiles.
- Local commands passed. `python -m unittest discover -s tests -v` ran 195 tests. `CHROMIUM="$PWD/../qa8/chrome151/browser" python tools/connection_check.py` verified the browser flow at 390px with a simulated OAuth provider. Six integrations use mocks in unit tests. Hosted checks run both database suites and the browser exercise. Confirm hosted results against the commit in GitHub Actions.
- No live identities were moved. Live consent, real provider callbacks and account-specific connections need verification by their account holders. An existing pair of separate profiles retains separate activity and progress.

## Python course edition 1

- Three new course syllabi and 45 walkthroughs, six project rubrics, 42 browser labs, 42 quizzes and three final exams.
- Two upload batches covered 25 PDFs with four duplicate pairs. The lessons use original Python 3 examples. The source PDFs and OCR text stay outside Git.
- Local verification commands are `python -m unittest discover -s tests -v`, `python -m pyflakes *.py tests/*.py tools/*.py` and `python -m bandit -q *.py`. The first full SQLite run passed 199 tests. Recheck after changes via release CI, including PostgreSQL, container media and Fly revision checks.

The 390px Chromium run exercised all 42 reference solutions in the browser worker. All 168 example cases passed and no tested lesson had horizontal overflow. The first exercise also passed submission and the quiz through the UI. The first neural render showed occasional intersample peaks, so the build now limits peaks and checks the decoded AAC for every clip. The desktop extension tasks still need manual review by the learner.

A paced Chromium walkthrough of all three courses completed the server quizzes and finals with test-only practice records and downloaded three certificates. Nine sampled 390px pages had no detected WCAG A/AA axe violations. The production rate limit remains 25 lesson posts a minute. A faster automated run hit it on the 26th submission. All 199 SQLite tests passed again after the form changes. The new renderer retries AAC overshoot from the lossless source. All 51 local Python videos passed timing, transcript and audio checks, including the six existing course clips. Speech timing can vary slightly across builds.

## Certificate and theory update

The shared course and track renderer now includes the LearnFlow book mark, a vector seal, an LF issuer monogram and a clickable QR code. Sample PDFs have a separate flag and point to a course preview. Earned records retain their verification links. The theory migration covers the 55 stock lessons, with 10 multiple-choice items and one written answer per lesson. The old progress, certificate IDs and instructor-edited quizzes are retained. The migration runs once under the catalog transaction. Use `python -m unittest discover -s tests -v` for the regression suite. Six targeted catalog tests passed locally, including repeat startup and preserving staff edits. Verify live question counts after deployment.

## Lesson activity links

In-page links lead to the embedded practice editor and server quiz. They follow actual lesson content and enrollment, with a separate target for flashcard practice. The 390px and 1280px Chromium checks covered all six interface languages, keyboard focus, retained code and quiz text, and axe WCAG A/AA checks on a coding lesson. The checks found no overflow or axe violations. Run `python -m unittest discover -s tests -p test_phase4.py -v` for the navigation regression tests and `python -m unittest discover -s tests -v` for the full suite.

## Practice quiz and Theory quiz

Lessons with both activities show numbered links in reading order. Practice comes first, followed by a full-width Theory quiz with a responsive question grid. The links keep work in the current page. Scoring rules are unchanged. Chromium checks passed in all six languages at 390px and 1280px, including keyboard navigation, retained answers and automated accessibility checks. A local student completed the coding exercise and theory questions. Run `python -m unittest discover -s tests -v` for regression coverage.

## Lesson quiz results and Owner review

A successful theory submission redirects to the exact saved result on the course page. Failed submissions show retry links at the quiz. The practice editor reports test counts and save status beside its buttons. Quiz results opens from lessons, courses and the Owner catalog. It combines recorded theory scores, linked deck attempts and practice submissions for currently linked coding problems. Older written-only attempts without recorded scores cannot be reconstructed. Results are private to the enrolled learner and active Owners. Owners can filter by lesson and learner, preview questions and open the editor. Audit records remain append-only.

Local checks passed with `python -m unittest discover -s tests -v` (206 tests) and `python -m unittest discover -s tests -p test_quiz_results.py -v` (3 tests). Chromium checks used a temporary course database for submission, retry, history, Owner filtering and editor navigation. The receipt and history pages passed automated axe checks at 390px and 1280px in six languages. PostgreSQL and deployment verification run in GitHub Actions on push.

## Submission visibility and platform checks

- Reproduced an invisible practice result at y=857 on a 390 by 844 Chromium viewport. After automatic focus and scrolling, the result occupied y=334 to 510. Added coverage to tools/judge_check.py including starter code, a failed test and a rate-limited save.
- Added private /results tabs and StudyMate score retention, lesson completion counts, direct links for unanswered questions, separate admin theory metrics, a search shortcut and release matrix coverage. Offline fixes cover an empty problem library, draft storage errors and output focus. Reminder jobs use grouped inserts and the Owner overview lists channel setup and queue counts. Builder yields during audio mixing.
- Run `python -m unittest discover -s tests -v`, `python -m pyflakes *.py tests/*.py tools/*.py`, `python -m bandit -q *.py`, `python tools/judge_check.py` and `python tools/offline_check.py`. The release workflow repeats the unit suite on PostgreSQL and checks the deployed revision. Results of each run are recorded in GitHub Actions.
- Open checks include real low-memory devices, screen readers and speech navigation, native review of translations and captions, production-scale load and external channel delivery. No new paid infrastructure or provider accounts were added.

## Practice access, media and reminder reliability

- Excluded final exams from StudyMate course practice. Validate the current source for open attempts. Hide inaccessible prompts while keeping personal scores. Handle duplicated Finish requests and link expired attempts to practice and history.
- One 60-second mono buffer per transfer at 16 kHz, with plain transcript search if caption loading fails. The browser still decodes the full input. Test the real short recording separately from a simulated maximum-length buffer.
- Added reminder_status, a single operational row outside CSV and application backup. The Owner sees worker activity and a two-hour warning. Recheck due counts, suppress stale alerts, enforce configured channels on the preferences route and support moving Web Push. Added localized reminder and assistant messages.
- Local checks include `python -m unittest discover -s tests -p test_practice_access.py -v` (8 passed), `python tools/learning_check.py`, `python tools/video_check.py` and `python tools/load_check.py` (8 clients, 296 timed operations, median 238.8 ms, p95 704.5 ms, 8 in-app deliveries). The release gate runs `python -m unittest discover -s tests -v` on SQLite and PostgreSQL plus the expanded 16-client workload and native restore.
- Open verification includes real-device memory, a full real 45-minute recording, human accessibility and language review, actual provider delivery and live traffic. These simulations do not establish device or production capacity.

Release run 52475985298 stopped at SQLite with one failure in 218 tests. The quiz filter test matched the assistant's hidden retry text. The local run had the same failure. The corrected test checks the actual result badge and the filtered main content, including the empty state and absence of the first score. All 7 tests passed with `python -m unittest discover -s tests -p test_quiz_results.py -v`. The real caption check and simulated 45-minute handoff both passed locally. Repeat both database suites on the revised commit.

## Release diagnostics, quiz retries and long pauses

- Checked Actions runs 52335637274 and 52475985298. The first failed the decoded audio check on py1-06 and the second matched unrelated hidden assistant text. Both stopped before deployment. Verified the later successful run 52476393110 against the live health revision 767cb6c. The downloaded py1-06 measured -2.5 dB true peak with FFmpeg.
- The Owner overview and health response now use one revision validator. The panel links to the commit and release history. No GitHub credentials or runtime API calls are needed.
- Replayed browser quiz submissions reuse the original audit receipt under the existing course and enrollment locks. Changed answers or a new form create a new attempt. Older clients without a form ID retain their old behavior.
- Fixed hour and minute handling. The container checks all 55 film and caption pairs, reports timing errors without retrying them and still waits for startup. The first long-pause trial produced an extra cue at 2639.499 seconds. After filtering near-silent audio, the same 2699-second MP4 produced eight cues with speech resuming at 2640 seconds.
- Local checks passed with Python unittest discovery, 221 tests before the concurrent test was added, using `python -m unittest discover -s tests -v`. All 9 quiz checks including concurrent requests passed with `python -m unittest discover -s tests -p test_quiz_results.py -v`. Also passed `python -m pyflakes *.py tests/*.py tools/*.py`, `python -m bandit -q *.py` (existing suppression warnings), `python tools/office_check.py`, `python tools/learning_check.py`, `python tools/video_check.py` and `LEARNFLOW_PAUSE_FIXTURE=../longlesson.mp4 python tools/video_check.py`. Use `bash tools/check_pause.sh` to recreate the long fixture.
- Pending at commit time are the full SQLite and PostgreSQL CI reruns, container and production checks. The pause fixture does not establish accuracy on 45 minutes of continuous speech or memory use on low-end phones. Human language and accessibility reviews, live traffic capacity and external message delivery remain open.

Release run 52487538674 passed 222 SQLite and 222 PostgreSQL tests, browser checks, 592 timed operations and the 58-table restore rehearsal. The image failed because py2-05 was too quiet (-24.4 LUFS, -9.7 dBTP). Deployment was skipped. Added bounded gain correction before peak limiting and retained decoded checks. A quiet-input trial measured -24.3 LUFS before correction and -17.4 LUFS, -1.3 dBTP afterwards. Automatic approval review stopped a separate full local render for an attempted telemetry connection despite the runtime opt-out. Use the network-isolated Docker rendering step. Added a regression test for that isolation. All 12 tests passed with `python -m unittest discover -s tests -p test_phase7.py -v`, and `python -m pyflakes *.py tests/*.py tools/*.py` exited 0. The release workflow must recheck the complete build and live revision.

## Results history, offline recovery and image checks

Run 52487538674 (#28) is a historical failure. Confirmed successful run 52489875849 (#29) and HTTP 200 on the matching production revision 0587b82 before this work.

- Added three recent receipts and a paginated theory tab for enrolled learners. Added an audit lookup index, enrollment and publication checks. The Owner overview links to reminder runs and packaged media checks.
- Added a recovery panel for non-retryable offline changes, explicit retry, copy and discard. Keep editing the saved conflict copy. Handle denied local storage and allow manual caption import without loading the speech model.
- Both image builds decode the complete built-in catalog with networking disabled. Validate timelines, produce file digests and compare them against the final CI image. Local validation initially hit a 200 ms stream difference on py2-10. Use one frame at 4 fps for the stream-to-stream comparison. All 55 passed local decode and checksum checks. The original source-duration checks remain in place.
- Local exit 0 for `python -m unittest discover -s tests -v` (226), `python -m unittest discover -s tests -p test_phase4.py -k conflict -v` (1), `python -m pyflakes *.py tests/*.py tools/*.py`, `python -m bandit -q *.py` (existing suppression warnings), `python tools/office_check.py`, `python tools/video_check.py` and `python tools/offline_check.py ../.qa/node_modules/axe-core/axe.min.js`. An initial browser test used a wait expression blocked by CSP. The revised test polls through Playwright without relaxing the policy. A focused Results browser run covered 24 views and 18 denials.
- Run the full release workflow for both databases, access checks, isolated builds and deployment. Remaining checks include physical low-memory devices, continuous long speech, independent human review and external message receipt. Do not equate transport acceptance with delivery.

## Private practice history, bookmarks, search and reminder access

- Verified release #30 and its live revision bc7f61f before editing. Added exact account and problem checks when opening a saved PyJudge submission. Tab and Shift+Tab preserve a multi-line selection. No submitted Python executes on Flask.
- Added device-only, account-scoped video positions keyed to the uploaded version or built-in clip. Added local transcript search and result links in six languages. Transcripts do not enter optional provider context.
- Added unread indicators, paginated inbox, mark-one controls, delivery and retry status. Hide Owner summary messages after demotion. External provider checks use mocks and do not establish real delivery.
- Local `python -m unittest discover -s tests -v` passed 232 tests in 203.864 seconds. A separate media test initially passed the Owner ID instead of the user row. Corrected the fixture and passed `python -m unittest discover -s tests -p test_lesson_media.py -k replacement -v`. Rechecked `python -m unittest discover -s tests -p test_phase6.py -k assistant -v` after search edits. Restored the existing tool directory to PYTHONPATH after an initial missing-module error. Both `python -m pyflakes *.py tests/*.py tools/*.py` and `python -m bandit -q *.py` exited 0 with existing Bandit suppression warnings.
- Passed `python tools/judge_check.py`, `python tools/learning_check.py`, `python tools/video_check.py` and `python tools/offline_check.py ../.qa/node_modules/axe-core/axe.min.js`. Focused axe checks covered 48 views with 18 permission denials. The optional `bash tools/check_narration.sh` test is separate from CI and was running at commit time. Real low-memory phones, human accessibility, language review and external receipt still require independent verification.

## Results and interrupted work

I reproduced a focus error with a 390 px Chromium window. After a wrong answer the browser moved to the assessment instead of the feedback. The form now targets the feedback directly. The browser test checks failure, the saved receipt, a successful retry, and the Results page. The first navigation assertion in the unit tests used /study, which redirects. The corrected test checks /study/cards.

New receipts keep the missed choice numbers and preserve the earlier analytics format. The numbers refer to the original attempt. Older receipts contain only totals. A changed quiz form returns 409 without creating a grade. Legacy clients that omit the version continue to use the current questions.

The editor now opens the exact practice submission after a save and offers manual device drafts. Pending offline changes trigger a warning on explicit sign-out. The offline workspace renders its local copy before sync completes. Reminder delivery history now has separate pages with the same account and role restrictions as before.

Builder keeps a replacement transcript separate until every segment succeeds. The local export works without publishing. A full recording still needs to fit in browser memory. Physical phone testing, human caption and translation review, and delivery to real external recipients remain separate checks. The release workflow checks both databases, the production image and the live revision.

## StudyMate conflict recovery

I saved a newer note while the original was still open on a 390 px Chromium page. After submitting the old form, the editor kept the local text and Save a separate copy created a second note. I also tested a revision above 9,999, a repeated offline conflict request and a first flashcard review arriving twice. The recall log now changes only if the review actually changes the schedule.

## Deadlines, cohort drafts and quiz review

I placed a final exam before an unfinished lesson in a test course. The dashboard and course now resume the lesson first. The student planner includes missed deadlines and timed cohort assignments. The calendar exports only upcoming work. Tests cover UTF-8 line folding, private data, blocked members and page boundaries.

I queued a reminder, saved a submission and checked that the sender was never called. I also saved identical work after a review. The existing feedback and visibility survived. A stale edit returns the typed text with HTTP 409. A deliberate replacement starts private.

The first pass-rate test tried to change a date in the append-only audit log. Both databases rejected the update. The test now inserts the older receipt at its original date. The planner and attempt filters passed 84 focused browser views across six languages with 18 expected access denials before the final submission form changes. The release workflow repeats these checks with the updated form.

## Featured lessons and delayed notifications

The full SQLite suite caught a change in how featured lessons in later modules were ranked. I restored their priority in both resume queries and kept final exams behind incomplete lessons. I added a course-page check alongside the dashboard test.

I found long gaps between successful scheduled reminder runs. The inbox now checks the latest completed batch for subscribers. After a two-hour gap it reads current flashcard and assignment counts directly. The fallback does not start a worker or send messages. The schedule, auto-stop settings and machine size are unchanged.

## Practice sets, history and smaller screens

I tested a course with 42 written questions and a personal topic with 25. The first version of the privacy check searched for the number 100 anywhere on a page. That number also appeared in the layout, so I used distinct answer strings in the fixture. All three course sets opened without repeating questions. After grading the last set, the retry included just the missed prompt. Withdrawing access removed it from the list of unfinished quizzes. Both SQLite and PostgreSQL passed the focused tests.

The planner now selects each requested window in the database, including the three most recent overdue entries on Today. The original calendar still includes every upcoming entry. A test walks 45 past deadlines in reverse order. The Owner database preview has stable page ordering and the audit log supports account and event filters.

A Chromium check used 115 captions and found the final cue from a search on an earlier page. A simulated 1 GB memory report disabled automatic decoding. Selecting another upload and choosing Undo restored edited caption text. A real 44:59 run on the previous revision used repeated lesson audio and generated 473 captions ending at 2699 seconds. Neither run measures transcription accuracy or real low-memory phone performance.

## From a missed quiz to a study plan

I wanted to find unfinished work without paging through old scores. I failed the same lesson twice, checked that it appeared once in the review list and passed it on the third attempt. Both failures stayed in Results. The instructor export counted three attempts by one student. I also tested course withdrawal, a change of instructor and requests for another account's saved code.

A 390 px browser test restored a written answer and a selected choice after reload. On a 360 px page I set a goal, added a task with a Cyrillic title, checked its calendar entry and marked it complete. I opened the printable summary, downloaded a certificate and a score file, filtered notebook titles, exported an unsaved edit and imported a downloaded deck. Invalid card pairs left no partial deck.

I tested 144 views in six languages with 36 expected access denials. A separate local PostgreSQL sample ran 1,440 timed operations for 32 students. I restored the dump into a second database and compared every row across 60 tables, including goals and tasks. I added that row comparison to the automated recovery test. These measurements describe synthetic accounts on the test machine. Real mobile devices, large production classes and external delivery still need separate checks.

## Recovering local notes and following up on practice

I opened a note in two places, saved a local draft in one and changed the server copy in the other. After reloading the old draft, I clicked the usual Save button. The newer server text survived and the recovered text appeared in a separate note. I also downloaded a bilingual Writing draft, reopened it, and tested access with a different account.

I used a personal topic containing a colon and the same prompt in another topic. Retrying the missed question used the right topic. After I changed its answer, the old open quiz could no longer grade the old key. Earlier scores stayed readable.

I compared filtered result pages with their CSV files across 21 unsuccessful submissions. Another test counted two failed attempts by one student. The lesson left the instructor follow-up list after a passing retry. The daily report checks included a future minute, a different account, an unfinished quiz and two graded attempts.

Seven focused tests passed on SQLite and PostgreSQL. I ran 192 focused Chromium views across six languages with 54 expected access denials. These checks used temporary accounts and simulated mobile widths.

## Finding the deployed build and checking student workflows

I checked GitHub runs 33 and 36. The first stopped on the featured lesson resume test. The second stopped after the OCR test selected the download button. Both skipped deployment. Runs 34 and 37 passed after the fixes, and run 38 confirmed the public revision. I added a commit comparison to the Owner panel and linked the main branch release status from the README.

I tested a search with 56 matching lessons and a deck with 42 cards. The last six lessons appeared on the second page. Three numbered sets covered each card once. The test rejected a request to substitute the shorter final set for an assigned quiz. Editing a card changed its identifier, so an outdated rating could not apply to the replacement.

For a two-point US grade with one credit, a three-point target and three credits left, the exact required average is 10 divided by 3. Displaying 3.33 could leave the student short. I changed the minimum estimate to 3.34 and checked the mobile form and CSV. The semester editor rejected a stale update and kept the typed subject for recovery.

Seven focused tests passed on both database engines. The cohort test counted a submission only while it was shared. The author could still read the feedback after withdrawing it. A local browser run covered 132 views across six languages with 36 expected access denials.

## Weekly plans, code comparisons and lighter photo scans

I added a rolling seven-day schedule and tested one week with 21 tasks. The calendar included the task on page two. An optional alert was present for every event when selected. I tried 12 batches of 16 dates in a disposable PostgreSQL database. Eight clients submitted each form at once. Exactly 192 tasks were created. A separate test deleted one date before retrying the original form and verified that the date stayed deleted.

I compared two saved Python attempts and checked that changing the account or the problem prevented the comparison. I also marked a reminder unread, checked that the inbox changed and verified the Owner totals using dates on either side of the reporting boundary.

The scanner test read an English and Russian page in the full mode. With the browser reporting 1 GB of memory it used a 1,280 pixel preview for a 2,100 pixel image, skipped OpenCV and read English. I cancelled a simulated late response and checked that the note kept its original text. This measures browser behavior with simulated device settings. It does not measure peak memory on a phone.

Nine focused tests passed on SQLite and PostgreSQL. The browser checks covered 156 student and instructor views and 36 Owner views across six languages at 320 and 390 pixels. I also tested creating a schedule, downloading its alarms and comparing two attempts interactively at 390 pixels.

## A missing caption on the last page

Run 40 passed the database and browser suites. The packaged video test expected 15 timestamps on the last page and got 14. I reproduced it with a local HTTP response that sent 114 complete cues and held the final one back. The browser eventually had 115 cues while the transcript still counted 114.

The player now offers the plain text immediately. It builds the timestamp list once the track finishes loading and reapplies the current search. I kept the original page-size check and added a split response to the browser test. Searching for the last segment during the delay now finds it without another keystroke when the track completes.

## Portfolio privacy, path progress and notebook exports

I added a preview so learners can check exactly which sections they want to share or save as a PDF. I tested a published copy after the learner changed their work. The copy stayed the same. I also checked expiry, replacement and revocation. The portfolio page warns learners when an older link still shows live updates.

I tested editing a path in two tabs, moving stages and trying to change the published order. I checked the progress report and its CSV with different roles and grants. The notebook check found saved text, downloaded a ZIP and rejected a stale selection after a note changed. I also checked that the Owner can see missing sign-in settings without revealing their values.

All 11 focused tests passed locally on SQLite and PostgreSQL. In a separate PostgreSQL run, 64 simulated learners completed 7,488 operations. Only 32 shared their work and the instructor report counted 32. I checked that private notes stayed out of public copies and compared all rows across 61 tables after restoring the database. These timings and counts came from a test environment.

## Quiz review, daily planning and cohort deadlines

I connected a saved score to the questions the learner missed. I tested a second submission of the same form and checked that the report counted one attempt. After I changed the answer key, the score was still readable and the old mistake no longer appeared against the new question. The Builder report separates retries from the number of learners who missed a question.

I added a date picker and an optional private inbox alert for lessons and personal tasks. I tested the day boundary in UTC and checked that a second worker run created no duplicate. I extended a cohort deadline from one tab, tried another change from an older tab and checked that the earlier work and feedback were still available. I also converted an old portfolio link to a fixed copy at the same address, then checked what an anonymous visitor could read before and after expiry.

The local SQLite suite passed 306 tests. I checked 120 views at 320 and 390 pixels across six languages and ran 12 mobile quiz flows with JavaScript on and off. The initial load test used a scheduler timestamp earlier than the creation time of some due cards. I used the same clock for the test cards and scheduler. The eight-student SQLite check then passed.

In a separate local PostgreSQL sample, 80 simulated learners completed 9,680 timed operations. The median was 779 ms and the 95th percentile was 1,467 ms. The instructor report counted the 40 shared submissions. I restored the test database and compared all rows in 64 tables. These are test results from this machine. Live response times depend on the network and available resources.

## Private reviews, note recovery and concurrent editing

I connected unfinished quizzes and PyJudge submissions to the planner. I checked that changing a review date in one tab blocks a stale update from another. I also checked that a missing submission, an unpublished exercise or a completed lesson drops out of the upcoming work.

I added optional history for individual notes and used the same save logic for the notebook and offline sync. I tried restoring an archive over a more recent edit. The note returned to its archived text, and I could recover the newer text through history. I also submitted two Builder edits together. One saved and the other returned a conflict. Restoring an archive now changes the course version so an older form cannot overwrite the restored content.

I checked 84 views at 320 and 390 pixels in six languages with axe and verified 36 access denials. I tested English and Russian OCR, photo rotation, saving extra text and a simulated crop failure. These were browser checks. Physical phone memory limits and camera behavior still need device testing.

In a local PostgreSQL run, 80 simulated learners completed 5,200 timed operations. The median was 829 ms and the 95th percentile was 1,558 ms. I restored the database into a second local database and compared all 68 tables, including 80 earlier note versions. The timings apply to this test machine.

## Member editing and integration checks

I added a searchable Team page and an Owner form for the account and profile fields. I tested a stale edit, duplicate email, invalid phone number, photo removal, an expired access path and a Manager with data editing rights. I used a 390 pixel browser window to edit a learner's details and opened the learner's profile in a separate session to verify the result.

I changed the Yandex profile request to use its OAuth header. I tested the callback locally and recorded a provider success only after the account connection completed. The Owner can now distinguish a configured provider from one that has completed a connection.

I added a Web Push receipt test and exercised the push library with a local transport. A second app instance loaded the same sender identity. Replacing a subscription invalidated the earlier receipt. A failed send removed the pending check. The scheduled worker clears expired codes.

I tested a local scanner sample, English and Russian OCR, a smaller bitmap for large PNG and JPEG files, and cancellation. The browser test used simulated memory settings. A physical phone and an external browser receipt still need separate confirmation.

## Owner sign-in and member recovery

I changed the landing page for an authenticated Owner to Admin. I added a confirmation step for a verified email match and a way to connect a provider that already opens a student profile. The student can still reach the original coursework. I tested a wrong password, a missing second factor, repeated login, disconnecting and switching back to the original student.

I added Manage sign-in to Team. The Owner can issue a temporary password, reset a lost authenticator and manage connected methods. A temporary password expires after 24 hours and the member must replace it to continue. I tested the reset and replacement in a 390 pixel browser window. I also checked that a promotion cannot silently enable a blocked provider.

## Study period comparison

I added a private comparison and CSV for two equal periods. Today's partial figures stay in the daily report. I fixed the progress charts so future timestamps cannot add minutes, reviews or code submissions. I tested the date boundaries, a drop in reviews, a break in a streak and another account's records. I checked 24 activity views in six languages at 320 and 390 pixels with axe. These browser tests do not measure memory use on a physical phone.

## Team access and offline sessions

I separated account status from role changes. The Team page now filters by role and account status. The confirmation page shows open sessions and up to ten status changes. I tested two tabs changing the same member, a replayed authenticator code, old role forms and attempted changes by a manager.

I cancelled queued reminders and revoked cohort invitations on disable. I also made cohort entry check the host's current permission and aligned feedback totals with the reviews students can see.

I tested disabling a signed-in learner and enabling the same account again at 390 pixels. The old session could no longer open Sign-in methods. A fresh login worked. I also disabled a test account while its browser was offline. The workspace cleared the local copy after reconnecting even with no edits waiting to sync.

## Login and account recovery

I found that pressing Sign in without a code could count as an incorrect attempt on an account with an authenticator. I moved code entry to a separate step after a correct password. I tested cancellation, code reuse, expiration, and a reset while an earlier login was still open.

I added provider account selection and a way to switch users on the same device. I tested two Google profiles in an isolated database, including one connected to an Owner. I also checked that password submissions cannot lock a provider-only account and that a second provider tab can be cancelled without losing the first sign-in.

I built a private help queue for the Owner. I used an instructor account to test an expired password, a request for help, a new temporary password and a fresh login after changing it. In a 390 pixel browser window I tested the provider callback with a local service, account switching, the help form, an Owner login with an authenticator and closing a request. I did not change any live credentials.

## First instructor login

I found a gap between provider sign-in and temporary passwords. A member trying to connect Google before changing the temporary password could not finish the connection. When a verified provider email matches a pending activation, LearnFlow now shows the activation form. No provider is connected at this stage.

I added a direct page for entering the temporary password and setting the new one in one step. I tested it at 390 pixels with an instructor, opened Builder and checked that Team stayed inaccessible. I also tested expired and disabled accounts, a wrong password, a missing second factor and a repeated submission.

## Course review, practice and recovery · 2 January 2027

I found that course practice skipped multiple-choice questions. I added separate ungraded sets and linked each question to the lesson. In a private PostgreSQL copy I loaded the four course packs with their lecture files. All 60 lessons had video blocks and timed captions. I counted 344 graded questions and 224 non-exam choices available for revision. I checked failed and successful submissions, the 11/15 and 12/15 exam boundary, the required written answer and all four certificates. This test supplied simulated browser test outcomes. It did not establish independent execution of learner code.

I corrected the instructor grade calculation. For example, 3/3 now ranks above 6/8 and still displays 3/3 if the exercise changes. New attempts keep their failed test numbers through a content restore. Old submissions keep their original scores. A restore clears pending push verification codes. I also checked revoked portfolio access and cancelled reminders after recovery.

I tested switching among six languages at 390 pixels, a wrong and a correct practice answer, a local Python download and stopping the reading timer on lost focus. I checked the course report and CSV for missing video blocks, missing captions, retired exercises and restricted access. The first translation run loaded the catalogs before the new labels were present. Both translation checks passed with the updated catalogs.

I ran the expanded load sample with eight SQLite students and 16 PostgreSQL students. The PostgreSQL run completed 1,104 timed operations in 27.45 seconds. Median latency was 355.8 ms and the 95th percentile was 697.0 ms. The last of 16 in-app reminders arrived after 4.45 seconds. The application peaked at 106.6 MiB on the shared Linux test host. I compared all 76 tables after a native PostgreSQL restore. These measurements came from synthetic accounts in a disposable database.

### Browser verification and scanner privacy

I then tested the full learner journey in Chromium at 390 pixels. In a separate database I played each of the 60 lectures long enough to check playback and caption cues. I ran 52 lab solutions and four project solutions in the browser, covering 367 Python test cases. On all four projects I first tried a wrong answer, checked the saved failures and then ran the correct solution. I submitted all 344 theory answers through the lesson forms and checked the four certificates.

Release 50 passed 365 tests on each database and 1,510 automated layout and accessibility checks. The release correctly stopped before deployment when the low-memory scanner test detected a POST to /api/study-minute. I reproduced it locally. The body was an empty JSON object. I disabled activity requests on the notebook editor so local OCR and dictation can run without this signal. This excludes time in the notebook editor from automatic study-minute estimates. I reran the original scanner, offline workspace and mobile learning checks successfully.
