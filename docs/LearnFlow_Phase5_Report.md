# LearnFlow 1.4 | Phase 5 release and migration guide

24 December 2026 · Jean Michel Mujyambere

I extended Phase 4 commit `fd33ef0` with a staff workspace, versioned website content, media processing and a data manager. The updated application has 47 route patterns, 37 database tables and 20 named indexes. This guide covers the new controls and how to upgrade an existing installation. No live database was changed.

## Upgrade without losing access

1. Save a database-native backup and keep the existing SECRET_KEY in a separate secure location. Before upgrading production, test the change on a database copy. Stop older app workers during the upgrade.
2. Install the requirements and point DATABASE_URL at persistent storage. The production database should be PostgreSQL 16 or newer. The first app startup performs the migration. Existing Admins become Managers with no grants. Their prior sessions end. Students, instructors and course data remain in place.
3. On a new installation without a suitable account, run `python -m flask --app app create-admin`. The command retains its old name and creates an unprivileged Manager. Skip this step if an active account with a local password already exists.
4. Run `python -m flask --app app designate-owner` in the trusted server console. Enter the exact email of the intended account and confirm it. The command refuses to run again after an active Owner exists. Sign in again, review the team and enable two-factor authentication.
5. Assign permanent or temporary abilities to each Manager. Test the granted pages with a separate account. Keep a second trusted Owner for account recovery.

The demo seed explicitly designates the local demonstration account only on an empty development database. The production CLI disables demo seeding. No production Owner email, password or key ships with the release.

## How authorization works

Visitors can use public pages. Students can learn and submit practice work. Instructors manage their own courses. Managers need explicit grants. Owners manage staff, the site, content and allowed records. Managers cannot assign roles or grants, access another user's profile editor or use backup and restore.

Staff profile changes require the current password. Email, name, phone, bio, avatar, password and two-factor setup are available under My profile. Changes revoke sessions. Personal activity preferences switch between all recent events and security events without changing the audit trail.

An Owner can change roles and active status in Team. Database triggers prevent removal of the final active Owner. SQLite serializes writers and checks the remaining active accounts. PostgreSQL updates a protected counter with a conditional write so competing requests cannot both remove the final two Owners. Application roles have no editing path for this counter. The audit table rejects deletion and modification. Production database administrators must still protect database credentials and backups.

### Manager abilities

| Ability | Access |
| --- | --- |
| `cms.manage` | Website and media |
| `catalog.manage` | Course authoring and approval |
| `problems.manage` | Python exercises |
| `data.view` | Browse eligible records |
| `data.export` | Download eligible CSV |
| `data.edit` | Change eligible records |
| `audit.read` | Read activity history |

The ability matrix saves permanent checkboxes separately from expiring grants. A temporary grant requires a reason and UTC expiry. A Manager has one grant per ability. Replacing a permanent grant with a temporary one makes that ability expire. Saving grants signs the affected Manager out. Expiry is checked again on requests.

Page rules can add a second requirement. They cannot replace the base permission or open the Team, Abilities, backup or restore pages.

| Page | Base ability |
| --- | --- |
| `/admin/cms` | `cms.manage` |
| `/admin/catalog` | `catalog.manage` |
| `/admin/problems` | `problems.manage` |
| `/admin/data` | `data.view` |
| `/admin/audit` | `audit.read` |

## Website and media

In Website, choose a content type, slot name, language and audience. Give repeated entries distinct names such as `admissions` and `exams`. Save a draft and publish it when ready. Each version is retained. Select Roll back on a previous version to republish it. Use UTC for timed publication windows.

- Hero, landing sections, announcements, banners, FAQs, dashboard copy, footer links, terms and privacy pages use structured fields. The server renders application templates only. Text uses escaping or restricted Markdown. Links accept local paths or HTTPS.
- Choose `ui_overrides`, an existing interface label and a translation for English, Russian, French, Spanish, Arabic or Chinese. Account and back-office interfaces keep their application labels. Custom staff instructions are in English.
- Media Studio accepts PNG, JPEG and WebP files up to 2 MiB. It checks signatures and decoded format, rejects animation, limits each edge to 4096 pixels and the total to 12 million pixels. Crop coordinates are left, top, right, bottom. The app resizes to a maximum output edge of 2048 pixels and stores a newly encoded PNG without metadata under a random filename in the database. Replacement changes the URL.
- Enter KPI text or up to 16 label and integer pairs for learner growth, completion, skills and countries. SVG text is escaped. Custom figures are labeled manual or demo. The measured counts come from active student accounts and issued certificates.
- Use Catalog and Builder for courses, modules, lessons and their attached short-answer quizzes. Featured items and order affect the catalog, resume flow and quiz order. Unpublishing part of a course moves the course to draft. Approve its parts before publishing again. Dependencies can block deletion.
- The Python page edits exercise instructions, starter code, hints, difficulty, mode and public test pairs. New versions begin as drafts. Unlink a problem before editing or unpublishing it. Submission history prevents deletion. The Pyodide worker remains responsible for all student code execution. Reported passes are practice evidence only.

