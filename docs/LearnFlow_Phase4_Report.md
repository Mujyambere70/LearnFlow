# LearnFlow 1.3 | Phase 4 release audit

24 December 2026 · Jean Michel Mujyambere

I built this update on the Phase 3 revision `f521a99`. The archive contains the full app, a Git bundle, the change patch, verification logs and file checksums. The release was tested locally. I did not publish it or change a live database.

## What students and staff can do

### Phase 1 | Courses and accounts

- Browse published courses and search the catalog, lessons and exercises. Resume the next unfinished lesson in module order.
- Use student, instructor or admin access. The app supports password login, optional external providers, two-factor authentication, session expiry, rate limits and CSRF checks.
- Build courses with ordered modules, notes, video, attachments, questions and discussion threads. Submit drafts for approval. Students can enroll, review courses, download certificates and share a verification link.
- Admins manage accounts, approvals, branding, enabled languages, audit records, masked data previews, CSV exports and encrypted backup/restore. The UI supports English, Russian, French, Spanish, Arabic and Chinese.

### Phase 2 | StudyMate

- Review 48 starter vocabulary pairs or custom cards. Look up synonyms, listen to installed voices and use spaced repetition.
- Scan English and Russian lecture images in the browser or dictate with a supported local speech pack. Edit and save the text. Revisions protect concurrent edits.
- Extract up to five key sentences, create prompts and compare drafts with authorized sources. Compare overlapping phrases as a review aid.
- Take course quizzes, personal topic quizzes and timed trivia. Practice English or Russian typing with speed, accuracy and error feedback. Calculate credit-weighted grades, targets and semester history on four grading scales.

### Phase 3 | PyJudge

- Practice 27 exercises with 111 public test cases, including three console exercises. Use the editor, keyboard indentation, hints, exact result comparisons and the leaderboard.
- Pyodide runs in a disposable Web Worker inside an isolated browser frame. The five-second timer starts after runtime initialization. Flask parses source for naming, unused variables, docstrings, nesting and complexity. Flask never executes student Python.
- The server checks submission shape, problem revision, identity, replay and XP rules. Online submissions also use a signed review ticket. Instructors and admins can review normalized syntax and token similarity above 85%. Short answers often match by chance.
- A first solve earns 10, 20 or 30 XP by level. A hint costs 2 XP. A perfect quiz and typing at 90% accuracy each earn 5 XP once per UTC day. Ranking uses solves, streak and XP.

### Phase 4 | Daily workflow

1. On the student home page, resume a course, open due cards, try the daily Python problem, check the current streak and latest semester, or see up to eight upcoming deadlines. Dates and streaks use UTC.
2. In Notebook, edit OCR or voice text and select **Summary → cards → quiz**. The app saves the note, creates a personal deck and starts a quiz. Expand the preview to study the generated sentence pairs.
3. In Builder, choose a Python exercise, a starter deck or a nonempty deck you own. Assign an optional deadline and submit for approval. Learners can run the IDE or reveal card backs in the lesson.
4. A complete Python pass marks matching practice-only lessons complete for enrolled students in published courses. A perfect linked deck quiz completes its own practice lesson. A separate lesson question always requires its own correct answer.

**Assessment boundary.** Python pass flags come from the browser and can be altered. A deck quiz samples up to 20 cards and the server compares answers with the saved attempt. The server checks required lesson answers separately. Practice completion can contribute to a certificate. A certificate records completion and does not establish independent verification of Python skill or identity during a quiz.

## Offline use and recovery

Open `/offline` online over HTTPS or localhost and choose **Save for offline use**. Wait for the workspace to open before disconnecting. The service worker caches an allowlist of public files and the anonymous shell. Private data lives in browser local storage. Use a private device because anyone with that browser profile can read local copies.

Review saved cards, edit or create notes and run the Python exercises. The local queue survives reloads. On reconnect, keep LearnFlow open or reopen it with the same account. Sync checks account and CSRF, skips duplicate operations and stale card reviews, and preserves a conflicting note as a separate copy. Offline coding submissions remain client reports. Use Sync to refresh the snapshot after online changes.

Wait for zero pending changes before signing out, switching users or clearing local data. Browser storage limits and eviction apply. Offline access covers the saved workspace. Course administration, server-graded quizzes, AST review and new OCR or voice setup require an online session.

## Release evidence

