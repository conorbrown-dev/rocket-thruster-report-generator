"""Hand-written map of the pages for developer mode.

The Python, JavaScript and database shapes are found automatically by
analysis.py. Pages are different: a template is one long file, so this file
says where each visible piece of a page starts and ends in its template (by a
line of text that marks it), which element on the screen it is (a CSS
selector), and what it does, in plain words.

Marker rules (see analysis._template_ranges):
  start         text on the piece's first line (the first match in the file)
  start_offset  move the first line up (-1) or down (+1) from that match
  until         the piece ends just before the next line containing this text
  until_offset  move that end further up (-1) to leave out a shared line
  end           or: the piece ends on the first line containing this text
If a marker stops matching after an edit, the piece is simply left out.
"""

# page id -> template, the Flask endpoint that renders it, and a title
PAGES = {
    "home":   {"template": "home.html",   "endpoint": "home",   "title": "Home: dashboard and report list"},
    "create": {"template": "index.html",  "endpoint": "create", "title": "Create / view a report"},
    "manage": {"template": "manage.html", "endpoint": "manage", "title": "Manage admins"},
}

# The first piece of each page is its "frame" (head + header): routes that
# render the page point their arrow at it.
PIECES = {
    "home": [
        {"id": "frame", "title": "Page frame and header", "start": "<!DOCTYPE html>",
         "until": '<div class="container-wide">', "selector": "header",
         "explain": "The top of every page: the <head> (title, fonts, stylesheet) and the header bar with the logo. "
                    "Jinja fills in {{ ... }} parts on the server before the browser ever sees the HTML."},
        {"id": "total", "title": "Total Reports card", "start": "Total Reports</div>", "start_offset": -1,
         "until": "Result Breakdown", "until_offset": -1, "selector": ".dashboard .dash-card:nth-child(1)",
         "explain": "Shows how many finished reports exist, per test site. The numbers come from stats, "
                    "which the home() route got from get_dashboard_stats()."},
        {"id": "results", "title": "Result Breakdown card", "start": "Result Breakdown", "start_offset": -1,
         "until": "Recent Activity</div>", "until_offset": -1, "selector": ".dashboard .dash-card:nth-child(2)",
         "explain": "Counts reports by result color (green, yellow, red). Clicking a row filters the table below, "
                    "using the page script."},
        {"id": "recent", "title": "Recent Activity card", "start": "Recent Activity</div>", "start_offset": -1,
         "until": '<div class="home-toolbar">', "selector": ".dashboard .dash-card:nth-child(3)",
         "explain": "The five newest reports. A Jinja {% for %} loop writes one row per report."},
        {"id": "toolbar", "title": "Report count and Create button", "start": '<div class="home-toolbar">',
         "until": "{% if reports %}", "selector": ".home-toolbar",
         "explain": "The + Create Report button is a plain link. url_for('create') asks Flask for the address of the "
                    "create() route, so the link never has to be typed by hand."},
        {"id": "filters", "title": "Search and filter bar", "start": '<div class="filter-bar">',
         "until": '<hr class="mobile-divider">', "selector": ".filter-bar",
         "explain": "Search box and dropdowns. They don't talk to the server at all: the page script hides and shows "
                    "table rows right in the browser."},
        {"id": "table", "title": "Reports table", "start": '<div class="report-table-wrap">',
         "until": '<div class="pagination-bar">', "selector": ".report-table-wrap",
         "explain": "One row per report from get_all_reports(). Each row's buttons link to routes: View, Download, "
                    "and for admins Edit, Revert and Delete (those are small forms that POST)."},
        {"id": "paging", "title": "Page buttons", "start": '<div class="pagination-bar">',
         "until": "{% else %}", "selector": ".pagination-bar",
         "explain": "The page number buttons are drawn by the page script; only the empty box is in the HTML."},
        {"id": "empty", "title": "No reports yet message", "start": '<div class="empty-state">',
         "until": "<script>", "selector": ".empty-state",
         "explain": "Shown instead of the table when the database has no reports."},
        {"id": "script", "title": "Filters, paging and banners script", "layer": "browser",
         "start": "<script>", "until": "<script src=\"{{ url_for('static'", "selector": ".filter-bar",
         "explain": "JavaScript that runs in the browser after the page loads: filtering, paging, remembering filters "
                    "in localStorage, and showing banners from the address bar (?warning=, ?new=).",
         "edges": [("py:app.py:download_report", "requests")]},
        {"id": "scripts", "title": "Shared script tags", "start": "<script src=\"{{ url_for('static'", "end": "</html>",
         "selector": None, "explain": "Loads JavaScript files from the static folder that several pages share."},
    ],
    "create": [
        {"id": "frame", "title": "Page frame and header", "start": "<!DOCTYPE html>",
         "until": '<div class="container">', "selector": "header",
         "explain": "The <head> loads Chart.js (a charting library) from a CDN and sets its dark colors, then the "
                    "header bar. The same template is used to create, edit and view a report."},
        {"id": "form", "title": "The form tag and status banners", "start": '<div class="container">',
         "until": 'section-title">Test Details', "selector": "#report-form",
         "explain": "<form method=\"POST\" action=create>: when a submit button is pressed, the browser sends every "
                    "field to the create() route. data-* attributes pass facts (like the report id) to the scripts."},
        {"id": "details", "title": "Test Details fields", "start": 'section-title">Test Details',
         "until": 'section-title">Test Article', "selector": '.grid-2:has(#location)',
         "explain": "Plain inputs. Each has a name=\"...\"; that name is the key the server reads with "
                    "request.form.get(\"...\")."},
        {"id": "article", "title": "Test Article fields", "start": 'section-title">Test Article',
         "until": 'section-title">Thruster Configuration', "selector": '.grid-2:has(#model_number)',
         "explain": "Model, part and serial number. The server refuses to finalize if any of these is empty."},
        {"id": "thruster", "title": "Thruster choice and hidden fields", "start": 'section-title">Thruster Configuration',
         "until": 'section-title">Reference Burns', "selector": '.grid-2:has(#thruster)',
         "explain": "The dropdown's value (like R-4D-11) is looked up in _THRUSTERS in app.py. The hidden inputs "
                    "carry the steady-state row the user picks in the preview window."},
        {"id": "refs", "title": "Reference burn uploads", "start": 'section-title">Reference Burns',
         "until": 'section-title">Burn Telemetry', "selector": '.grid-2:has(#ref_a_excel)',
         "explain": "Optional extra spreadsheets. Their Review buttons open the preview window."},
        {"id": "telemetry", "title": "Burn telemetry uploads and results", "start": 'section-title">Burn Telemetry',
         "until": 'section-title">Hardware Photos', "selector": '.grid-2:has(#pre_excel)',
         "explain": "The two spreadsheets the report is built from: first ignition and re-ignition, plus the "
                    "green/yellow/red result for each."},
        {"id": "photos", "title": "Hardware photos", "start": 'section-title">Hardware Photos',
         "until": '<div id="image-error"', "selector": '.grid-2:has(.image-input-group)',
         "explain": "Upload a photo or take one with the webcam. camera.js does the webcam part in the browser."},
        {"id": "submit", "title": "Save Draft and Finalize buttons", "start": '<div id="image-error"',
         "until": "{% if r.status == 'final' %}", "selector": ".submit-row:not(.report-actions)",
         "explain": "Two submit buttons with name=\"action\": value draft or finalize. create() reads that value to "
                    "decide what to do.",
         "edges": [("py:app.py:create", "submits to")]},
        {"id": "pdfbtns", "title": "View and Download PDF links", "start": "{% if r.status == 'final' %}",
         "until": "</form>", "selector": ".report-actions",
         "explain": "Only shown for a finished report. Both links go to routes that send the stored PDF."},
        {"id": "viewonly", "title": "Read-only mode script", "layer": "browser",
         "start": "// Read-only mode for viewing", "start_offset": -1, "until": '<div id="preview-modal"',
         "selector": "#report-form",
         "explain": "When a finished report is opened to view, this locks every input in the browser."},
        {"id": "modal", "title": "Telemetry preview window", "start": '<div id="preview-modal"',
         "until": "// Chart.js vertical line plugin", "until_offset": -1, "selector": "#preview-modal",
         "explain": "A pop-up (hidden until Review is pressed) with a chart and a table of the spreadsheet rows."},
        {"id": "preview", "title": "Spreadsheet preview and chart script", "layer": "browser",
         "start": "// Chart.js vertical line plugin", "start_offset": -1, "until": "// Form state persistence",
         "until_offset": -1, "selector": ".btn-preview",
         "explain": "When a file is chosen, this sends it to the server with fetch() (no page reload), gets rows back "
                    "as JSON, and draws the chart. Clicking a row sets the steady-state point."},
        {"id": "autosave", "title": "Form autosave script", "layer": "browser",
         "start": "// Form state persistence", "start_offset": -1, "until": "<script src=\"{{ url_for('static'",
         "selector": "#report-form",
         "explain": "Saves typed values in the browser's localStorage so they survive a refresh."},
        {"id": "scripts", "title": "Shared script tags", "start": "<script src=\"{{ url_for('static'", "end": "</html>",
         "selector": None, "explain": "Loads camera.js and tooltips.js from the static folder."},
    ],
    "manage": [
        {"id": "frame", "title": "Page frame and header", "start": "<!DOCTYPE html>",
         "until": '<div class="container">', "selector": "header",
         "explain": "Same head and header as the other pages, with a link back to all reports."},
        {"id": "add", "title": "Add admin form", "start": '<div class="container">',
         "until": '<ul class="manage-list">', "selector": ".manage-add",
         "explain": "Posts an email address to manage_add_admin()."},
        {"id": "list", "title": "Admin list", "start": '<ul class="manage-list">', "end": "</ul>",
         "selector": ".manage-list",
         "explain": "One row per admin. Built-in admins come from the ADMIN_USERS setting and can't be removed."},
    ],
}

