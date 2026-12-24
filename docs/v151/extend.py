from contextlib import contextmanager
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from pathlib import Path
from PIL import Image
import json, re

root = Path("learnflow")
qa = Path("qa8")
out = Path("output/v1.5.1")
out.mkdir(parents=True, exist_ok=True)
D = Document("output/LearnFlow_Project_Report.docx")
ink = "183347"
green = "006B60"
grey = "466476"
rgb = RGBColor.from_string


def r(p, v, size=11, color=ink, b=False, font="Carlito"):
    t = p.add_run(str(v))
    t.font.name = font
    t.font.size = Pt(size)
    t.font.color.rgb = rgb(color)
    t.bold = b
    return t


def line(v, size=11, color=grey, b=False):
    p = D.add_paragraph()
    r(p, v, size, color, b)
    return p


def para(v):
    return D.add_paragraph(v)


def h(v):
    return D.add_heading(v, 2)


def shading(el, c):
    x = OxmlElement("w:shd")
    x.set(qn("w:fill"), c)
    el.append(x)


def tab(head, rows, widths, size=10, pad=3):
    t = D.add_table(rows=0, cols=len(head))
    t.autofit = False
    for c, w in zip(t.columns, widths):
        c.width = Cm(w)
    for i, row in enumerate([head] + rows):
        tr = t.add_row()
        pr = tr._tr.get_or_add_trPr()
        pr.append(OxmlElement("w:cantSplit"))
        if not i:
            pr.append(OxmlElement("w:tblHeader"))
        for j, (c, v) in enumerate(zip(tr.cells, row)):
            c.width = Cm(widths[j])
            shading(
                c._tc.get_or_add_tcPr(),
                ink if not i else ("EAF4F2" if i % 2 else "F5F8FA"),
            )
            p = c.paragraphs[0]
            f = p.paragraph_format
            f.space_before = Pt(pad)
            f.space_after = Pt(pad)
            f.line_spacing = 1.03
            r(
                p,
                v,
                size,
                "FFFFFF" if not i else (green if j == 0 else ink),
                not i or j == 0,
            )


def note(v):
    p = line(v, 10.5, green, True)
    p.paragraph_format.space_before = Pt(8)


def img(name, w=16.8, limit=15):
    a, b = Image.open(name).size
    p = D.add_paragraph()
    p.alignment = 1
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1
    pic = p.add_run().add_picture(str(name), width=Cm(min(w, limit * a / b)))
    pic._inline.docPr.set("descr", str(name).split("/")[-1].split(".")[0])


def cap(v):
    line(v, 10, grey)


def code(f, lo, hi):
    text = "\n".join((root / f).read_text().splitlines()[lo - 1 : hi])
    line(f + "    /    lines " + str(lo) + " to " + str(hi), 10, green, True)
    p = D.add_paragraph()
    shading(p._p.get_or_add_pPr(), "F0F5F7")
    p.paragraph_format.line_spacing = 1.12
    r(p, text, 8.2, ink, False, "DejaVu Sans Mono")


def page(num, v):
    p = line("CHAPTER  " + str(num).zfill(2) + "     /     LEARNFLOW", 10, green, True)
    p.paragraph_format.page_break_before = True
    D.add_heading(v, 1)


def shot(name):
    return "shots8/" + name + ".png"


def crop(name, bot):
    im = Image.open(shot(name))
    target = "qa8/" + name + "-crop.png"
    im.crop((0, 0, im.width, bot)).save(target)
    return target


def strip(names):
    ims = [Image.open(shot(n)).convert("RGB") for n in names]
    canvas = Image.new(
        "RGB",
        (sum(i.width for i in ims) + 18 * (len(ims) - 1), max(i.height for i in ims)),
        "white",
    )
    x = 0
    for im in ims:
        canvas.paste(im, (x, 0))
        x += im.width + 18
    name = "qa8/" + names[0] + "-row.png"
    canvas.save(name)
    return name


