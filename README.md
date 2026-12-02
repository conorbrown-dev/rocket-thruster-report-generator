# Thruster Performance Report Generator (Example Template App)

An example Flask application that answers one question: **how much does a rocket thruster lose after its first ignition?** A test conductor enters the test details, uploads burn telemetry for the first ignition and a later re-ignition, and the app produces a dated PDF that compares the two burns (thrust, chamber pressure, mass flow, specific impulse) with the percent change.

The app is a template: swap in your own engines, units, limits, and branding.

---

## Features

- PDF report built by overlaying values onto a fixed template (PyMuPDF)
- Parses thrust, chamber pressure and mass flow from Excel telemetry; derives specific impulse and jet power
- Interactive telemetry preview (three-axis chart) with click-to-select steady-state start point
- First-ignition and re-ignition hardware photos via upload or webcam
- Draft / finalize workflow; admins can edit finalized reports, revert to draft, delete drafts, and manage admins at `/manage`
- Report numbers per test facility (`W-10000` WSTF, `S-10000` SSC, `M-10000` MSFC)
- History with filters, dashboard (totals per facility, Nominal / Degraded / Out of Limits)
- Optional SharePoint upload via Microsoft Graph; PostgreSQL or SQLite storage; Azure Easy Auth identity

## Tech Stack

Flask 3, PyMuPDF, pandas + openpyxl, PostgreSQL (`AZURE_POSTGRESQL_CONNECTIONSTRING` / `DATABASE_URL`) or SQLite fallback, MSAL + Microsoft Graph, Jinja2 + vanilla JS + Chart.js, Azure Web App via GitHub Actions.

---

## Setup

Requires Python 3.13.

```bash
pip install -r requirements.txt
python scripts/make_sample_data.py   # optional: writes sample_data/*.xlsx
python app.py                        # http://127.0.0.1:5000
```

| Variable | Description |
|---|---|
| `AZURE_POSTGRESQL_CONNECTIONSTRING` / `DATABASE_URL` | PostgreSQL; SQLite `reports.db` is used if unset |
| `ADMIN_USERS` | Comma-separated built-in admin emails |
| `SHAREPOINT_TENANT_ID`, `_CLIENT_ID`, `_CLIENT_SECRET`, `_SITE_URL` | Enable SharePoint upload |
| `SHAREPOINT_LIBRARY`, `SHAREPOINT_BASE_FOLDER` | Optional; folder defaults to `Thruster_Reports` |

The database schema is created inline. If you have a database from an earlier version of this template (different column names), delete `reports.db` or migrate it.

---

## Units and formulas

| Quantity | Unit | Notes |
|---|---|---|
| Thrust F | N | |
| Chamber pressure Pc | kPa | 1 psi = 6.894757 kPa |
| Propellant mass flow mdot | kg/s | |
| Specific impulse Isp | s | `Isp = F / (mdot * g0)`, `g0 = 9.80665 m/s^2` (standard gravity) |
| Jet power | kW | `F^2 / (2 mdot) / 1000` |
| Change | % | `(re-ignition - first ignition) / first ignition * 100`; negative thrust or Isp = performance loss |

Isp and jet power are computed from the averaged thrust and averaged mass flow, not point by point. Jet power (kW) = `F^2 / (2 mdot) / 1000`, the kinetic power of the exhaust jet.

## Excel format

First sheet, header in row 1, read by column position:

| Column | Data |
|---|---|
| A | Timestamp |
| D | Thrust (N) |
| E | Chamber pressure (kPa) |
| F | Mass flow (kg/s) |

Columns B and C (e.g. inlet pressures) are ignored. Averages start at the steady-state row chosen in the preview so start-up transients are excluded.

## Result key (example limits)

Chosen by the operator; the thresholds are illustrative and should be replaced with your program's limits (form text, PDF template, dashboard).

| Result | Meaning |
|---|---|
| Green (Nominal) | Re-ignition within 5% of first-ignition thrust |
| Yellow (Degraded) | 5 to 15% loss |
| Red (Out of Limits) | More than 15% loss |

## Reference thrusters (published nominals)

The form's thruster list is for orientation; the app does not enforce nominals.

| Engine | Thrust | Isp | Pc | Propellant | Source notes |
|---|---|---|---|---|---|
| R-4D-11 | 490 N | 311 s (area ratio 164) | 693 kPa (R-4D family, not R-4D-11 specific) | MMH/NTO | [L3Harris bipropellant engine specs](https://www.l3harris.com/sites/default/files/2024-02/L24789-AJRD-LHX-Bipropellant-Rocket-Engines-SpecSheet-APPROVED-022224.pdf), [R-4D](https://en.wikipedia.org/wiki/R-4D) |
| AJ10-190 (Shuttle OMS) | 26.7 kN (6,000 lbf) | 316 s | 8.6 bar (about 125 psia) | MMH/NTO | [Orbital Maneuvering System](https://en.wikipedia.org/wiki/Orbital_Maneuvering_System) |

Check these against original manufacturer or NASA documents before relying on them (published thrust for the R-4D-11 varies between sources, and Pc is for the R-4D family).

## Sample data is synthetic

`scripts/make_sample_data.py` generates `sample_data/*.xlsx` from the nominals above plus a start-up ramp, noise, and an **illustrative** re-ignition loss. It is not measured data. Use real test-stand telemetry for real reports.

## PDF template and assets

`scripts/build_assets.py` regenerates `pdf_template/Thruster_Report_BLANK.pdf`, `static/logo.png` and `static/favicon.png`. Coordinates in `utils/pdf_generator.py` must match the layout. To rebrand, edit the `BRAND_*` values and text in the script and re-run, or supply your own PDF and re-measure.

## SharePoint

On finalize, files go to `{BaseFolder}/{Facility}/{ReportNumber}/` (PDF, `_pre`/`_post` telemetry, `_before`/`_after` photos, optional reference burns). If SharePoint is unconfigured or unavailable the report is still saved and a warning is shown.

## Deployment

Push to `master` runs `.github/workflows/master_example-thruster-app.yml` (Azure Web App `example-thruster-app`). Rename the app there and add the `AZUREAPPSERVICE_CLIENTID`, `_TENANTID` and `_SUBSCRIPTIONID` secrets for your own Azure setup.
