COURSES = [
    (
        "Python Programming from Scratch",
        "Write your first programs with variables, decisions and loops. Build a small tool that totals your weekly study time.",
        "Programming",
        "Beginner",
        [
            (
                "First steps",
                "Variables and values",
                "A **variable** gives a value a name. Try changing the number of sessions.\n\n```python\nsessions = 3\nprint(sessions * 25)\n```",
                "What number does this print?",
                "75",
            ),
            (
                "Working with lists",
                "Sum a week of study",
                "Use `sum([25, 30, 45])` to add minutes. Divide the result by 60 to convert to hours.",
                "How many minutes in total?",
                "100",
            ),
        ],
    ),
    (
        "Russian & English Academic Essentials",
        "Read a short abstract, explain a result and build a bilingual vocabulary for university seminars.",
        "Languages",
        "Beginner",
        [
            (
                "Reading",
                "Find the research question",
                "**Цель исследования** means the aim of a study. Look at the first paragraph. What is the author trying to learn?",
                "",
                "",
            ),
            (
                "Presenting",
                "Describe a change",
                "Use *increased by* for a difference. Продажи выросли на 20% means sales increased by 20%.",
                "What is the percentage increase? Enter a number.",
                "20",
            ),
        ],
    ),
    (
        "Applied Data Analysis",
        "Explore a real-world question with a small dataset. Compare averages and choose a chart that tells the story.",
        "Data science",
        "Intermediate",
        [
            (
                "Summaries",
                "Mean and outliers",
                "Sort the delivery times: **12, 14, 16, 18, 90**. The slowest trip has a large effect on the mean.",
                "What is the median?",
                "16",
            ),
            (
                "Visual thinking",
                "Choose a chart",
                "Use a line chart for values over time. Use bars to compare categories.\n\n- Label each axis\n- State the units\n- Check the scale",
                "",
                "",
            ),
        ],
    ),
]


def seed(store, password, roadmaps=False):
    import os

    if os.getenv("LEARNFLOW_PRODUCTION") or os.getenv("FLY_APP_NAME"):
        raise RuntimeError("Demo seed is disabled in production")
    with store.tx() as t:
        if t.one("SELECT id FROM users"):
            return
    ids = {
        role: store.register(
            dict(name=name, email=role + "@learnflow.demo", password=password),
            "manager" if role == "admin" else role,
        )
        for role, name in [
            ("admin", "Jean Michel"),
            ("instructor", "Maya Laurent"),
            ("student", "Alex Kim"),
        ]
    }
    store.designate("admin@learnflow.demo")
    admin = {"role": "owner", "id": ids["admin"]}
    teacher = {"role": "instructor", "id": ids["instructor"]}
    for title, summary, tags, level, lessons in COURSES:
        cid = store.build(
            teacher,
            dict(
                action="course",
                title=title,
                summary=summary,
                tags=tags,
                level=level,
                language="en",
            ),
        )
        for i, (module, lesson, notes, q, a) in enumerate(lessons, 1):
            store.build(teacher, dict(action="module", title=module, pos=i), cid)
            mid = store.detail(cid, teacher)["modules"][-1]["id"]
            store.build(
                teacher,
                dict(
                    action="lesson",
                    mid=mid,
                    title=lesson,
                    notes=notes,
                    pos=1,
                    question=q,
                    answer=a,
                    lab="Python" if tags == "Programming" else "",
                ),
                cid,
            )
        store.build(teacher, dict(action="submit"), cid)
        store.manage(admin, {"action": "approve", "id": cid}, {})
    if roadmaps:
        from werkzeug.datastructures import MultiDict

        ids_by_title = {c["title"]: c["id"] for c in store.catalog()[0]}
        python, language, data = [ids_by_title[row[0]] for row in COURSES]
        tracks = {
            "Python Backend Engineer Track": [
                ("Python foundations", [python], ["hello", "howler"]),
                ("Transform and validate", [], ["brackets", "ranges"]),
                ("Data and reporting", [data], ["running-balance"]),
            ],
            "International Academic Success Track": [
                ("Academic vocabulary", [language], []),
                ("Working with evidence", [data], ["median"]),
            ],
        }
        for title, steps in tracks.items():
            track = store.path_action(teacher["id"], dict(action="create", title=title))
            for stage, courses, problems in steps:
                store.path_action(
                    teacher["id"],
                    MultiDict(
                        dict(
                            action="stage",
                            track=track,
                            title=stage,
                            courses=courses,
                            problems=problems,
                        )
                    ),
                )
            store.path_action(teacher["id"], dict(action="publish", track=track))
