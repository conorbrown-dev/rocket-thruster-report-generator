import os
import sqlite3

_DATABASE_URL = os.environ.get("AZURE_POSTGRESQL_CONNECTIONSTRING") or os.environ.get("DATABASE_URL")
_SQLITE_PATH = os.path.join(os.path.dirname(__file__), "..", "reports.db")


def _pg():
    import psycopg2
    return psycopg2.connect(_DATABASE_URL)


def _sqlite():
    conn = sqlite3.connect(_SQLITE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    if _DATABASE_URL:
        import psycopg2
        with _pg() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    CREATE TABLE IF NOT EXISTS reports (
                        id                 SERIAL PRIMARY KEY,
                        report_number      TEXT      NOT NULL,
                        customer           TEXT,
                        location           TEXT,
                        thruster           TEXT,
                        serial_number      TEXT,
                        result             TEXT,
                        filename           TEXT      NOT NULL,
                        pdf_data           BYTEA,
                        pre_data           BYTEA,
                        pre_ext            TEXT,
                        post_data          BYTEA,
                        post_ext           TEXT,
                        model_number       TEXT,
                        part_number        TEXT,
                        test_conductor TEXT,
                        test_request                TEXT,
                        pre_stab_row       INTEGER,
                        post_stab_row      INTEGER,
                        before_data        BYTEA,
                        before_ext         TEXT,
                        after_data         BYTEA,
                        after_ext          TEXT,
                        pre_result         TEXT,
                        post_result        TEXT,
                        status             TEXT      DEFAULT 'final',
                        created_at         TIMESTAMP DEFAULT NOW()
                    )
                """)
                for col in ['pdf_data BYTEA', 'pre_data BYTEA', 'pre_ext TEXT', 'post_data BYTEA', 'post_ext TEXT',
                            'model_number TEXT', 'part_number TEXT', 'test_conductor TEXT',
                            'test_request TEXT', 'pre_stab_row INTEGER', 'post_stab_row INTEGER',
                            'before_data BYTEA', 'before_ext TEXT', 'after_data BYTEA', 'after_ext TEXT',
                            "pre_result TEXT", "post_result TEXT", "status TEXT DEFAULT 'final'",
                            'ref_a_data BYTEA', 'ref_a_ext TEXT', 'ref_a_stab_row INTEGER',
                            'ref_b_data BYTEA', 'ref_b_ext TEXT', 'ref_b_stab_row INTEGER',
                            'pre_name TEXT', 'post_name TEXT', 'ref_a_name TEXT', 'ref_b_name TEXT']:
                    cur.execute(f"ALTER TABLE reports ADD COLUMN IF NOT EXISTS {col}")
            conn.commit()
    else:
        with _sqlite() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS reports (
                    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
                    report_number      TEXT    NOT NULL,
                    customer           TEXT,
                    location           TEXT,
                    thruster           TEXT,
                    serial_number      TEXT,
                    result             TEXT,
                    filename           TEXT    NOT NULL,
                    pdf_data           BLOB,
                    pre_data           BLOB,
                    pre_ext            TEXT,
                    post_data          BLOB,
                    post_ext           TEXT,
                    model_number       TEXT,
                    part_number        TEXT,
                    test_conductor TEXT,
                    test_request                TEXT,
                    pre_stab_row       INTEGER,
                    post_stab_row      INTEGER,
                    before_data        BLOB,
                    before_ext         TEXT,
                    after_data         BLOB,
                    after_ext          TEXT,
                    pre_result         TEXT,
                    post_result        TEXT,
                    status             TEXT    DEFAULT 'final',
                    created_at         TEXT    DEFAULT (datetime('now', 'localtime'))
                )
            """)
            for col in ['pdf_data BLOB', 'pre_data BLOB', 'pre_ext TEXT', 'post_data BLOB', 'post_ext TEXT',
                        'model_number TEXT', 'part_number TEXT', 'test_conductor TEXT',
                        'test_request TEXT', 'pre_stab_row INTEGER', 'post_stab_row INTEGER',
                        'before_data BLOB', 'before_ext TEXT', 'after_data BLOB', 'after_ext TEXT',
                        "pre_result TEXT", "post_result TEXT", "status TEXT DEFAULT 'final'",
                        'ref_a_data BLOB', 'ref_a_ext TEXT', 'ref_a_stab_row INTEGER',
                        'ref_b_data BLOB', 'ref_b_ext TEXT', 'ref_b_stab_row INTEGER',
                        'pre_name TEXT', 'post_name TEXT', 'ref_a_name TEXT', 'ref_b_name TEXT']:
                try:
                    conn.execute(f"ALTER TABLE reports ADD COLUMN {col}")
                except Exception:
                    pass


