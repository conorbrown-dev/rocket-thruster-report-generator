import fitz
import io
import os
from datetime import date

# Blank template; regenerate it with scripts/build_assets.py. The coordinates
# below must match the layout drawn by that script.
TEMPLATE_PATH = os.path.join(os.path.dirname(__file__), "..", "pdf_template", "Thruster_Report_BLANK.pdf")

# Report number: built-in Helvetica Bold in the brand color.
_BRAND_BLUE = (0x1F / 255, 0x4E / 255, 0x79 / 255)  # #1F4E79

# Result option colors (R, G, B) in 0-1 scale
_GREEN = (0.0, 0.667, 0.0)
_YELLOW = (1.0, 0.835, 0.0)
_RED = (0.784, 0.0, 0.0)

RESULT_COLORS = {
    "green": _GREEN,
    "yellow": _YELLOW,
    "red": _RED,
}

# Checkbox rects for each result option
CHECKBOX_RECTS = {
    "green": fitz.Rect(50.3, 294.3, 68.3, 312.3),
    "yellow": fitz.Rect(233.3, 294.3, 251.3, 312.3),
    "red": fitz.Rect(416.3, 294.3, 434.3, 312.3),
}

# Table column x-boundaries.
# Columns: 0=BURN (pre-printed IGN 1 / RE-IGN) | 1=THRUSTER | 2=PROPELLANT |
#          3=THRUST (N) | 4=Pc (kPa) | 5=MDOT (kg/s) | 6=ISP (s) | 7=JET PWR (kW) | 8=Result
_COL_BOUNDS = [36.0, 78.5, 160.0, 215.0, 272.0, 329.0, 386.0, 436.0, 506.0, 576.0]
_RESULT_COL = 8

# Table row y-boundaries (first-ignition row, re-ignition row, change row)
_PRE_ROW_Y1  = 630.2
_PRE_ROW_Y2  = 652.6
_POST_ROW_Y1 = 652.6
_POST_ROW_Y2 = 675.0
_EFF_ROW_Y1  = 675.0
_EFF_ROW_Y2  = 697.4

_CIRCLE_RADIUS = 6.5


def _circle_rect(row_y1, row_y2):
    """Result circle centered in the Result column at the row's vertical center."""
    cx = (_COL_BOUNDS[_RESULT_COL] + _COL_BOUNDS[_RESULT_COL + 1]) / 2
    cy = (row_y1 + row_y2) / 2
    return fitz.Rect(cx - _CIRCLE_RADIUS, cy - _CIRCLE_RADIUS,
                     cx + _CIRCLE_RADIUS, cy + _CIRCLE_RADIUS)

# Image boxes (FIRST IGNITION left, RE-IGNITION right)
_BEFORE_BOX = fitz.Rect(44.0, 382.0, 294.0, 572.0)
_AFTER_BOX = fitz.Rect(318.0, 382.0, 568.0, 572.0)


