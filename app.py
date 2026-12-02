import io
import os
import re
import urllib.request as urlreq
from flask import Flask, render_template, request, send_file, redirect, url_for
from utils.excel_processor import process_excel
from utils.pdf_generator import generate_pdf
from utils.counters import next_report_number
from utils.db import (upsert_report, get_all_reports, get_dashboard_stats, get_report_file,
                      get_report, get_report_image, get_report_excel, delete_report,
                      get_admin_emails, add_admin_email, remove_admin_email)
from utils.sharepoint_storage import save_report_to_sharepoint, delete_report_from_sharepoint
import devmode

# Reference thrusters offered on the form -> (label printed on the report,
# propellant). Keep in sync with the <select> in index.html. "OTHER" is for
# any engine without a reference entry. Published nominals for the listed
# engines are in the README.
_THRUSTERS = {
    "R-4D-11":  ("R-4D-11 (490 N)", "MMH/NTO"),
    "AJ10-190": ("AJ10-190 OMS", "MMH/NTO"),
    "OTHER":    ("Other / custom", "-"),
}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024  # 50 MB

# Developer mode: a side pane that shows the app's own code and a diagram of
# how it fits together (see devmode/). It serves source files only.
devmode.init_app(app)

# Built-in admin UPNs, taken from the comma-separated ADMIN_USERS environment
# variable (e.g. "admin@example.com,lead@example.com"); these cannot be removed
# from the manage page. Further admins are stored in the DB. Comparison is
# case-insensitive since Azure AD may vary the casing of the principal name.
_ADMIN_USERS = {u.strip().lower() for u in os.environ.get("ADMIN_USERS", "").split(",") if u.strip()}


def _current_upn():
    return request.headers.get("X-MS-CLIENT-PRINCIPAL-NAME", "")


def _is_admin():
    upn = _current_upn().strip().lower()
    if not upn:
        return False
    if upn in _ADMIN_USERS:
        return True
    try:
        return upn in get_admin_emails()
    except Exception:
        return False


@app.context_processor
def inject_user():
    upn = _current_upn()
    return {"current_user": upn, "is_admin": _is_admin()}


@app.route("/manage")
def manage():
    if not _is_admin():
        return "Forbidden", 403
    db_admins = get_admin_emails()
    admins = sorted(_ADMIN_USERS | db_admins)
    return render_template("manage.html", admins=admins, builtin=_ADMIN_USERS,
                           error=request.args.get("error"))


@app.route("/manage/admins/add", methods=["POST"])
def manage_add_admin():
    if not _is_admin():
        return "Forbidden", 403
    email = request.form.get("email", "").strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return redirect(url_for("manage", error="Enter a valid email address."))
    add_admin_email(email)
    return redirect(url_for("manage"))


@app.route("/manage/admins/remove", methods=["POST"])
def manage_remove_admin():
    if not _is_admin():
        return "Forbidden", 403
    email = request.form.get("email", "").strip().lower()
    if email in _ADMIN_USERS:
        return redirect(url_for("manage", error="Built-in admins cannot be removed."))
    if email == _current_upn().strip().lower():
        return redirect(url_for("manage", error="You cannot remove your own admin role."))
    remove_admin_email(email)
    return redirect(url_for("manage"))


@app.route("/user-photo")
def user_photo():
    token = request.headers.get("X-MS-TOKEN-AAD-ACCESS-TOKEN")
    if not token:
        return "", 404
    try:
        req = urlreq.Request(
            "https://graph.microsoft.com/v1.0/me/photo/$value",
            headers={"Authorization": f"Bearer {token}"},
        )
        with urlreq.urlopen(req) as resp:
            return resp.read(), 200, {"Content-Type": resp.headers.get("Content-Type", "image/jpeg")}
    except Exception:
        return "", 404


@app.route("/")
def home():
    reports = get_all_reports()
    stats = get_dashboard_stats()
    return render_template("home.html", reports=reports, stats=stats)


def _is_reopened(draft):
    """A draft that already holds a report number was reopened from a finalized
    report. It keeps its number and location."""
    return bool(draft and draft.get("status") == "draft" and draft.get("report_number"))


