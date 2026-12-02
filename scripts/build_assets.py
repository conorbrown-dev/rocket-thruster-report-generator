"""Regenerate the placeholder assets for the example template app.

    python scripts/build_assets.py

Writes:
  pdf_template/Thruster_Report_BLANK.pdf   blank two-page report template
  static/logo.png, static/favicon.png        placeholder logo / favicon

Only PyMuPDF (already a dependency) is needed. The coordinates used for page 1
must stay in sync with the constants at the top of utils/pdf_generator.py. To
white-label the app, edit the BRAND_* values and strings below, re-run, or just
replace the generated files with your own artwork and re-measure the constants.
"""
import os

import pymupdf as fitz

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
TEMPLATE_OUT = os.path.join(ROOT, "pdf_template", "Thruster_Report_BLANK.pdf")

BRAND_NAME = "EXAMPLE CO."
BRAND_COLOR = (0x1F / 255, 0x4E / 255, 0x79 / 255)     # #1F4E79
ACCENT_COLOR = (0x2A / 255, 0x9D / 255, 0x8F / 255)    # #2A9D8F
PANEL = (0.941, 0.941, 0.941)
PANEL_BORDER = (0.82, 0.82, 0.82)
LIGHT_BLUE = (0.72, 0.78, 0.94)
WHITE = (1, 1, 1)
BLACK = (0, 0, 0)

GREEN = (0.0, 0.667, 0.0)
YELLOW = (1.0, 0.835, 0.0)
RED = (0.784, 0.0, 0.0)

BOLD = "hebo"
REG = "helv"


def text(page, x, y, s, size=9, font=BOLD, color=BLACK):
    page.insert_text((x, y), s, fontname=font, fontsize=size, color=color)


def centered(page, rect, s, size=8, font=BOLD, color=BLACK):
    w = fitz.get_text_length(s, fontname=font, fontsize=size)
    x = rect.x0 + (rect.width - w) / 2
    y = rect.y0 + (rect.height + size * 0.7) / 2
    page.insert_text((x, y), s, fontname=font, fontsize=size, color=color)


def header_bar(page, title, page_label=None):
    bar = fitz.Rect(36, 36, 576, 85)
    page.draw_rect(bar, color=None, fill=BRAND_COLOR, radius=0.2)
    text(page, 51, 70, title, size=21, color=WHITE)
    # Placeholder logo mark (replace with real artwork).
    page.draw_rect(fitz.Rect(470, 48, 562, 73), color=WHITE, fill=None, width=1.2, radius=0.3)
    centered(page, fitz.Rect(470, 48, 562, 73), "YOUR LOGO", size=9, color=WHITE)


def footer(page, number):
    left = fitz.Rect(36, 715, 418, 747)
    right = fitz.Rect(428, 715, 576, 747)
    page.draw_rect(left, color=None, fill=ACCENT_COLOR, radius=0.3)
    page.draw_rect(right, color=None, fill=BRAND_COLOR, radius=0.3)
    text(page, 50, 735, "Example footer message: replace with your organization's contact line.",
         size=8, font=REG, color=WHITE)
    centered(page, right, BRAND_NAME, size=10, color=WHITE)
    text(page, 565.9, 762, number, size=8, font=REG)


def panel(page, rect):
    page.draw_rect(rect, color=PANEL_BORDER, fill=PANEL, width=0.8, radius=0.04)


