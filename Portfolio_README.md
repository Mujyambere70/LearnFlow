# LearnFlow 1.5.1 | Course platform and browser Python lab

Jean Michel Mujyambere · Applied Mathematics and Informatics

I built LearnFlow to connect lessons, spaced review, programming practice and peer feedback. The most interesting engineering decision was how to keep coding practice responsive while describing the evidence honestly. I run Python in the browser. The server reads its syntax tree, checks result counts and records practice. A certificate identifies course records separately from browser-reported outcomes.

In this update I separated a browser solve from the evidence needed to issue a certificate. I also tested what happens when two learners share a device and when an older database is reopened. All 168 tests passed on each database. Chromium loaded 778 pages across five roles and six languages. The release notes list the limits of these checks.

## Five-minute demonstration

1. Follow the empty demo setup in README.md with a disposable database.
2. Enroll in the programming course as a student. Complete the first lesson and open the flashcards at /study/cards.
3. At /code/howler compare a function that returns its input with one that converts text to uppercase. Look at the actual and expected values.
4. Visit /paths to inspect the Python Backend Engineer Track. Publish a sample portfolio, open it in a private window, revoke it and reload the old link.
5. In a separate Owner session delegate only website access to a test Manager. Compare /admin/cms with /admin/team. The script tools/office_check.py automates this example with temporary accounts.

## Design choices

| Problem | Implementation |
|---|---|
| An endless loop can block a student | Isolated Pyodide worker with a five-second execution budget |
| A sync retry can duplicate progress | Operation receipts and unique achievement keys |
| Two staff accounts can change at once | Database guard for the last active Owner |
| A public link can outlive consent | Random publication identifier invalidated on save or revoke |
| Web machines may stop | Separate worker, leased jobs, cancellation checks and delayed retries |

The archive includes the Python source, browser assets, eight test files, the workflow and release logs. The report contains screenshots, diagrams and a data dictionary. Synthetic accounts were used for testing. Provider adapters used mocks. Production availability remains unverified.