# Extend the actual Phase 7 document. Keep all original relationships and images.
original = D.paragraphs
original[1].add_run("  /  1.5.1").font.size = Pt(19)
original[6].add_run("  •  Historical baseline")
D.sections[0].header.paragraphs[0].runs[
    0
].text = "LEARNFLOW      /      SOFTWARE ENGINEERING                                      RELEASE  1.5.1"
for p in original:
    if p.text.startswith("CHAPTER  "):
        r(p, "     /     1.5 ARCHIVE", 9, grey, True)
    if re.match(r"^Figure (?:[6-9]|1[0-4])\.", p.text):
        r(p, "   Historical capture, version 1.5.", 9, green, True)
notice = original[8].insert_paragraph_before()
r(notice, "Reading this edition", 11, green, True)
notice = original[8].insert_paragraph_before()
r(
    notice,
    "The original pages document version 1.5. The additions in Chapters 4 to 8 describe 1.5.1. Use the new results for release decisions. Earlier screenshots and counts remain as historical evidence.",
    10.5,
)
toc = qa / "toc.json"
if toc.exists():
    for row, n in zip(D.tables[0].rows[1:], json.loads(toc.read_text())):
        row.cells[-1].paragraphs[0].runs[0].text = str(n)
D.core_properties.title = "LearnFlow 1.5.1 | Extended project report"


@contextmanager
def section(number, title):
    anchor = next(
        p._p
        for p in original
        if p.text.startswith("CHAPTER  " + str(number + 1).zfill(2) + " ")
    )
    body = D._element.body
    before = len(body) - 1
    page(number, title)
    yield
    for el in list(body)[before:-1]:
        anchor.addprevious(el)


def log(n):
    return (qa / (n + ".log")).read_text()


def duration(n):
    assert (qa / (n + ".rc")).read_text().strip() == "0"
    assert "\nOK\n" in log(n)
    return re.search(r"Ran 168 tests in ([.0-9]+)s", log(n))[1]


with section(4, "Course evidence and practice"):
    h("4.4   A second decision after lesson completion")
    para(
        "The earlier flow used one result for two decisions. A successful browser claim could complete a coding lesson and, if that was the last requirement, issue a course certificate. I separated those decisions while keeping the practice reward."
    )
    img("qa8/gate.png", 16.6, 12.4)
    cap(
        "Figure 15. The certificate check for a course containing a Python lab. The upper branches can happen in either order. The server still checks enrollment and publication."
    )
    para(
        "I chose a minimum of one server-checked lesson question or linked deck quiz in a coding course. A course made entirely of browser exercises can reach full practice progress without issuing a certificate. Instructors who want a course record need to configure a server check."
    )
    para(
        "A recorded quiz answer cannot establish independent Python skill. The certificate describes course completion. It does not award a verified Python grade."
    )
with section(4, "Data dictionary update"):
    h("4.5   New relation for release 1.5.1")
    para(
        "I added lesson_checks in the startup transaction. The original 54 tables and their 255 fields remain in the preceding dictionary. The new totals are 55 tables and 259 fields."
    )
    tab(
        ["Column", "SQL type", "Key", "Meaning"],
        [
            ("uid", "TEXT", "PK 1", "Student who passed the server check."),
            ("lid", "TEXT", "PK 2", "Completed lesson that contains the check."),
            (
                "method",
                "TEXT",
                "PK 3",
                "Either question or deck. A browser solve cannot be recorded here.",
            ),
            (
                "checked_at",
                "BIGINT",
                "Required",
                "Time of the first accepted result, in Unix seconds.",
            ),
        ],
        [3.1, 2.7, 2.6, 8.4],
        10.5,
        5,
    )
    h("4.6   Keeping the old records")
    para(
        "All four fields are required. The pair uid and lid refers to the same pair in completions. A deleted completion also deletes its evidence. A duplicate check for the same learner, lesson and method leaves the first timestamp unchanged."
    )
    para(
        "I did not convert older completions into successful checks. The old rows cannot tell me how a learner passed. Already issued certificates stay available. For a new track certificate, an older coding course still needs a recorded check."
    )
    tab(
        ["Situation", "Effect of upgrading"],
        [
            (
                "Previously issued course record",
                "The existing identifier and learner name remain intact.",
            ),
            (
                "Old progress with no evidence",
                "The progress remains visible. A new qualifying check is required for a coding course.",
            ),
            (
                "Legacy application snapshot",
                "The table is outside the earlier export list. Restoring completions can remove their checks. Use a full native database backup.",
            ),
            (
                "Repeated startup",
                "The schema creation is idempotent and inserts no guessed grades.",
            ),
        ],
        [6, 10.8],
        10.5,
        5,
    )
    note(
        "This table stores the kind of check and its time. It does not store a copy of the answer or a question revision."
    )