def _form_echo(draft):
    """Rebuild an index.html-friendly dict from the submitted form (used to
    repopulate the create form when a Finalize attempt fails validation)."""
    d = {
        "id":                 (draft or {}).get("id"),
        "customer":           request.form.get("customer", ""),
        "location":           (draft or {}).get("location") if _is_reopened(draft) else request.form.get("location", "WSTF"),
        "report_number":      (draft or {}).get("report_number"),
        "thruster":           request.form.get("thruster", ""),
        "serial_number":      request.form.get("serial_number", ""),
        "model_number":       request.form.get("model_number", ""),
        "part_number":        request.form.get("part_number", ""),
        "test_conductor": request.form.get("test_conductor", ""),
        "test_request":                request.form.get("test_request", ""),
        "pre_stab_row":       request.form.get("pre_stab_row", "0"),
        "post_stab_row":      request.form.get("post_stab_row", "0"),
        "ref_a_stab_row":  request.form.get("ref_a_stab_row", "0"),
        "ref_b_stab_row": request.form.get("ref_b_stab_row", "0"),
        "pre_result":         request.form.get("pre_result", "green"),
        "post_result":        request.form.get("post_result", "green"),
        "status":             (draft or {}).get("status") or ("draft" if request.form.get("draft_id") else None),
    }
    for k in ("has_pre", "has_post", "has_before", "has_after", "has_ref_a", "has_ref_b"):
        d[k] = bool(draft and draft.get(k))
    for k in ("pre_name", "post_name", "ref_a_name", "ref_b_name"):
        d[k] = draft.get(k) if draft else None
    return d


