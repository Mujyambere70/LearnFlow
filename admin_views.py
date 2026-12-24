from flask import g, request, render_template, redirect, session, Response
from core_store import ROLES
from db import Invalid


def setup(app, s, require):
    @app.route("/admin", methods=["GET", "POST"])
    @require("admin")
    def admin():
        if request.method == "POST":
            s.manage(g.user, request.form, request.files)
            return redirect("/admin")
        return render_template(
            "admin/panel.html",
            roles=ROLES,
            **s.dashboard(request.args.get("table") or None),
        )

    @app.post("/admin/export/<table>")
    @require("admin")
    def export(table):
        return Response(
            s.dashboard(table, True, g.user["id"]),
            mimetype="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{table}.csv"'},
        )

    @app.post("/admin/backup")
    @require("admin")
    def backup():
        return Response(
            s.backup(g.user["id"]),
            mimetype="application/json",
            headers={"Content-Disposition": 'attachment; filename="learnflow.json"'},
        )

    @app.post("/admin/restore")
    @require("admin")
    def restore():
        if request.form.get("confirm") != "RESTORE" or not request.files.get("backup"):
            raise Invalid()
        s.restore(g.user["id"], request.files["backup"].read())
        session.clear()
        return redirect("/login")