with section(5, "Server checks and SQL parameters"):
    h("5.3   One store policy for both submission routes")
    code("evidence.py", 6, 13)
    para(
        "I added V151Mixin to Store. The lesson handler records a correct answer. The study handler can also record a linked quiz. Online and synchronized Python attempts share the same practice path, which never writes question evidence."
    )
    code("db.py", 125, 130)
    h("5.4   How I translate placeholders")
    para(
        "Replacing every question mark damaged SQL such as SELECT '?'. I now scan a statement from left to right. When the scanner reaches a quoted string, a quoted identifier, a dollar-quoted function or a comment, it copies the whole segment. A question mark in normal SQL becomes a bound slot. The driver receives the values separately."
    )
    tab(
        ["Example in a query template", "Result"],
        [
            (
                "SELECT '?', ?",
                "The first question mark stays inside the string. The second takes a value.",
            ),
            (
                "/* question ? */",
                "The comment consumes no values. Nested block comments are counted.",
            ),
            (
                "data ?? ?",
                "The paired marks mean the PostgreSQL JSON existence operator. The last mark binds one value.",
            ),
            ("Unclosed dollar quote", "Reject the statement before executing it."),
        ],
        [6.3, 10.5],
        10,
        4,
    )
    para(
        "This adapter handles the templates used in LearnFlow. It is not a general SQL parser. Application code must still use fixed or explicitly allowed identifiers."
    )
with section(5, "Offline data and execution boundaries"):
    img("qa8/storage.png", 16.6, 11.8)
    cap(
        "Figure 16. The account marker selects the local partition. The server authorizes each operation using the signed-in session and a form token."
    )
    para(
        "Notes, pending operations and Python drafts now use keys that include the account ID. The marker contains no session secret. During logout the page removes local study entries, and storage events invalidate an open offline tab. A different account receives its own empty working copy."
    )
    para(
        "I tested a disconnected edit and replay after reconnection. The server groups an operation ID with the current account and ignores a repeated save. If another device has already edited the note, the server can keep a separate conflict copy."
    )
    h("5.5   Running a submission")
    para(
        "The page checks the 8,000-character limit before loading the runner. The worker checks it again. Asset fetches omit credentials. Python runs in a worker created inside an opaque sandbox with network connections blocked. The five-second timer starts after the runtime is ready. Flask only parses submitted code."
    )
with section(5, "Current lesson and review screens"):
    img(crop("student-en-10-1200", 630), 16.7, 8.6)
    cap(
        "Figure 17. Version 1.5.1, student, English, 1200 px. The lesson explains which activity supplies independent evidence before the student enters the coding workspace."
    )
    img(crop("instructor-fr-4-1200", 620), 16.7, 8.6)
    cap(
        "Figure 18. Version 1.5.1, instructor, French, 1200 px. The review page identifies the browser result and asks for human review before drawing a conclusion about authorship."
    )
    para(
        "I kept the existing forms, CSS variables and navigation. The text uses the six existing translation catalogs. The instructor can inspect authorized course submissions. The similarity indicator alone cannot prove copying or originality."
    )