# Plain-language notes for shapes found automatically. Keys are node ids.
EXPLAIN = {
    # Routes
    "py:app.py:home": "Runs when someone opens / (the home page). Asks the database for all reports and the "
                      "dashboard numbers, then hands them to home.html to turn into HTML.",
    "py:app.py:create": "The busiest route. GET shows the form (empty, a draft, or a finished report). POST saves a "
                        "draft, or finalizes: checks fields, averages the spreadsheets, builds the PDF, saves it, "
                        "and tries a SharePoint copy.",
    "py:app.py:manage": "The admin page. Returns 403 Forbidden unless _is_admin() says yes.",
    "py:app.py:manage_add_admin": "Receives the Add admin form, checks the email looks valid, saves it.",
    "py:app.py:manage_remove_admin": "Receives a Remove button, deletes that admin (not built-in ones, not yourself).",
    "py:app.py:user_photo": "Fetches the signed-in user's photo from Microsoft. Only works behind Azure sign-in.",
    "py:app.py:preview_excel": "Called by fetch() from the browser, not by a page load. Reads an uploaded "
                               "spreadsheet and answers with JSON rows for the preview chart.",
    "py:app.py:report_data": "Like preview_excel, but for a spreadsheet already saved in the database.",
    "py:app.py:report_image": "Sends a saved before/after photo as an image.",
    "py:app.py:reopen_report_route": "Admin only: turns a finished report back into a draft.",
    "py:app.py:delete_report_route": "Admin only: deletes a draft.",
    "py:app.py:view_report": "Sends the stored PDF so the browser shows it.",
    "py:app.py:download_report": "Sends the stored PDF as a download (as_attachment=True).",
    # App helpers
    "py:app.py:_current_upn": "Reads who is signed in from a request header that Azure adds. Empty when there is no sign-in.",
    "py:app.py:_is_admin": "True when the signed-in email is in ADMIN_USERS or the admin_users table.",
    "py:app.py:inject_user": "A context processor: Flask runs it before every template, so every page can use "
                             "current_user and is_admin.",
    "py:app.py:_is_reopened": "A draft that already has a report number was a finished report that got reopened.",
    "py:app.py:_form_echo": "If Finalize fails, this rebuilds what was typed so the form comes back filled in.",
    "py:app.py:_excel_snapshots": "Reads a spreadsheet with pandas and groups rows by 30 for the preview table.",
    # Data layer
    "py:utils/db.py:_pg": "Opens a connection to Postgres (used when DATABASE_URL is set).",
    "py:utils/db.py:_sqlite": "Opens the local SQLite file reports.db (used when there is no DATABASE_URL).",
    "py:utils/db.py:init_db": "Creates the reports table if it isn't there yet, and adds any newer columns.",
    "py:utils/db.py:upsert_report": "Insert a new report, or update one by id. Every value is passed as a "
                                    "parameter (%s or ?), never pasted into the SQL, which blocks SQL injection.",
    "py:utils/db.py:get_report": "Loads one report as a dictionary.",
    "py:utils/db.py:get_all_reports": "Loads every report, newest first, for the home table.",
    "py:utils/db.py:get_dashboard_stats": "Runs the COUNT(*) and GROUP BY queries behind the dashboard cards.",
    "py:utils/db.py:get_report_file": "Loads a finished report's PDF bytes by filename.",
    "py:utils/db.py:get_admin_emails": "Loads the admin emails stored in the database.",
    "py:utils/counters.py:_init_db": "Creates the counters table and its first numbers (W-10000, S-10000, M-10000).",
    "py:utils/counters.py:next_report_number": "Hands out the next report number for a site and adds one to the "
                                               "counter, locking the row so two people can't get the same number.",
    # Logic
    "py:utils/excel_processor.py:process_excel": "Opens the spreadsheet with pandas, averages thrust, pressure and "
                                                 "fuel flow from the steady-state row on, then works out Isp and "
                                                 "jet power.",
    "py:utils/pdf_generator.py:generate_pdf": "Opens the blank PDF template with PyMuPDF and writes the numbers, "
                                              "colors and photos onto it at fixed positions.",
    "py:utils/sharepoint_storage.py:save_report_to_sharepoint": "Uploads the PDF and files to SharePoint. If it "
                                                                "isn't set up, it returns a reason instead of "
                                                                "crashing, so the report still saves.",
    # Browser files and macros
    "js:static/camera.js": "Webcam capture for the photo fields, using the browser's getUserMedia().",
    "js:static/tooltips.js": "Keeps the ? help bubbles inside the window.",
    "tpl:_tips.html": "A Jinja macro: tip('thrust') writes a ? bubble with the help text from the GLOSSARY.",
}