| Check | Result |
| --- | --- |
| SQLite | 108 of 108 passed |
| PostgreSQL | 108 of 108 passed on a local server with isolated test schemas |
| Chromium | 478 page checks across 4 roles, including 390 × 844 dark and 1200 × 1130 light |
| Accessibility | 118 English page checks with axe WCAG 2.0 and 2.1 A/AA rules, plus the activated offline workspace at 390px. No reported violations |
| Offline | Loaded the installed shell without network, edited a note, rated a card, ran Howler with 4 of 4 passes, reloaded and reconnected. One review and one submission persisted |
| Browser runtime | Deliberate failure, timeout, recovery, isolation, output limit and console exercises checked |
| Notebook | Bilingual OCR, saved text, simulated local speech and Russian typing checked |
| Static checks | Pyflakes, Bandit, JavaScript syntax and Git whitespace checks passed |

The browser matrix covers 36 page and role combinations in six languages, with 22 more exercises and an error page in English. It covers all 27 exercise URLs. Automated contrast checks can miss text over complex backgrounds and interaction states. Manual assistive technology testing and every possible combination of user content remain outside this audit. I did not test a production deployment, live identity providers or a Docker build.

I replaced the per-course resume lookup with a window query. The dashboard and offline snapshot use grouped queries. A regression test compares SQL call counts before and after adding ten decks. This checks those paths and does not prove a fixed query count for every future data shape. Five new indexes cover cards, deadlines, lab links, due reviews and course membership. Gzip applies to eligible static files of at least 1 KiB. Private pages and token-bearing responses stay uncompressed.

Run `python -m unittest discover -s tests -v` with the default SQLite configuration, then repeat with `TEST_DATABASE_URL` set to a disposable PostgreSQL database. The README gives browser commands. See the three text logs in the archive for individual results.

## All 36 route patterns