with section(5, "Current mobile captures"):
    img(
        strip(["student-ar-10-390", "student-ru-10-390", "student-zh-10-390"]),
        16.8,
        12.4,
    )
    cap(
        "Figure 19. Version 1.5.1 at 390 by 844. From left to right, Arabic with right-to-left layout, Russian and Chinese. All three are real dark-mode lesson captures."
    )
    h("5.6   What I inspected")
    para(
        "The new message wraps above the exercise. I checked the order of the controls and the placement of the XP balance in the narrow layout. The course title and exercise text still use the language in which they were written."
    )
    para(
        "I kept the existing font, spacing and mobile breakpoint. The new explanation takes more vertical room in Russian. It remains readable without horizontal scrolling. These screenshots illustrate selected states. The route matrix measures width across the other language and role combinations."
    )
with section(6, "Regression cases added in 1.5.1"):
    para(
        "The first 157 tests remain in the project. I updated the health version expectation and added 11 cases in tests/test_v151.py. The inputs below include an intentionally false success claim. Its source simply returns the original string."
    )
    tab(
        ["Case", "Action", "Expected and observed on both engines"],
        [
            (
                "01  SQL text",
                "Use literal question marks, comments, percent signs and dollar quotes.",
                "Exactly two real parameter slots remain.",
            ),
            (
                "02  Operators",
                "Use a JSON existence operator and an escaped quote.",
                "The operator survives. Unclosed quotes are rejected.",
            ),
            (
                "03  Browser last",
                "Finish a reading and submit a claimed pass.",
                "Both lessons show progress, with no certificate or independent check.",
            ),
            (
                "04  Reading last",
                "Claim a pass and then finish the reading.",
                "Changing the order cannot issue a certificate.",
            ),
            (
                "05  Checked answer",
                "Send 3, then 4, for a question asking for 2 + 2.",
                "The incorrect answer fails. The accepted answer supplies the evidence.",
            ),
            (
                "06  Sync",
                "Use a list as the problem, oversized source, integer flags and a repeated ID.",
                "Bad types fail. Replaying a valid operation creates one submission.",
            ),
            (
                "07  Driver",
                "Query the selected backend and force an exception inside a transaction.",
                "The selected engine responds. The audit insert rolls back.",
            ),
            (
                "08  Migration",
                "Start twice with existing completion data and no evidence table.",
                "Users and progress remain. No checks are invented.",
            ),
            (
                "09  Logout",
                "Open the private snapshot, then sign out.",
                "The scope cookie disappears. The snapshot contains no CSRF token.",
            ),
            (
                "10  Production",
                "Enable production configuration in an isolated test.",
                "Secure session cookies are enabled and demo seeding is rejected.",
            ),
            (
                "11  Legacy track",
                "Use an older course certificate and a new claimed solve.",
                "The old record stays available. A new track certificate is withheld.",
            ),
        ],
        [3.6, 6.1, 7.1],
        10.1,
        4,
    )
    note(
        "I also upgraded a seeded copy of commit 1a3ff8d and started it twice on each database. Nine sets of rows, including certificates and audit history, matched the originals."
    )
with section(6, "Current execution evidence"):
    for n, title in [("final_sqlite", "SQLite"), ("final_pg", "PostgreSQL 16.2")]:
        line(
            title
            + "     /     168 of 168 passed     /     "
            + duration(n)
            + " seconds",
            10,
            green,
            True,
        )
        img("qa8/" + n + ".png", 16, 4.4)
    cap(
        "Figure 20. The final sections of the two unedited log files opened in Chromium and captured with Playwright. The PostgreSQL run used a temporary local server."
    )
    tab(
        ["Command or check", "Exit", "Current result"],
        [
            (
                "python -m unittest discover -s tests -v",
                "0, 0",
                "168 on each engine. No skips. The PostgreSQL test checks the server version.",
            ),
            ("python -m pyflakes *.py tests/*.py tools/*.py", "0", "No diagnostics."),
            (
                "python -m bandit -q *.py",
                "0",
                "No application findings under the existing annotations.",
            ),
            (
                "python -m bandit -q *.py tools/*.py",
                "1",
                "69 low findings in test and packaging tools. No medium or high findings.",
            ),
            (
                "Playwright route matrix",
                "0",
                "778 loads, 72 restricted requests denied and no detected axe violations.",
            ),
            (
                "Offline browser check",
                "0",
                "Logout across tabs, second account isolation, source limit and cache scope passed.",
            ),
            (
                "Public health request",
                "22",
                "The host returned HTTP 503. Local health returned 200.",
            ),
        ],
        [7.3, 1.6, 7.9],
        9.6,
        3,
    )
    para(
        "I installed the 41 pinned runtime packages with hash verification before the final database runs. The command register is in PROGRESS.md."
    )