@app.route("/create", methods=["GET", "POST"])
def create():
    if request.method == "GET":
        draft_id = request.args.get("draft_id", type=int)
        view_only = request.args.get("view", type=int) == 1
        admin_edit = request.args.get("edit", type=int) == 1
        report = get_report(draft_id) if draft_id else None
        if draft_id and not report:
            return redirect(url_for("home"))
        if draft_id and view_only and report.get("status") != "final":
            return redirect(url_for("home"))
        # Finalized reports can be edited (and the PDF regenerated) by admins only.
        if draft_id and admin_edit:
            if not _is_admin() or report.get("status") != "final":
                return redirect(url_for("home"))
            return render_template("index.html", report=report, admin_edit=True)
        # Only unfinalized drafts can be reopened for full editing.
        if draft_id and not view_only and report.get("status") != "draft":
            return redirect(url_for("home"))
        return render_template("index.html", report=report, view_only=view_only)

    # ---- POST: either "draft" (Save Draft) or "finalize" (Finalize) ----
    action = request.form.get("action", "finalize")
    draft_id = request.form.get("draft_id", type=int)
    draft = get_report(draft_id, with_blobs=True) if draft_id else None
    editing_final = bool(draft and draft.get("status") == "final")
    if draft_id and (not draft or (draft.get("status") != "draft" and not (editing_final and _is_admin()))):
        return redirect(url_for("home"))
    if editing_final:
        action = "finalize"   # a finalized report can never revert to draft

    def fail(msg):
        return render_template("index.html", report=_form_echo(draft), error=msg, admin_edit=editing_final)

    # A reopened draft keeps its report number, so its location is locked to match the prefix.
    location = draft["location"] if _is_reopened(draft) else request.form.get("location", "WSTF")
    thruster = request.form.get("thruster", "")
    try:
        pre_start_row  = max(0, int(request.form.get("pre_stab_row",  0) or 0))
        post_start_row = max(0, int(request.form.get("post_stab_row", 0) or 0))
    except ValueError:
        pre_start_row = post_start_row = 0
    try:
        ref_a_start_row  = max(0, int(request.form.get("ref_a_stab_row",  0) or 0))
        ref_b_start_row = max(0, int(request.form.get("ref_b_stab_row", 0) or 0))
    except ValueError:
        ref_a_start_row = ref_b_start_row = 0

    # Uploaded files may be absent (new fields left blank, or a draft re-saved
    # without re-selecting files). Read bytes only for those actually provided.
    pre_file    = request.files.get("pre_excel")
    post_file   = request.files.get("post_excel")
    ref_a_file  = request.files.get("ref_a_excel")
    ref_b_file = request.files.get("ref_b_excel")
    before_image   = request.files.get("before_image")
    after_image    = request.files.get("after_image")
    pre_bytes    = pre_file.read()  if pre_file  and pre_file.filename  else None
    post_bytes   = post_file.read() if post_file and post_file.filename else None
    ref_a_bytes  = ref_a_file.read()  if ref_a_file  and ref_a_file.filename  else None
    ref_b_bytes = ref_b_file.read() if ref_b_file and ref_b_file.filename else None
    before_bytes = before_image.read()   if before_image   and before_image.filename   else None
    after_bytes  = after_image.read()    if after_image    and after_image.filename    else None

    values = {
        "customer":           request.form.get("customer", "").strip(),
        "location":           location,
        "thruster":           thruster,
        "serial_number":      request.form.get("serial_number", "").strip(),
        "model_number":       request.form.get("model_number", "").strip(),
        "part_number":        request.form.get("part_number", "").strip(),
        "test_conductor": request.form.get("test_conductor", "").strip(),
        "test_request":                request.form.get("test_request", "").strip(),
        "pre_stab_row":       pre_start_row,
        "post_stab_row":      post_start_row,
        "ref_a_stab_row":  ref_a_start_row,
        "ref_b_stab_row": ref_b_start_row,
        "pre_result":         request.form.get("pre_result", "green"),
        "post_result":        request.form.get("post_result", "green"),
    }
    blobs = {}
    if pre_bytes is not None:
        blobs["pre_data"] = pre_bytes
        values["pre_ext"] = os.path.splitext(pre_file.filename)[1] or ".xlsx"
        values["pre_name"] = pre_file.filename
    if post_bytes is not None:
        blobs["post_data"] = post_bytes
        values["post_ext"] = os.path.splitext(post_file.filename)[1] or ".xlsx"
        values["post_name"] = post_file.filename
    if ref_a_bytes is not None:
        blobs["ref_a_data"] = ref_a_bytes
        values["ref_a_ext"] = os.path.splitext(ref_a_file.filename)[1] or ".xlsx"
        values["ref_a_name"] = ref_a_file.filename
    if ref_b_bytes is not None:
        blobs["ref_b_data"] = ref_b_bytes
        values["ref_b_ext"] = os.path.splitext(ref_b_file.filename)[1] or ".xlsx"
        values["ref_b_name"] = ref_b_file.filename
    if before_bytes is not None:
        blobs["before_data"] = before_bytes
        values["before_ext"] = os.path.splitext(before_image.filename)[1] or ""
    if after_bytes is not None:
        blobs["after_data"] = after_bytes
        values["after_ext"] = os.path.splitext(after_image.filename)[1] or ""

    # ------------------------- Save Draft -------------------------
    if action == "draft":
        values["status"] = "draft"
        if draft_id is None:
            values["report_number"] = ""   # NOT NULL columns; drafts have no number yet
            values["filename"] = ""
        upsert_report(values, blobs, report_id=draft_id)
        return redirect(url_for("home", draft="1"))

    # ------------------------- Finalize -------------------------
    required_fields = {
        "test_conductor": "Test Conductor",
        "customer": "Program / Customer",
        "model_number": "Model Number",
        "part_number": "Part Number",
        "serial_number": "Serial Number",
    }
    missing = [label for k, label in required_fields.items() if not values.get(k)]
    if missing:
        return fail(f"Please fill in all required fields: {', '.join(missing)}.")

    # Excel/images: use what was just uploaded, else what the draft already stored.
    eff_pre  = pre_bytes  if pre_bytes  is not None else (bytes(draft["pre_data"])  if draft and draft.get("pre_data")  else None)
    eff_post = post_bytes if post_bytes is not None else (bytes(draft["post_data"]) if draft and draft.get("post_data") else None)
    if not eff_pre:
        return fail("Please select a First Ignition data file (.xlsx).")
    if not eff_post:
        return fail("Please select a Re-ignition data file (.xlsx).")

    try:
        pre_averages  = process_excel(io.BytesIO(eff_pre),  pre_start_row)
        post_averages = process_excel(io.BytesIO(eff_post), post_start_row)
    except Exception as e:
        return fail(f"Could not read data file: {e}")

    eff_before = before_bytes if before_bytes is not None else (bytes(draft["before_data"]) if draft and draft.get("before_data") else None)
    eff_after  = after_bytes  if after_bytes  is not None else (bytes(draft["after_data"])  if draft and draft.get("after_data")  else None)
    eff_ref_a  = ref_a_bytes  if ref_a_bytes  is not None else (bytes(draft["ref_a_data"])  if draft and draft.get("ref_a_data")  else None)
    eff_ref_b = ref_b_bytes if ref_b_bytes is not None else (bytes(draft["ref_b_data"]) if draft and draft.get("ref_b_data") else None)

    if editing_final or _is_reopened(draft):
        report_number, filename = draft["report_number"], draft["filename"]
    else:
        report_number = next_report_number(location)
        filename = f"{report_number}.pdf"

    form_data = {
        "report_number":      report_number,
        "model_number":       values["model_number"],
        "customer":           values["customer"],
        "test_request":                values["test_request"],
        "serial_number":      values["serial_number"],
        "test_conductor": values["test_conductor"],
        "part_number":        values["part_number"],
        "thruster":           thruster,
        "thruster_label":     _THRUSTERS.get(thruster, ("", ""))[0],
        "propellant":         _THRUSTERS.get(thruster, ("", ""))[1],
        "pre_result":         values["pre_result"],
        "post_result":        values["post_result"],
        **{f"pre_{k}": v for k, v in pre_averages.items()},
        **{f"post_{k}": v for k, v in post_averages.items()},
    }
    try:
        pdf_bytes = generate_pdf(
            form_data,
            io.BytesIO(eff_before) if eff_before else None,
            io.BytesIO(eff_after) if eff_after else None,
        )
    except Exception as e:
        return fail(f"PDF generation failed: {e}")

    values.update({
        "status": "final",
        "report_number": report_number,
        "filename": filename,
        "result": values["post_result"],
    })
    blobs["pdf_data"] = pdf_bytes
    upsert_report(values, blobs, report_id=draft_id)

    pre_ext  = values.get("pre_ext")  or (draft.get("pre_ext")  if draft else None) or ".xlsx"
    post_ext = values.get("post_ext") or (draft.get("post_ext") if draft else None) or ".xlsx"
    sharepoint_files = [
        (filename, pdf_bytes),
        (f"{report_number}_pre{pre_ext}", eff_pre),
        (f"{report_number}_post{post_ext}", eff_post),
    ]
    if eff_before:
        before_ext = values.get("before_ext") or (draft.get("before_ext") if draft else None) or ""
        sharepoint_files.append((f"{report_number}_before{before_ext}", eff_before))
    if eff_after:
        after_ext = values.get("after_ext") or (draft.get("after_ext") if draft else None) or ""
        sharepoint_files.append((f"{report_number}_after{after_ext}", eff_after))
    if eff_ref_a:
        ref_a_ext = values.get("ref_a_ext") or (draft.get("ref_a_ext") if draft else None) or ".xlsx"
        sharepoint_files.append((f"{report_number}_ref_a{ref_a_ext}", eff_ref_a))
    if eff_ref_b:
        ref_b_ext = values.get("ref_b_ext") or (draft.get("ref_b_ext") if draft else None) or ".xlsx"
        sharepoint_files.append((f"{report_number}_ref_b{ref_b_ext}", eff_ref_b))

    ok, info = save_report_to_sharepoint(sharepoint_files, location, report_number)
    if ok and editing_final and draft.get("location") != location:
        # Location changed: the report number stays, so move its SharePoint folder.
        del_ok, del_info = delete_report_from_sharepoint(draft.get("location"), report_number)
        if not del_ok:
            ok, info = False, f"the old {draft.get('location')} folder could not be removed: {del_info}"
    if ok:
        return redirect(url_for("home", new=filename))
    return redirect(url_for(
        "home", new=filename,
        warning=f"Report saved, but the SharePoint copy could not be uploaded: {info}",
    ))


