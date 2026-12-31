"""One study hub, with shareable tab URLs and private records."""

import json
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from flask import g, request, render_template, redirect, url_for, abort, Response
from db import Invalid, Missing, now
from study_store import BUILTIN, SCALES, NoteConflict, SemesterConflict, grade_target
from learning_record import csv_download

TABS = {
    "cards": "Flashcards",
    "notes": "Notebook",
    "writing": "Writing",
    "practice": "Practice",
    "gpa": "Grades",
}
TERMS = {
    "cards": "sm2 cards flashcards dictionary thesaurus vocabulary pronunciation",
    "notes": "lecture scanner notes ocr voice dictation",
    "writing": "essay writing plagiarism summary summarize similarity",
    "practice": "quiz quizzes trivia typing speed practice",
    "gpa": "gpa grade credits ects semester",
}


def setup(app, s, require):
    app.jinja_env.globals.update(study_tabs=TABS, study_terms=TERMS)

    @app.route("/study/notes/<nid>/history", methods=["GET","POST"])
    @require()
    def note_versions(nid):
        uid = g.user["id"]
        conflict = False
        if request.method == "POST":
            try:
                s.note_history(uid, nid, request.form)
            except NoteConflict:
                conflict = True
            else:
                if request.form.get("action") == "restore":
                    return redirect(url_for("study_tab",tab="notes",note=nid),303)
                return redirect(request.path,303)
        return render_template("study/versions.html",tab="notes",conflict=conflict,
                               **s.note_history(uid,nid)), 409 if conflict else 200

    @app.route("/study/notes/library", methods=["GET", "POST"])
    @require()
    def note_library():
        uid = g.user["id"]
        # Keep the search phrase out of URLs and request logs.
        query = request.form.get("q", "").strip()[:100]
        page = max(0, min(request.form.get("page", 0, type=int), 100000))
        error = None
        if request.form.get("action") == "export":
            try:
                notes = s.selected_notes(uid, request.form.getlist("selected"))
            except NoteConflict:
                error = "A note changed. Check the list and select it again."
            except Invalid:
                error = "Select up to 15 notes."
            else:
                buffer = BytesIO()
                with ZipFile(buffer,"w",compression=ZIP_DEFLATED) as archive:
                    for i, note in enumerate(notes, 1):
                        # Titles are untrusted text and never become paths.
                        archive.writestr(f"LearnFlow-{i:02}.txt", note["title"]+"\n\n"+note["body"])
                return Response(buffer.getvalue(), mimetype="application/zip",
                                headers={"Content-Disposition":"attachment; filename=LearnFlow-notes.zip"})
        rows, more = s.search_notes(uid, query, page)
        return render_template("study/library.html", tab="notes", rows=rows, more=more,
                               page=page, q=query, error=error), 409 if error else 200

    @app.get("/study/deck/<deck>/cards")
    @require()
    def browse_cards(deck):
        uid = g.user["id"]
        ctx = s.deck_cards(uid, deck)
        status = request.args.get("status", "all")
        if status not in ("all","due","new","scheduled"):
            raise Invalid()
        term = request.args.get("q","").strip()[:100]
        needle = term.casefold().replace("ё","е")
        stamp = now()
        rows = []
        for card in ctx["cards"]:
            due = card["due"]
            if ((status == "due" and due > stamp) or (status == "new" and due) or
                    (status == "scheduled" and due <= stamp)):
                continue
            if needle and not any(needle in card[k].casefold().replace("ё","е") for k in ("front","back")):
                continue
            rows.append(card)
        editable = False
        if deck not in BUILTIN:
            with s.tx() as t:
                editable = not t.one("SELECT 1 FROM lessons WHERE lab=?", ("deck:"+deck,))
        page = min(max(request.args.get("page",0,type=int),0),max(0,(len(rows)-1)//20))
        return render_template("study/browse.html", tab="cards", deck=ctx["selected"], status=status,
                               editable=editable, builtin=BUILTIN, term=term, total=len(rows), page=page,
                               rows=rows[page*20:page*20+20], stamp=stamp)

    @app.route("/study/deck/<deck>/card/<card>", methods=["GET","POST"])
    @require()
    def manage_card(deck,card):
        uid = g.user["id"]
        if request.method == "POST":
            try:
                s.manage_card(uid,deck,card,request.form)
            except Invalid:
                return render_template("study/card_edit.html", tab="cards", deck=deck,
                                       card=request.form, invalid=True), 400
            return redirect(url_for("browse_cards", deck=deck),303)
        return render_template("study/card_edit.html", tab="cards", deck=deck,
                               card=s.manage_card(uid,deck,card))

    @app.get("/study/deck/<deck>.json")
    @require()
    def export_deck(deck):
        data = s.deck_cards(g.user["id"], deck)
        package = dict(format="learnflow-cards-1", title=data["selected"]["title"],
                       cards=[[row["front"], row["back"]] for row in data["cards"]])
        return Response(json.dumps(package, ensure_ascii=False), mimetype="application/json",
                        headers={"Content-Disposition": 'attachment; filename="LearnFlow-cards.json"'})

    @app.post("/study/deck/import")
    @require()
    def import_deck():
        upload = request.files.get("deck_file")
        if not upload:
            raise Invalid()
        try:
            raw = upload.read(2_000_001)
            if len(raw) > 2_000_000:
                raise Invalid()
            record = json.loads(raw.decode("utf-8-sig"))
        except (ValueError, RecursionError):
            raise Invalid() from None
        if not isinstance(record, dict) or record.get("format") != "learnflow-cards-1":
            raise Invalid()
        pairs = record.get("cards")
        if not isinstance(pairs, list) or not 1 <= len(pairs) <= 500:
            raise Invalid()
        unique = set()
        for pair in pairs:
            if not isinstance(pair, list) or len(pair) != 2:
                raise Invalid()
            for text in pair:
                if (not isinstance(text, str) or not text.strip() or len(text) > 30000
                        or "\0" in text or any(0xD800 <= ord(c) <= 0xDFFF for c in text)):
                    raise Invalid()
            unique.add(tuple(pair))
        if len(unique) != len(pairs):
            raise Invalid()
        deck = s.new_deck(g.user["id"], {"title":request.form.get("title", "")}, pairs)
        return redirect(url_for("study_tab", tab="cards", deck=deck), 303)

    @app.get("/study/writing/drafts")
    @require()
    def writing_history():
        page = min(1000000, max(0, request.args.get("page", 0, type=int)))
        with s.tx() as t:
            drafts = t.all("""SELECT id,created,substr(body,1,180) preview,length(body) size
                              FROM essays WHERE uid=? ORDER BY created DESC,id
                              LIMIT 21 OFFSET ?""", (g.user["id"],page*20))
        return render_template("study/drafts.html", tab="writing", page=page,
                               drafts=drafts[:20], more=len(drafts)>20)

    @app.get("/study/writing/drafts/<did>.txt")
    @require()
    def download_writing(did):
        draft = s.saved_writing(g.user["id"], did)
        return Response(draft["body"], mimetype="text/plain",
                        headers={"Content-Disposition": 'attachment; filename="LearnFlow-draft.txt"'})

    @app.post("/study/writing/drafts/<did>/delete")
    @require()
    def delete_writing(did):
        if request.form.get("confirm") != "yes":
            raise Invalid()
        with s.tx(True) as t:
            if not t.run("DELETE FROM essays WHERE uid=? AND id=?", (g.user["id"],did)).rowcount:
                raise Missing()
        return redirect(url_for("writing_history"),303)

    @app.get("/study/gpa.csv")
    @require()
    def grade_export():
        history = s.history(g.user["id"])

        def rows():
            yield ("Semester", "Scale", "Subject", "Grade", "Credits", "Semester average")
            for term in history:
                for subject, grade, credits in term["rows"]:
                    yield (term["title"], term["scale"], subject, grade, credits, term["average"])
        return csv_download("LearnFlow-grades", rows())

    @app.get("/study")
    @require()
    def study():
        return redirect(url_for("study_tab", tab="cards"))

    @app.route("/study/<tab>", methods=["GET", "POST"])
    @require()
    def study_tab(tab):
        if tab not in TABS:
            abort(404)
        uid = g.user["id"]
        data = request.form
        action = data.get("action")
        post = request.method == "POST"
        ctx = dict(
            tab=tab,
            courses=(
                s.study_courses(uid) if tab in ("cards", "practice", "writing") else []
            ),
            builtin=BUILTIN,
            scales=SCALES,
        )

        if tab == "practice":
            ctx["courses"] = [c for c in ctx["courses"] if c["has_quiz"]]

        def go(page=tab, **args):
            return redirect(url_for("study_tab", tab=page, **args), 303)

        if tab == "cards":
            if post:
                handlers = {
                    "new": s.new_deck,
                    "card": s.add_card,
                    "rate": s.rate_card,
                    "dictionary": s.dictionary_card,
                }
                if action not in handlers:
                    raise Invalid()
                return go(deck=handlers[action](uid, data))
            ctx.update(
                s.deck_cards(
                    uid,
                    request.args.get("deck", "academic"),
                    request.args.get("word", "")[:100],
                )
            )
        elif tab == "notes":
            if post:
                try:
                    nid = s.save_note(uid, data)
                except NoteConflict:
                    # The form below intentionally has no note ID. Saving it
                    # creates a separate copy, even after another edit.
                    ctx.update(s.notebook(uid, data["id"]))
                    ctx["newer"] = ctx["note"]
                    ctx["note"] = dict(title=data["title"], body=data["body"])
                    return render_template("study/notes.html", **ctx), 400
                if action == "quick":
                    from study_store import summarize
                    from db import key
                    deck = s.new_deck(uid, dict(title=data["title"][:68]+" · "+key()[:6]),
                                      summarize(data["body"]))
                    return go("practice", attempt=s.start_deck(uid, deck))
                return go("writing" if action == "write" else "notes", note=nid)
            ctx.update(s.notebook(uid, request.args.get("note")))
        elif tab == "writing":
            if post:
                if action == "save_draft":
                    return go(draft=s.writing(uid,data))
                if action not in ("generate", "summary", "compare"):
                    raise Invalid()
                result = s.writing(uid, data)
                if action == "generate":
                    return go("cards", deck=result)
                ctx.update(result)
            ctx.update(s.notebook(uid, request.args.get("note")))
            if not post and request.args.get("draft"):
                ctx["saved"] = s.saved_writing(uid, request.args["draft"])
        elif tab == "practice":
            if post:
                if action == "deck":
                    return go(attempt=s.start_deck(uid, data.get("deck",""), data.get("lesson",""),
                                                   batch=data.get("batch")))
                if action == "question":
                    s.add_question(uid, data)
                    return go()
                if action == "start":
                    return go(attempt=s.start_attempt(uid, data))
                if action == "retry_missed":
                    return go(attempt=s.retry_missed(uid, data.get("id")))
                if action == "finish":
                    return go(attempt=s.attempt(uid, data.get("id"), data, reuse_finished=True))
                raise Invalid()
            aid = request.args.get("attempt")
            ctx.update(
                topics=s.topics(uid) if not aid else [],
                unfinished=s.open_practice(uid) if not aid else [],
                attempt=s.attempt(uid, aid) if aid else None
            )
        else:
            ctx.update(s.grade_overview(uid))
            tid = data.get("term") if post else request.args.get("term")
            term = next((r for r in ctx["history"] if r["id"] == tid), None)
            if tid and not term and not post:
                raise Missing()
            if term:
                ctx.update(edit=term, rows=term["rows"], plan=term)
            if post:
                if action not in ("save", "calculate", "update", "delete", "cumulative"):
                    raise Invalid()
                try:
                    if action == "cumulative":
                        scale = data.get("group")
                        if scale not in ctx["totals"]:
                            raise Invalid()
                        group = ctx["totals"][scale]
                        ctx["forecast"] = grade_target(scale, group["credits"], group["points"],
                                                       data.get("aim"), data.get("future"))
                    else:
                        if tid and action == "calculate" and (not term or data.get("version") != term["version"]):
                            raise SemesterConflict()
                        ctx.update(s.grades(uid, data))
                        if action != "calculate":
                            return redirect("/study/gpa#history", 303)
                except Invalid as exc:
                    stale = isinstance(exc, SemesterConflict)
                    ctx.update(stale=stale, invalid=True, plan=None)
                    if stale:
                        ctx.pop("edit", None)
                    if action not in ("cumulative", "delete"):
                        ctx["rows"] = list(zip(*(data.getlist(k)[:60] for k in ("subject","grade","credits"))))
                    return render_template("study/gpa.html", **ctx), 409 if stale else 400
        return render_template("study/" + tab + ".html", **ctx)