def build_page_one(page):
    header_bar(page, "THRUSTER PERFORMANCE REPORT")

    text(page, 47.7, 106, "REPORT NUMBER", size=8)

    # Details panels: left (customer / test conductor), right (model / serial / part)
    panel(page, fitz.Rect(36, 148, 302, 250))
    panel(page, fitz.Rect(310, 100, 576, 250))

    def field(x0, x1, line_y, label):
        page.draw_line((x0, line_y), (x1, line_y), color=(0.4, 0.4, 0.4), width=0.8)
        text(page, x0, line_y + 14, label, size=8)

    field(47.7, 190, 178, "PROGRAM / CUSTOMER")
    field(196, 290, 178, "TEST REQUEST #")
    field(47.7, 290, 224, "TEST CONDUCTOR")
    field(321, 565, 133, "TEST ARTICLE MODEL")
    field(321, 565, 178, "SERIAL NUMBER")
    field(321, 565, 224, "PART NUMBER")

    # Result key (checkbox rects must match CHECKBOX_RECTS in pdf_generator.py)
    keys = [
        (fitz.Rect(36, 274, 210, 332), GREEN,
         ["Nominal: re-ignition", "performance within 5%", "of first ignition"], 81.0),
        (fitz.Rect(220, 274, 393, 332), YELLOW,
         ["Degraded: 5 to 15%", "loss versus first", "ignition"], 264.0),
        (fitz.Rect(402, 274, 576, 332), RED,
         ["Out of limits: over", "15% loss versus first", "ignition"], 447.0),
    ]
    for box, color, lines, tx in keys:
        page.draw_rect(box, color=color, fill=PANEL, width=1.0, radius=0.15)
        cb = fitz.Rect(box.x0 + 14.3, 294.3, box.x0 + 32.3, 312.3)
        page.draw_rect(cb, color=color, fill=WHITE, width=1.0, radius=0.2)
        for i, line in enumerate(lines):
            text(page, tx, 294 + i * 12.5, line, size=10, font=REG)

    # Photo panels
    text(page, 36.6, 366, "FIRST IGNITION", size=10)
    text(page, 310, 366, "RE-IGNITION", size=10)
    panel(page, fitz.Rect(36, 374, 302, 580))
    panel(page, fitz.Rect(310, 374, 576, 580))

    # Readings table (bounds must match _COL_BOUNDS / _*_ROW_Y* in pdf_generator.py)
    text(page, 36, 598, "BURN PERFORMANCE SUMMARY (STEADY-STATE AVERAGES)", size=10)
    cols = [36.0, 78.5, 160.0, 215.0, 272.0, 329.0, 386.0, 436.0, 506.0, 576.0]
    heads = ["BURN", "THRUSTER", "PROPELLANT", "THRUST (N)", "Pc (kPa)", "MDOT (kg/s)", "ISP (s)", "JET PWR (kW)", "Result"]
    hdr_y1, hdr_y2 = 608.0, 630.2
    for i, h in enumerate(heads):
        r = fitz.Rect(cols[i], hdr_y1, cols[i + 1], hdr_y2)
        page.draw_rect(r, color=WHITE, fill=(0.82, 0.82, 0.82), width=0.8)
        centered(page, r, h, size=7.5)
    for label, y1, y2 in (("IGN 1", 630.2, 652.6), ("RE-IGN", 652.6, 675.0)):
        centered(page, fitz.Rect(cols[0], y1, cols[1], y2), label, size=8, font=REG)
        page.draw_line((cols[0], y2), (cols[-1], y2), color=PANEL_BORDER, width=0.6)
    eff_y1, eff_y2 = 675.0, 697.4
    for i in range(9):
        fill = LIGHT_BLUE if i < 8 else (0.9, 0.9, 0.9)
        page.draw_rect(fitz.Rect(cols[i], eff_y1, cols[i + 1], eff_y2),
                       color=WHITE, fill=fill, width=0.8)
    text(page, 43, 689, "CHANGE VS IGNITION 1 (%)", size=7.5)

    footer(page, "01")


