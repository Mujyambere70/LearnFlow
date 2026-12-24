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
