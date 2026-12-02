import os
import sqlite3

_DATABASE_URL = os.environ.get("AZURE_POSTGRESQL_CONNECTIONSTRING") or os.environ.get("DATABASE_URL")
_SQLITE_PATH = os.path.join(os.path.dirname(__file__), "..", "reports.db")

# Location name -> (report-number prefix, first number). Keep the names in sync with
# the Location <select> in templates/index.html and the filters in templates/home.html.
_LOCATIONS = {
    "WSTF": ("W", 10000),   # NASA White Sands Test Facility
    "SSC":  ("S", 10000),   # NASA Stennis Space Center
    "MSFC": ("M", 10000),   # NASA Marshall Space Flight Center
}

_PREFIX_TO_LOCATION = {prefix: loc for loc, (prefix, _) in _LOCATIONS.items()}


def _init_db():
    if _DATABASE_URL:
        import psycopg2
        with psycopg2.connect(_DATABASE_URL) as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS counters
                    (location TEXT PRIMARY KEY, next_number INTEGER NOT NULL)
                """)
                for location, (_, start) in _LOCATIONS.items():
                    cur.execute("""
                        INSERT INTO counters (location, next_number) VALUES (%s, %s)
                        ON CONFLICT (location) DO NOTHING
                    """, (location, start))
            conn.commit()
    else:
        with sqlite3.connect(_SQLITE_PATH) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS counters "
                "(location TEXT PRIMARY KEY, next_number INTEGER NOT NULL)"
            )
            for location, (_, start) in _LOCATIONS.items():
                conn.execute(
                    "INSERT OR IGNORE INTO counters (location, next_number) VALUES (?, ?)",
                    (location, start),
                )


def next_report_number(location):
    _init_db()
    prefix = _LOCATIONS[location][0]
    if _DATABASE_URL:
        import psycopg2
        with psycopg2.connect(_DATABASE_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT next_number FROM counters WHERE location = %s FOR UPDATE",
                    (location,)
                )
                number = cur.fetchone()[0]
                cur.execute(
                    "UPDATE counters SET next_number = %s WHERE location = %s",
                    (number + 1, location)
                )
            conn.commit()
    else:
        with sqlite3.connect(_SQLITE_PATH) as conn:
            conn.execute("BEGIN EXCLUSIVE")
            number = conn.execute(
                "SELECT next_number FROM counters WHERE location = ?", (location,)
            ).fetchone()[0]
            conn.execute(
                "UPDATE counters SET next_number = ? WHERE location = ?",
                (number + 1, location)
            )
    return f"{prefix}-{number}"


def release_report_number(report_number):
    """Give a report number back to its location's counter so it can be reused.

    Only the most recently issued number can be reclaimed: rolling the counter
    back one step is safe only when this number was the last one handed out
    (next_number == number + 1). A number issued before the latest can't be
    reclaimed without risking a duplicate later, so it's left as a gap. Returns
    True only when the counter was actually rolled back.
    """
    if not report_number or "-" not in report_number:
        return False
    prefix, _, num_str = report_number.partition("-")
    try:
        number = int(num_str)
    except ValueError:
        return False
    location = _PREFIX_TO_LOCATION.get(prefix)
    if not location:
        return False

    _init_db()
    if _DATABASE_URL:
        import psycopg2
        with psycopg2.connect(_DATABASE_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT next_number FROM counters WHERE location = %s FOR UPDATE",
                    (location,)
                )
                row = cur.fetchone()
                if not row or row[0] != number + 1:
                    conn.commit()
                    return False
                cur.execute(
                    "UPDATE counters SET next_number = %s WHERE location = %s",
                    (number, location)
                )
            conn.commit()
            return True
    else:
        with sqlite3.connect(_SQLITE_PATH) as conn:
            conn.execute("BEGIN EXCLUSIVE")
            row = conn.execute(
                "SELECT next_number FROM counters WHERE location = ?", (location,)
            ).fetchone()
            if not row or row[0] != number + 1:
                return False
            conn.execute(
                "UPDATE counters SET next_number = ? WHERE location = ?",
                (number, location)
            )
            return True