## Data Manager

The table selector exposes a fixed set of fields. Searches use bound values. The sort column must be on the selected table's list. The legacy Owner overview also retains its masked, read-only table previews.

| Table | Visible columns | Editable columns |
| --- | --- | --- |
| `users` | id, name, role, active | Read only |
| `courses` | id, title, summary, tags, state | title, summary, tags |
| `modules` | id, cid, title | title |
| `lessons` | id, mid, title | title |
| `posts` | id, lid, uid, body | body |
| `certificates` | id, uid, cid, title, issued | Read only |
| `code_submissions` | id, uid, problem, passed, total, elapsed, created | Read only |
| `cms_versions` | id, slot, lang, created | Read only |

Managers can access only the three catalog tables here. Editing requires both data editing and catalog access. Course records must be in draft. Posts can be edited only by an Owner. Credentials, role changes, sessions, grants and security logs cannot be imported through CSV.

CSV import updates existing rows by ID. Include `id` first followed by one or more eligible columns. Use UTF-8, no duplicate IDs, up to 200 rows and 500,000 bytes. After preview, confirm with the current password within ten minutes. The signed preview binds the account, table and old and new values. The app rechecks permissions, current values and all rows in a transaction. A stale record cancels the batch. The audit entry retains per-field digests of the old and new values. CSV exports prefix formula-like cells with an apostrophe.

## Backup and recovery boundary

The encrypted application backup requires the original secret. Restore checks the active Owner and requires matching account IDs, roles and activation states. The app keeps current credentials, identity links, role grants, page rules, sync receipts and append-only audit history. It replaces application content in one transaction, records the restore and clears sessions. An older archive never designates a new Owner. If account sets have changed or a server is lost, use a protected database-native backup in an isolated recovery environment.

## Verification

The Phase 4 baseline passed all 108 tests before implementation. The Phase 5 suite adds 21 cases. Existing tests now supply the required password for sensitive operations and use real staff identities for access checks. A forged role or unknown reviewer is rejected.

| Check | Result |
| --- | --- |
| SQLite | 129 of 129 passed |
| PostgreSQL 16.2 | 129 of 129 passed in temporary schemas |
| Migration | SQLite and PostgreSQL preserved notes, downgraded both legacy Admins, invalidated sessions and retained the explicitly selected Owner after restart |
| Browser | 646 page checks across five roles, six languages, desktop light and 390px dark layouts |
| Accessibility | 146 English page checks and the active offline workspace with axe-core |
| Staff workflow | Owner grant, Manager denial on Team, two publications and one-click rollback tested in Chromium at 390px |
| Regression | Local OCR, simulated dictation, worker timeout and isolation, offline execution and sync |
| Static validation | Pyflakes, JavaScript syntax, whitespace and Bandit checks with reviewed SQL identifier allowlists |

Automated browser checks cover selected page states. They cannot establish full WCAG compliance or validate every combination of custom content. I did not deploy, migrate a production database or test live sign-in providers. The archive includes raw verification logs and the README contains the commands.

## Route inventory

| Methods | Path |
| --- | --- |
| GET | `/` |
| GET, POST | `/admin` |
| GET, POST | `/admin/abilities` |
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
| POST | `/api/code/review` |
| POST | `/api/code/submit` |
| GET | `/api/offline` |
| GET | `/api/offline/session` |
| POST | `/api/offline/sync` |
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
| GET, POST | `/course/<cid>` |
| GET | `/healthz` |
| POST | `/language` |
| GET, POST | `/lesson/<lid>` |
| GET | `/lesson/<lid>/<kind>` |
| GET, POST | `/login` |
| POST | `/logout` |
| GET | `/media/<filename>` |
| GET | `/offline` |
| GET | `/privacy` |
| GET, POST | `/profile` |
| GET, POST | `/register` |
| GET | `/static/<path:filename>` |
| GET | `/study` |
| GET, POST | `/study/<tab>` |
| GET | `/sw.js` |
| GET | `/terms` |
| GET | `/verify/<code>` |

## Database inventory

`attempts`, `audit`, `cards`, `catalog_order`, `certificates`, `cms_heads`, `cms_versions`, `code_submissions`, `completions`, `courses`, `deadlines`, `decks`, `enrollments`, `essays`, `files`, `hidden_items`, `identities`, `lessons`, `limits`, `manager_grants`, `media_assets`, `modules`, `notes`, `owner_guard`, `page_rules`, `posts`, `problem_edits`, `profiles`, `questions`, `reviews`, `rewards`, `semesters`, `sessions`, `settings`, `study_reviews`, `sync_receipts`, `users`.
