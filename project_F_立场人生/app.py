"""《立场人生》Web 入口。

一个页面，按会话状态依次呈现五个步骤：
选题投票 → 换位处置 → 处置结果 → 自己先写一句 → 复盘与改票。

页面只做渲染；所有规则与文案来自 engine.py 和 cases/club_report.json。
"""

from __future__ import annotations

import os
from pathlib import Path

from flask import Flask, flash, redirect, render_template, request, session, url_for

import engine

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_CASE = BASE_DIR / "cases" / "club_report.json"


def create_app(case_path=None):
    app = Flask(__name__)
    app.secret_key = os.environ.get("SECRET_KEY", "standpoint-dev-secret-change-me")
    case = engine.load_case(str(case_path or DEFAULT_CASE))
    app.config["CASE"] = case

    def current_state():
        game = session.get("game")
        if not isinstance(game, dict) or game.get("case_id") != case["id"]:
            game = engine.initial_state(case["id"])
            session["game"] = game
        return game

    def save_state(game):
        session["game"] = game
        session.modified = True

    def render_step():
        view = engine.build_view(case, current_state())
        return render_template(view["step"] + ".html", view=view)

    @app.get("/")
    def index():
        return render_step()

    @app.get("/healthz")
    def healthz():
        return {"ok": True, "case": case["id"]}

    @app.post("/vote")
    def vote():
        try:
            game = engine.apply_vote(
                case,
                current_state(),
                request.form.get("rule_id", ""),
                request.form.get("vote_note", ""),
            )
            save_state(game)
        except engine.StateError as error:
            flash(str(error))
        return redirect(url_for("index"), code=303)

    @app.post("/act")
    def act():
        try:
            game = engine.apply_action(
                case,
                current_state(),
                request.form.get("action_id", ""),
                request.form.get("act_note", ""),
            )
            save_state(game)
        except engine.StateError as error:
            flash(str(error))
        return redirect(url_for("index"), code=303)

    @app.post("/next")
    def next_step():
        try:
            save_state(engine.go_to_reflect(case, current_state()))
        except engine.StateError as error:
            flash(str(error))
        return redirect(url_for("index"), code=303)

    @app.post("/reflect")
    def reflect():
        try:
            game = engine.apply_reflection(case, current_state(), request.form.get("reflect_text", ""))
            save_state(game)
        except engine.StateError as error:
            flash(str(error))
        return redirect(url_for("index"), code=303)

    @app.post("/supplement")
    def supplement():
        try:
            game = engine.apply_supplement(case, current_state(), request.form.get("supplement_text", ""))
            save_state(game)
        except engine.StateError as error:
            flash(str(error))
        return redirect(url_for("index"), code=303)

    @app.post("/revise")
    def revise():
        try:
            game = engine.apply_revise(
                case,
                current_state(),
                request.form.get("choice", ""),
                request.form.get("condition_text", ""),
            )
            save_state(game)
        except engine.StateError as error:
            flash(str(error))
        return redirect(url_for("index"), code=303)

    @app.post("/variant")
    def variant():
        note = request.form.get("variant_note") if "variant_note" in request.form else None
        try:
            game = engine.apply_variant(
                case,
                current_state(),
                request.form.get("on", "0") == "1",
                note,
            )
            save_state(game)
        except engine.StateError as error:
            flash(str(error))
        return redirect(url_for("index"), code=303)

    @app.post("/replay")
    def replay():
        save_state(engine.reset_state(case))
        return redirect(url_for("index"), code=303)

    @app.errorhandler(engine.StateError)
    def handle_state_error(error):
        session.pop("game", None)
        flash(str(error))
        return redirect(url_for("index"), code=303)

    return app


app = create_app()


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "8000")),
        debug=os.environ.get("FLASK_DEBUG") == "1",
    )