# Page 2 is written in plain language (aim: a 12-year-old can follow it). Each
# section is (heading, [paragraphs]); a paragraph starting with "- " is a bullet.
PAGE_TWO_SECTIONS = [
    ("WHAT THIS REPORT SHOWS",
     ["A rocket engine does not always work as well the second time it is lit. This report shows "
      "how much weaker or less efficient the engine got when it was fired again, compared with its "
      "very first burn."]),
    ("WORDS AND UNITS",
     ["- First ignition is the engine's very first burn. Re-ignition is lighting the same engine again later.",
      "- THRUST, in N (newtons): how hard the engine pushes. One newton is about the weight of a small "
      "apple, so 490 N is about the weight of a 50 kg (110 lb) kid.",
      "- Pc (chamber pressure), in kPa (kilopascals): how hard the hot gas squeezes the inside of the "
      "engine, where the fuel burns. The air around you is about 101 kPa.",
      "- MDOT (mass flow), in kg/s (kilograms per second): how much fuel and oxidizer the engine uses "
      "every second. MMH is the fuel and NTO is the oxidizer; they burn as soon as they touch.",
      "- ISP (specific impulse), in s (seconds): the engine's gas mileage. It is how many seconds 1 kg of "
      "fuel can push with a force equal to 1 kg of weight. Higher is better. "
      "ISP = thrust / (MDOT x 9.80665), where 9.80665 is the pull of Earth's gravity.",
      "- JET PWR (jet power), in kW (kilowatts): the energy per second in the exhaust stream shooting out "
      "the back. 1 kW is 1,000 watts, and a hair dryer uses about 1.5 kW. "
      "Jet power = thrust x thrust / (2 x MDOT) / 1000."]),
    ("HOW THE NUMBERS ARE FOUND",
     ["When an engine lights, its readings take a few seconds to climb. We skip that start-up and average "
      "only the steady part, after the readings level off. ISP and jet power are worked out from those averages."]),
    ("HOW TO READ THE CHANGE ROW",
     ["Change = (re-ignition - first ignition) / first ignition x 100. A minus sign means lower than the "
      "first burn. For thrust, ISP and jet power, lower means the engine lost performance. Example: "
      "thrust -8% means the engine pushes 8% less than it did the first time."]),
    ("RESULT KEY (example limits, set your own)",
     ["- Green: lost less than 5% of its first-ignition thrust.",
      "- Yellow: lost 5 to 15%.",
      "- Red: lost more than 15%."]),
    ("NOTE",
     ["The thrusters offered on the form show published rated values for orientation only. Sample "
      "telemetry shipped with this template is synthetic, not measured."]),
]

_BODY_SIZE = 9.5
_LINE = 12.0


def _wrap(s, width, size=_BODY_SIZE):
    words, lines, cur = s.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if fitz.get_text_length(trial, fontname=REG, fontsize=size) <= width:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def build_page_two(page):
    header_bar(page, "THRUSTER PERFORMANCE REPORT")
    y = 112.0
    for heading, paras in PAGE_TWO_SECTIONS:
        text(page, 36, y, heading, size=10)
        y += 15
        for para in paras:
            bullet = para.startswith("- ")
            body = para[2:] if bullet else para
            x = 48 if bullet else 36
            for i, line in enumerate(_wrap(body, 576 - x)):
                if bullet and i == 0:
                    page.draw_circle((41, y - 3), 1.6, color=BLACK, fill=BLACK)
                text(page, x, y, line, size=_BODY_SIZE, font=REG)
                y += _LINE
            y += 3
        y += 8
    assert y < 705, f"page 2 text overflows the footer (y={y})"
    footer(page, "02")


def build_template():
    doc = fitz.open()
    build_page_one(doc.new_page(width=612, height=792))
    build_page_two(doc.new_page(width=612, height=792))
    os.makedirs(os.path.dirname(TEMPLATE_OUT), exist_ok=True)
    doc.save(TEMPLATE_OUT)
    doc.close()


def build_logo(path, width, height, label, size):
    doc = fitz.open()
    page = doc.new_page(width=width, height=height)
    rect = fitz.Rect(2, 2, width - 2, height - 2)
    page.draw_rect(rect, color=BRAND_COLOR, fill=BRAND_COLOR, radius=0.2)
    centered(page, rect, label, size=size, color=WHITE)
    pix = page.get_pixmap(dpi=288, alpha=True)
    pix.save(path)
    doc.close()


def main():
    build_template()
    static = os.path.join(ROOT, "static")
    build_logo(os.path.join(static, "logo.png"), 156, 50, "YOUR LOGO", 16)
    build_logo(os.path.join(static, "favicon.png"), 60, 60, "TP", 26)
    print("Wrote", os.path.normpath(TEMPLATE_OUT), "and static/logo.png, static/favicon.png")


if __name__ == "__main__":
    main()