TABLE_EXPLAIN = {
    "reports": "Every report, draft or final. The PDF, spreadsheets and photos are stored right in the row as "
               "bytes (BYTEA in Postgres, BLOB in SQLite).",
    "counters": "One row per test site holding the next report number to hand out.",
    "admin_users": "Extra admin emails added on the Manage page.",
}

# Things outside this app. `detect` = text in a function's code that means it
# uses this. Only names appear here, never values.
EXTERNALS = [
    {"id": "ext:graph", "name": "graph", "title": "Microsoft Graph / SharePoint",
     "lang": "plaintext", "detect": ["{GRAPH}", "graph.microsoft.com"], "verb": "calls",
     "code": "https://graph.microsoft.com/v1.0\n\nMicrosoft's web API. The app sends HTTPS requests\n"
             "to upload files to a SharePoint document library\nand to read the signed-in user's photo.",
     "explain": "A web service outside this app, reached over the internet."},
    {"id": "ext:pdf_template", "name": "pdf_template", "title": "Blank PDF template file",
     "file": "pdf_template/Thruster_Report_BLANK.pdf", "lang": "plaintext", "detect": ["TEMPLATE_PATH"],
     "verb": "reads",
     "code": "pdf_template/Thruster_Report_BLANK.pdf\n\nA PDF with empty boxes. generate_pdf() opens it\n"
             "and writes the numbers into the boxes.",
     "explain": "A file in the repo, read from disk every time a PDF is built."},
    {"id": "ext:env", "name": "env", "title": "Settings (environment variables)",
     "lang": "plaintext", "detect": ["os.environ"], "verb": "reads",
     "code": "Values the hosting service passes in at start-up,\nlike DATABASE_URL and ADMIN_USERS.\n\n"
             "They live outside the code so secrets never go in Git.\n(Developer mode never shows their values.)",
     "explain": "Configuration that lives on the server, not in the code."},
]