def _excel_snapshots(fileobj):
    """Build the chart/table snapshot list (chunks of 30 rows, each with detail)
    from an readings Excel file object. Raises on unreadable input."""
    import pandas as pd
    df = pd.read_excel(fileobj, engine="openpyxl")

    def row_dict(idx, row):
        ts = row.iloc[0]
        try:
            time_str = pd.Timestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            time_str = str(ts)
        return {
            "time":      time_str,
            "row_index": idx,
            "thrust": round(float(row.iloc[3]), 2),
            "pc":     round(float(row.iloc[4]), 2),
            "mdot":   round(float(row.iloc[5]), 4),
        }

    snapshots = []
    for chunk_start in range(0, len(df), 30):
        chunk = df.iloc[chunk_start:chunk_start + 30]
        snapshot = row_dict(chunk_start, chunk.iloc[0])
        snapshot["detail"] = [
            row_dict(chunk_start + i, r)
            for i, (_, r) in enumerate(chunk.iterrows())
            if i > 0
        ]
        snapshots.append(snapshot)
    return snapshots


@app.route("/preview-excel", methods=["POST"])
def preview_excel():
    from flask import jsonify
    excel_file = request.files.get("excel_file")
    if not excel_file or excel_file.filename == "":
        return jsonify({"error": "No file provided"}), 400
    try:
        return jsonify({"snapshots": _excel_snapshots(excel_file)})
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/reports/<int:report_id>/data/<which>")
def report_data(report_id, which):
    """Return chart snapshots for a report's stored pre/post readings data, so a
    reopened draft can render its stabilization preview without re-uploading."""
    from flask import jsonify
    if which not in ("pre", "post", "ref_a", "ref_b"):
        return jsonify({"error": "Not found"}), 404
    data = get_report_excel(report_id, which)
    if not data:
        return jsonify({"error": "Not found"}), 404
    try:
        return jsonify({"snapshots": _excel_snapshots(io.BytesIO(data))})
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/reports/<int:report_id>/image/<which>")
def report_image(report_id, which):
    if which not in ("before", "after"):
        return "Not found", 404
    data = get_report_image(report_id, which)
    if not data:
        return "Not found", 404
    return send_file(io.BytesIO(data), mimetype="image/jpeg")