def _fmt(value):
    """Whole number for values >= 1 (120.3 -> 120), two decimals below 1 (0.347 -> 0.35)."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return str(value)
    if abs(round(v, 2)) >= 1:
        return str(round(v))
    if round(v, 2) == 0:
        return "0"
    return f"{v:.2f}"


def _fmt_mdot(value):
    """Mass flow in kg/s to three decimals (0.1578 -> 0.158)."""
    try:
        return f"{float(value):.3f}"
    except (TypeError, ValueError):
        return str(value)


def _fmt_isp(value):
    """Specific impulse in seconds to one decimal."""
    try:
        return f"{float(value):.1f}"
    except (TypeError, ValueError):
        return str(value)


def _change(first, reignition):
    """Signed percent change from first ignition to re-ignition, e.g. '-7.8%'.
    A negative thrust/Isp change is performance loss. '-' if undefined."""
    try:
        first, reignition = float(first), float(reignition)
    except (TypeError, ValueError):
        return "-"
    if first <= 0:
        return "-"
    pct = (reignition - first) / first * 100
    return f"{pct:+.1f}%"


def _fit(text, max_width, fontname="helv", fontsize=9):
    """Truncate text with ellipsis if it exceeds max_width points."""
    if fitz.get_text_length(text, fontname=fontname, fontsize=fontsize) <= max_width:
        return text
    while text and fitz.get_text_length(text + "…", fontname=fontname, fontsize=fontsize) > max_width:
        text = text[:-1]
    return text + "…"


def _col_rect(col_index, y1, y2, fontsize=8):
    top_offset = (y2 - y1 - fontsize) / 2
    return fitz.Rect(
        _COL_BOUNDS[col_index],
        y1 + top_offset,
        _COL_BOUNDS[col_index + 1],
        y2,
    )


def generate_pdf(form_data, before_image_file, after_image_file, report_date=None):
    doc = fitz.open(TEMPLATE_PATH)
    page = doc[0]

    font = "helv"
    field_size = 9
    table_size = 8

    # --- Report number: 20pt Helvetica Bold in the brand color ---
    report_number = form_data.get("report_number", "")
    while report_number and fitz.get_text_length(report_number, fontname="hebo", fontsize=20) > 235:
        report_number = report_number[:-1]
    page.insert_text((50, 136), report_number, fontname="hebo", fontsize=20, color=_BRAND_BLUE)

    # --- Form text fields ---
    # Values sit just above each labelled underline in the new template.
    page.insert_text((323, 130), _fit(form_data.get("model_number",        ""), 235), fontname=font, fontsize=field_size)
    page.insert_text((50,  176), _fit(form_data.get("customer",            ""), 120), fontname=font, fontsize=field_size)
    page.insert_text((196, 176), _fit(form_data.get("test_request",          ""),  90), fontname=font, fontsize=field_size)
    page.insert_text((323, 176), _fit(form_data.get("serial_number",       ""), 235), fontname=font, fontsize=field_size)
    page.insert_text((50,  221), _fit(form_data.get("test_conductor",  ""), 235), fontname=font, fontsize=field_size)
    page.insert_text((323, 221), _fit(form_data.get("part_number",         ""), 235), fontname=font, fontsize=field_size)

    # --- Table row values (first ignition, re-ignition) ---
    def row_values(prefix):
        return [
            form_data.get("thruster_label", ""),
            form_data.get("propellant", ""),
            _fmt(form_data.get(f"{prefix}_avg_thrust", "")),
            _fmt(form_data.get(f"{prefix}_avg_pc", "")),
            _fmt_mdot(form_data.get(f"{prefix}_avg_mdot", "")),
            _fmt_isp(form_data.get(f"{prefix}_avg_isp", "")),
            _fmt(form_data.get(f"{prefix}_avg_jet_kw", "")),
        ]
    pre_values = row_values("pre")
    post_values = row_values("post")
    # Data columns start at index 1 (index 0 is the pre-printed BURN column).
    for i, value in enumerate(pre_values):
        page.insert_textbox(
            _col_rect(i + 1, _PRE_ROW_Y1, _PRE_ROW_Y2),
            value,
            fontname=font,
            fontsize=table_size,
            align=1,
            color=(0, 0, 0),
        )
    for i, value in enumerate(post_values):
        page.insert_textbox(
            _col_rect(i + 1, _POST_ROW_Y1, _POST_ROW_Y2),
            value,
            fontname=font,
            fontsize=table_size,
            align=1,
            color=(0, 0, 0),
        )

    # --- Change row: % change from first ignition to re-ignition ---
    for col, key in zip((3, 4, 5, 6, 7), ("thrust", "pc", "mdot", "isp", "jet_kw")):
        page.insert_textbox(
            _col_rect(col, _EFF_ROW_Y1, _EFF_ROW_Y2),
            _change(form_data.get(f"pre_avg_{key}"), form_data.get(f"post_avg_{key}")),
            fontname=font,
            fontsize=table_size,
            align=1,
            color=(0, 0, 0),
        )

    # --- Result circles (per-row: first ignition and re-ignition) ---
    pre_result = form_data.get("pre_result", "green")
    post_result = form_data.get("post_result", "green")
    page.draw_oval(_circle_rect(_PRE_ROW_Y1, _PRE_ROW_Y2),   color=None, fill=RESULT_COLORS.get(pre_result, _GREEN))
    page.draw_oval(_circle_rect(_POST_ROW_Y1, _POST_ROW_Y2), color=None, fill=RESULT_COLORS.get(post_result, _GREEN))

    # --- Status checkbox checkmark (overall verdict = re-ignition result) ---
    checkbox_rect = CHECKBOX_RECTS.get(post_result)
    if checkbox_rect:
        circle_color = RESULT_COLORS.get(post_result, _GREEN)
        x0, y0, x1, y1 = checkbox_rect.x0, checkbox_rect.y0, checkbox_rect.x1, checkbox_rect.y1
        w, h = x1 - x0, y1 - y0
        p1 = fitz.Point(x0 + w * 0.15, y0 + h * 0.55)
        p2 = fitz.Point(x0 + w * 0.42, y0 + h * 0.80)
        p3 = fitz.Point(x0 + w * 0.85, y0 + h * 0.20)
        page.draw_polyline([p1, p2, p3], color=circle_color, width=2)

    # --- First-ignition / re-ignition photos ---
    if before_image_file:
        img_bytes = before_image_file.read()
        page.insert_image(_BEFORE_BOX, stream=img_bytes, keep_proportion=True)

    if after_image_file:
        img_bytes = after_image_file.read()
        page.insert_image(_AFTER_BOX, stream=img_bytes, keep_proportion=True)

    # --- Report date (defaults to today; pass report_date to regenerate an old report) ---
    date_str = (report_date or date.today()).strftime("%A, %B %d, %Y")
    page.insert_text((36.6, 763), date_str, fontname=font, fontsize=8, color=(0, 0, 0))

    output = io.BytesIO()
    doc.save(output)
    doc.close()
    return output.getvalue()
