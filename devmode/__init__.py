"""Developer mode: a side pane that shows how this app is built.

Turn it on with the "Dev mode" button in the header (or open any page with
?dev=1). The pane has two tabs:

  Diagram  - every piece of the current page, the Python behind it, and the
             database tables at the end, with arrows for "this uses that".
  Code     - a classic IDE view: the repo's folders and files with syntax
             highlighting.

This blueprint only serves the app's own source files and a graph built from
them. It never shows environment variable values, secrets, .env files or any
rows from the database.
"""
import os

from flask import Blueprint, jsonify, render_template, request, url_for

from . import analysis

bp = Blueprint("devmode", __name__, url_prefix="/dev/api")

_IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico")


def _cached(resp):
    # Always ask the server again, so a new deploy shows up on the next reload.
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@bp.get("/tree")
def tree():
    """The folder structure for the Code tab."""
    return _cached(jsonify(analysis.file_tree()))


@bp.get("/file")
def file():
    """One source file's text. Only files listed in the tree can be opened."""
    path = request.args.get("path", "")
    try:
        info, text = analysis.read_source(path)
    except KeyError:
        return jsonify({"error": "That file isn't available in developer mode."}), 404
    out = {"path": info["path"], "size": info["size"], "lang": info["lang"]}
    if text is None:
        out["binary"] = True
        if info["path"].startswith("static/") and info["path"].lower().endswith(_IMAGE_TYPES):
            out["image"] = url_for("static", filename=info["path"][len("static/"):])
    else:
        out["text"] = text
    return _cached(jsonify(out))


@bp.get("/graph")
def graph():
    """Shapes and arrows for the Diagram tab."""
    return _cached(jsonify(analysis.build_graph()))


def window():
    """Developer mode on its own, for the "Pop out" button. It follows the
    app window that opened it, so it holds no data of its own."""
    return render_template("devmode_window.html")


def init_app(app):
    app.register_blueprint(bp)
    app.add_url_rule("/dev/window", "devmode_window", window)