# Column whitelists for upsert_report. Names are fixed here (never user input),
# so composing them into SQL is safe; all values remain parameterized.
_SCALAR_COLS = frozenset({
    "report_number", "customer", "location", "thruster", "serial_number", "result",
    "filename", "pre_ext", "post_ext", "before_ext", "after_ext",
    "model_number", "part_number", "test_conductor", "test_request",
    "pre_stab_row", "post_stab_row", "pre_result", "post_result", "status",
    "ref_a_ext", "ref_b_ext", "ref_a_stab_row", "ref_b_stab_row",
    "pre_name", "post_name", "ref_a_name", "ref_b_name",
})
_BLOB_COLS = frozenset({"pdf_data", "pre_data", "post_data", "before_data", "after_data",
                        "ref_a_data", "ref_b_data"})


def upsert_report(values, blobs=None, report_id=None):
    """Insert a report (report_id=None) or update an existing one.

    `values` maps scalar column names to values; `blobs` maps blob column names to
    bytes. On UPDATE, only the blob columns present in `blobs` are written, so a
    draft's stored files are preserved when the form is re-saved without them.
    Returns the row id.
    """
    init_db()
    blobs = blobs or {}
    bad = (set(values) - _SCALAR_COLS) | (set(blobs) - _BLOB_COLS)
    if bad:
        raise ValueError(f"unknown report column(s): {', '.join(sorted(bad))}")

    scalar_cols = list(values.keys())
    blob_cols = list(blobs.keys())

    if _DATABASE_URL:
        import psycopg2

        def blob_param(b):
            return psycopg2.Binary(b) if b else None

        with _pg() as conn:
            with conn.cursor() as cur:
                if report_id is None:
                    cols = scalar_cols + blob_cols
                    ph = ", ".join(["%s"] * len(cols))
                    params = [values[c] for c in scalar_cols] + [blob_param(blobs[c]) for c in blob_cols]
                    cur.execute(
                        f"INSERT INTO reports ({', '.join(cols)}) VALUES ({ph}) RETURNING id",
                        params,
                    )
                    new_id = cur.fetchone()[0]
                else:
                    sets = [f"{c} = %s" for c in scalar_cols] + [f"{c} = %s" for c in blob_cols]
                    params = ([values[c] for c in scalar_cols]
                              + [blob_param(blobs[c]) for c in blob_cols] + [report_id])
                    cur.execute(f"UPDATE reports SET {', '.join(sets)} WHERE id = %s", params)
                    new_id = report_id
            conn.commit()
            return new_id
    else:
        with _sqlite() as conn:
            if report_id is None:
                cols = scalar_cols + blob_cols
                ph = ", ".join(["?"] * len(cols))
                params = [values[c] for c in scalar_cols] + [blobs[c] for c in blob_cols]
                cur = conn.execute(
                    f"INSERT INTO reports ({', '.join(cols)}) VALUES ({ph})", params)
                return cur.lastrowid
            sets = [f"{c} = ?" for c in scalar_cols] + [f"{c} = ?" for c in blob_cols]
            params = ([values[c] for c in scalar_cols]
                      + [blobs[c] for c in blob_cols] + [report_id])
            conn.execute(f"UPDATE reports SET {', '.join(sets)} WHERE id = ?", params)
            return report_id