@app.route("/reports/<int:report_id>/reopen", methods=["POST"])
def reopen_report_route(report_id):
    """Admin-only: turn a finalized report back into a draft. The report number,
    filename and stored files are kept, so Finalize reuses the same number."""
    if not _is_admin():
        return "Forbidden", 403
    report = get_report(report_id)
    if not report or report.get("status") != "final":
        return redirect(url_for("home"))
    upsert_report({"status": "draft"}, report_id=report_id)
    return redirect(url_for("create", draft_id=report_id))


@app.route("/reports/<int:report_id>/delete", methods=["POST"])
def delete_report_route(report_id):
    """Hard-delete a draft report. Restricted to admin UPNs; finalized reports
    cannot be deleted through this route.
    """
    if not _is_admin():
        return "Forbidden", 403

    report = get_report(report_id)
    if not report:
        return redirect(url_for("home", deleted="1"))
    if report.get("status") != "draft":
        return "Forbidden", 403

    delete_report(report_id)
    return redirect(url_for("home", deleted="1"))


@app.route("/reports/<filename>")
def view_report(filename):
    data = get_report_file(filename)
    if not data:
        return "Report not found", 404
    return send_file(io.BytesIO(data), mimetype="application/pdf")


@app.route("/reports/<filename>/download")
def download_report(filename):
    data = get_report_file(filename)
    if not data:
        return "Report not found", 404
    return send_file(io.BytesIO(data), mimetype="application/pdf",
                     as_attachment=True, download_name=filename)


if __name__ == "__main__":
    app.run(debug=True)