Methods omit automatic HEAD and OPTIONS. Parameters appear in angle brackets.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/` | Public catalog and search, plus the signed-in student dashboard |
| GET, POST | `/admin` | Admin course approval, user management, site settings, audit and data preview |
| POST | `/admin/backup` | Admin encrypted backup |
| POST | `/admin/export/<table>` | Admin CSV export for an allowed table |
| POST | `/admin/restore` | Admin restore with format and ownership checks |
| POST | `/api/code/review` | Signed-in static feedback and a short-lived source-bound review ticket |
| POST | `/api/code/submit` | Student practice report with a ticket and server-controlled rewards |
| GET | `/api/offline` | Private notes, cards, review dates and public Python exercises |
| GET | `/api/offline/session` | Current account ID and CSRF token for a signed-in browser |
| POST | `/api/offline/sync` | Apply an account-bound note, card rating or student Python report |
| POST | `/auth/<name>` | Start a configured external identity provider flow |
| GET, POST | `/auth/<name>/callback` | Process the provider response and establish a session |
| GET, POST | `/builder` | Instructor or admin course authoring and submission for approval |
| GET, POST | `/builder/<cid>` | Instructor or admin course authoring and submission for approval |
| GET | `/certificate/<code>.pdf` | Authorized certificate PDF download |
| GET | `/code` | Signed-in problem search and difficulty filters |
| GET | `/code/<slug>` | Signed-in exercise IDE, examples, tests, hints and recent result |
| POST | `/code/<slug>/hint` | Student unlock of the next hint for 2 XP |
| GET | `/code/leaderboard` | Signed-in global rankings, solved count, streak and XP |
| GET | `/code/review/<slug>` | Instructor or administrator review of enrolled submissions and potential matches |
| GET | `/code/runtime` | Signed-in sandbox frame that hosts a disposable Python worker |
| GET, POST | `/course/<cid>` | Published outline or authorized preview, enrollment and learner review |
| GET | `/healthz` | Public service and version check |
| POST | `/language` | Choose one of the enabled interface languages |
| GET, POST | `/lesson/<lid>` | Enrolled learner or course staff view, discussion and learner completion |
| GET | `/lesson/<lid>/<kind>` | Course-authorized video or attachment download |
| GET, POST | `/login` | Public account registration or sign-in, with a second factor when enabled |
| POST | `/logout` | End the active session |
| GET | `/offline` | Public offline shell with local opt-in controls |
| GET, POST | `/profile` | Manage the signed-in user's profile and two-factor authentication |
| GET, POST | `/register` | Public account registration or sign-in, with a second factor when enabled |
| GET | `/static/<path:filename>` | Public styles, scripts, icons and local browser runtimes |
| GET | `/study` | Signed-in StudyMate entry |
| GET, POST | `/study/<tab>` | Personal tools for cards, notes, writing, practice and GPA |
| GET | `/sw.js` | Public service worker with root scope |
| GET | `/verify/<code>` | Public certificate verification by code |

StudyMate tabs are `/study/cards`, `/study/notes`, `/study/writing`, `/study/practice`, `/study/gpa`. Lesson media kinds are video and attachment.

## All 27 database tables

| Table | Purpose | Columns |
| --- | --- | --- |
| `attempts` | Question snapshot and timing or score | id, uid, mode, payload, started, finished, result |
| `audit` | Administrative and activity records | id, actor, event, target, created |
| `cards` | Front and back of each custom card | id, deck, front, back |
| `certificates` | Issued credentials and display names | id, uid, cid, learner, title, issued |
| `code_submissions` | Source and client-reported practice results | id, uid, problem, source, passed, total, elapsed, created |
| `completions` | Unique learner and lesson pairs | uid, lid |
| `courses` | Course metadata, owner and approval state | id, owner, title, summary, level, language, tags, state, created |
| `deadlines` | Optional lesson due date | lid, day |
| `decks` | Personal decks and optional course association | id, uid, title, cid |
| `enrollments` | Course membership | uid, cid, started |
| `essays` | Saved writing comparison sources | id, uid, body, created, digest |
| `files` | Uploaded lesson media | lid, kind, mime, content |
| `identities` | External sign-in links | provider, subject, uid |
| `lessons` | Learning content, answer and linked lab | id, mid, title, pos, notes, video, question, answer, lab |
| `limits` | Request counters | bucket, hits, expires |
| `modules` | Ordered course units | id, cid, title, pos |
| `notes` | Private editable text and revision | id, uid, title, body, updated, revision |
| `posts` | Lesson discussion threads | id, uid, lid, parent, body, created |
| `questions` | Personal quiz library | id, uid, topic, question, answer |
| `reviews` | Course ratings and comments | uid, cid, rating, body |
| `rewards` | Unique XP events, hint deductions and zero-point deck passes | uid, event, xp, day |
| `semesters` | Weighted subject history by grading scale | id, uid, title, scale, grades, created |
| `sessions` | Expiring browser sessions | id, uid, expires |
| `settings` | Brand and available languages | id, brand, accent, languages, logo |
| `study_reviews` | Per-learner scheduling, repetitions and ease | uid, card, due, repetitions, days, ease |
| `sync_receipts` | Account-bound operation IDs for note and card replay protection | uid, op, created |
| `users` | Account, role and login protection | id, email, name, password, role, active, otp, last_step, failed, locked |

Session and rate-limit records are transient and excluded from backups. Starter vocabulary and Python problems are bundled with the app. Older backups restore with empty tables for newer features.

### Named indexes

`attempts_owner` (attempts), `card_list` (cards), `code_author` (code_submissions), `code_problems` (code_submissions), `course_learners` (enrollments), `course_state` (courses), `deadline_day` (deadlines), `essays_owner` (essays), `lesson_lab` (lessons), `lesson_order` (lessons), `lf_session_user` (sessions), `module_order` (modules), `notes_owner` (notes), `review_course` (reviews), `review_due` (study_reviews), `rewards_day` (rewards), `semesters_owner` (semesters), `thread_order` (posts).

## Python exercise catalog

| Exercise | Path | Level | Mode | Cases |
| --- | --- | --- | --- | --- |
| Hello, student | `/code/hello` | Beginner | function | 4 |
| Crowsnest | `/code/crowsnest` | Beginner | function | 4 |
| Picnic | `/code/picnic` | Beginner | function | 4 |
| Jump the Five | `/code/jump` | Beginner | function | 4 |
| Howler | `/code/howler` | Beginner | function | 4 |
| Word counter | `/code/count` | Beginner | function | 4 |
| Apples and Bananas | `/code/apples` | Beginner | function | 4 |
| Study minutes | `/code/minutes` | Beginner | function | 4 |
| Gashlycrumb | `/code/gashlycrumb` | Intermediate | function | 4 |
| Telephone | `/code/telephone` | Intermediate | function | 4 |
| Bottles | `/code/bottles` | Intermediate | function | 4 |
| Letter supply | `/code/ransom` | Intermediate | function | 4 |
| Rhyme groups | `/code/rhyme` | Intermediate | function | 4 |
| Inside out | `/code/shuffle` | Intermediate | function | 4 |
| Letter points | `/code/score` | Intermediate | function | 4 |
| Median | `/code/median` | Intermediate | function | 4 |
| Study streak | `/code/streak` | Challenge | function | 4 |
| Balanced brackets | `/code/brackets` | Challenge | function | 5 |
| Three in a row | `/code/grid` | Challenge | function | 5 |
| Run lengths | `/code/encode` | Challenge | function | 4 |
| Transpose | `/code/transpose` | Challenge | function | 4 |
| Merge intervals | `/code/ranges` | Challenge | function | 4 |
| Distinct window | `/code/unique` | Challenge | function | 4 |
| Fewest coins | `/code/coins` | Challenge | function | 5 |
| Roll call | `/code/roll-call` | Beginner | stdio | 4 |
| Running balance | `/code/running-balance` | Intermediate | stdio | 4 |
| Word podium | `/code/word-podium` | Challenge | stdio | 4 |