with section(7, "Version comparison"):
    tab(
        ["Measure", "1.5 archive", "1.5.1 release"],
        [
            ("Source", "1a3ff8d", "Incremental change from the same commit"),
            ("Flask rules", "61", "61"),
            ("Tables and fields", "54 and 255", "55 and 259"),
            ("SQLite", "157 in 86.492 s", "168 in " + duration("final_sqlite") + " s"),
            ("PostgreSQL", "157 in 163.353 s", "168 in " + duration("final_pg") + " s"),
            ("Browser matrix", "778 loads", "778 loads, including 389 at 390 px"),
            ("Detected overflow", "0", "0"),
            ("Wider Bandit scan", "63 low", "69 low"),
            (
                "Practice evidence",
                "One completion record",
                "Separate server check for a coding course",
            ),
            ("Offline drafts", "Keyed by problem", "Keyed by account and problem"),
            (
                "Production status",
                "Unverified",
                "Unverified, public health returned 503",
            ),
        ],
        [5.3, 4.4, 7.1],
        10.2,
        5,
    )
    h("7.4   Reading the comparison")
    para(
        "The new tests cover a case I missed in the first implementation. A learner could send an incorrect function with four success flags. The browser report still counts as a practice claim, but the server no longer issues a coding-course certificate on that evidence alone."
    )
    para(
        "The six additional low warnings come from checks in the offline test script. The extended scan found 64 test assertions and five warnings for Git subprocesses. I kept these visible in the release log. Test durations vary with machine load and case count. They do not measure site speed."
    )
    note(
        "The earlier Phase 7 pages keep their original commands and numbers. This table and the new log files describe the current increment."
    )
with section(8, "Remaining release conditions"):
    h("8.5   Evidence and offline limits")
    para(
        "I did not revoke any historical record. A server-checked quiz verifies an answer against saved material. It cannot confirm who typed the code. A course made up entirely of Python exercises needs an additional graded question or quiz before new certificates can be issued."
    )
    para(
        "The offline workspace is for a private browser profile. Account separation and logout clearing reduce accidental exposure. Local storage is still readable to someone who controls the device. A disconnected device cannot learn immediately that a session was revoked elsewhere."
    )
    h("8.6   Deployment review")
    para(
        "I kept the existing Fly region, machine size and separate reminder process. I could not confirm the database location or measure production load, so I did not switch regions or reduce memory to the starter values. Media is stored as database content. Persistence depends on a durable production database and restore testing."
    )
    para(
        "The workflow references full commit hashes. I checked the three action manifests at those exact revisions. I did not audit their full dependency trees or run the hosted workflow. The production flag remains under operator control."
    )
    tab(
        ["Condition", "Status"],
        [
            (
                "Local source and migration",
                "Checked on both databases with synthetic accounts.",
            ),
            (
                "Accessibility",
                "Automated checks and a manual sample only. No full compliance claim.",
            ),
            (
                "Docker and remote services",
                "No local Docker CLI. No production provider deliveries.",
            ),
            (
                "Push and deployment",
                "No GitHub remote in the checkout. No deployment scope, flyctl or deployment token. The live host remains unverified.",
            ),
        ],
        [5.4, 11.4],
        10.4,
        5,
    )
    note(
        "Before release, confirm the target, secrets, backups and workload sizing, then verify both the public health endpoint and the separate reminder machine."
    )
D.save(out / "LearnFlow_Project_Report_v1.5.1.docx")