def get_report(report_id, with_blobs=False):
    """Fetch one report as a dict, or None.

    Always includes scalar fields, `status`, and has_pre/has_post/has_before/
    has_after flags. Set with_blobs=True to also include the stored byte columns
    (needed to regenerate the PDF); omit it to keep the row light for display.
    """
    init_db()
    _blob_names = ("pre_data", "post_data", "before_data", "after_data",
                   "ref_a_data", "ref_b_data")
    if _DATABASE_URL:
        import psycopg2.extras
        blob_select = (", " + ", ".join(_blob_names) if with_blobs else "")
        with _pg() as conn:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute(f"""
                    SELECT id, report_number, customer, location, thruster, serial_number,
                           result, filename, model_number, part_number, test_conductor,
                           test_request, pre_stab_row, post_stab_row,
                           ref_a_ext, ref_b_ext,
                           ref_a_stab_row, ref_b_stab_row,
                           pre_name, post_name, ref_a_name, ref_b_name,
                           pre_ext, post_ext, before_ext, after_ext,
                           pre_result, post_result, status,
                           (pre_data           IS NOT NULL) AS has_pre,
                           (post_data          IS NOT NULL) AS has_post,
                           (before_data        IS NOT NULL) AS has_before,
                           (after_data         IS NOT NULL) AS has_after,
                           (ref_a_data  IS NOT NULL) AS has_ref_a,
                           (ref_b_data IS NOT NULL) AS has_ref_b,
                           TO_CHAR(created_at, 'YYYY-MM-DD HH24:MI:SS') AS created_at
                           {blob_select}
                    FROM reports WHERE id = %s
                """, (report_id,))
                row = cur.fetchone()
                return dict(row) if row else None
    else:
        with _sqlite() as conn:
            row = conn.execute(
                "SELECT * FROM reports WHERE id = ?", (report_id,)
            ).fetchone()
            if not row:
                return None
            d = dict(row)
            flags = ("has_pre", "has_post", "has_before", "has_after",
                     "has_ref_a", "has_ref_b")
            for name, flag in zip(_blob_names, flags):
                d[flag] = d.get(name) is not None
            if not with_blobs:
                for name in ("pdf_data",) + _blob_names:
                    d.pop(name, None)
            return d


def delete_report(report_id):
    """Hard-delete one report row (and its inline blobs) by id. Returns True if a
    row was removed. Does not touch the report-number counter or any SharePoint
    copy for finalized reports."""
    init_db()
    if _DATABASE_URL:
        with _pg() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM reports WHERE id = %s", (report_id,))
                deleted = cur.rowcount
            conn.commit()
            return deleted > 0
    else:
        with _sqlite() as conn:
            cur = conn.execute("DELETE FROM reports WHERE id = ?", (report_id,))
            return cur.rowcount > 0


def get_report_file(filename):
    if _DATABASE_URL:
        with _pg() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT pdf_data FROM reports WHERE filename = %s AND status = 'final'", (filename,))
                row = cur.fetchone()
                return bytes(row[0]) if row and row[0] else None
    else:
        with _sqlite() as conn:
            row = conn.execute(
                "SELECT pdf_data FROM reports WHERE filename = ? AND status = 'final'", (filename,)
            ).fetchone()
            return bytes(row[0]) if row and row[0] else None


def _get_report_blob(report_id, col):
    """Return one blob column's bytes for a report, or None. `col` is always a
    caller-supplied literal from a fixed set, never user input."""
    if _DATABASE_URL:
        with _pg() as conn:
            with conn.cursor() as cur:
                cur.execute(f"SELECT {col} FROM reports WHERE id = %s", (report_id,))
                row = cur.fetchone()
                return bytes(row[0]) if row and row[0] else None
    else:
        with _sqlite() as conn:
            row = conn.execute(
                f"SELECT {col} FROM reports WHERE id = ?", (report_id,)
            ).fetchone()
            return bytes(row[0]) if row and row[0] else None


def get_report_image(report_id, which):
    """Return the stored before/after image bytes for a report, or None.

    `which` must be 'before' or 'after'; the column name is chosen from a fixed
    set here, never composed from user input.
    """
    col = {"before": "before_data", "after": "after_data"}.get(which)
    if col is None:
        return None
    return _get_report_blob(report_id, col)


def get_report_excel(report_id, which):
    """Return stored readings Excel bytes for a report, or None.

    `which` must be one of 'pre', 'post', 'ref_a', 'ref_b'; the
    column name comes from a fixed set here.
    """
    col = {"pre": "pre_data", "post": "post_data",
           "ref_a": "ref_a_data", "ref_b": "ref_b_data"}.get(which)
    if col is None:
        return None
    return _get_report_blob(report_id, col)


def _init_admins_table():
    if _DATABASE_URL:
        with _pg() as conn:
            with conn.cursor() as cur:
                cur.execute("CREATE TABLE IF NOT EXISTS admin_users (email TEXT PRIMARY KEY)")
            conn.commit()
    else:
        with _sqlite() as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS admin_users (email TEXT PRIMARY KEY)")


def get_admin_emails():
    """Return the set of lowercased admin emails stored in the DB."""
    _init_admins_table()
    if _DATABASE_URL:
        with _pg() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT email FROM admin_users")
                return {r[0] for r in cur.fetchall()}
    else:
        with _sqlite() as conn:
            return {r[0] for r in conn.execute("SELECT email FROM admin_users").fetchall()}


def add_admin_email(email):
    _init_admins_table()
    email = email.strip().lower()
    if _DATABASE_URL:
        with _pg() as conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO admin_users (email) VALUES (%s) ON CONFLICT DO NOTHING", (email,))
            conn.commit()
    else:
        with _sqlite() as conn:
            conn.execute("INSERT OR IGNORE INTO admin_users (email) VALUES (?)", (email,))


def remove_admin_email(email):
    _init_admins_table()
    email = email.strip().lower()
    if _DATABASE_URL:
        with _pg() as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM admin_users WHERE email = %s", (email,))
            conn.commit()
    else:
        with _sqlite() as conn:
            conn.execute("DELETE FROM admin_users WHERE email = ?", (email,))


def get_all_reports():
    init_db()
    if _DATABASE_URL:
        import psycopg2.extras
        with _pg() as conn:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                cur.execute("""
                    SELECT id, report_number, customer, location, thruster, serial_number,
                           test_request, result, filename, status,
                           TO_CHAR(created_at, 'YYYY-MM-DD HH24:MI:SS') AS created_at
                    FROM reports
                    ORDER BY created_at DESC
                """)
                return cur.fetchall()
    else:
        with _sqlite() as conn:
            return conn.execute(
                "SELECT * FROM reports ORDER BY created_at DESC"
            ).fetchall()


def get_dashboard_stats():
    init_db()
    if _DATABASE_URL:
        import psycopg2
        with _pg() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM reports WHERE status = 'final'")
                total = cur.fetchone()[0]
                cur.execute("SELECT location, COUNT(*) FROM reports WHERE status = 'final' GROUP BY location")
                by_location = dict(cur.fetchall())
                cur.execute("SELECT result, COUNT(*) FROM reports WHERE status = 'final' GROUP BY result")
                by_result = dict(cur.fetchall())
                cur.execute("""
                    SELECT id, report_number, customer, serial_number, location, result, filename,
                           TO_CHAR(created_at, 'YYYY-MM-DD HH24:MI:SS') AS created_at
                    FROM reports WHERE status = 'final' ORDER BY created_at DESC LIMIT 5
                """)
                cols = [d[0] for d in cur.description]
                recent = [dict(zip(cols, row)) for row in cur.fetchall()]
    else:
        with _sqlite() as conn:
            total = conn.execute("SELECT COUNT(*) FROM reports WHERE status = 'final'").fetchone()[0]
            by_location = dict(conn.execute(
                "SELECT location, COUNT(*) FROM reports WHERE status = 'final' GROUP BY location"
            ).fetchall())
            by_result = dict(conn.execute(
                "SELECT result, COUNT(*) FROM reports WHERE status = 'final' GROUP BY result"
            ).fetchall())
            recent = [dict(r) for r in conn.execute(
                "SELECT id, report_number, customer, serial_number, location, result, created_at, filename "
                "FROM reports WHERE status = 'final' ORDER BY created_at DESC LIMIT 5"
            ).fetchall()]

    return {"total": total, "by_location": by_location, "by_result": by_result, "recent": recent}
