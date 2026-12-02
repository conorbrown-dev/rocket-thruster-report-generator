"""Reads the app's own source code and turns it into:

1. a file tree (what the "Code" tab shows), and
2. a diagram graph (what the "Diagram" tab shows): one shape per piece of the
   page, per Python function, per JavaScript file and per database table, with
   an arrow wherever one piece uses another.

Nothing here runs the app's code or touches the database. Python files are
read with the standard `ast` module (Python's own parser), templates and
JavaScript with a few regular expressions. Only source files are ever read:
secrets, .env files and the database file are skipped on purpose.
"""
import ast
import os
import re
from functools import lru_cache

from .pieces import PAGES, PIECES, EXPLAIN, TABLE_EXPLAIN, EXTERNALS

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

# ---------------------------------------------------------------------------
# File tree
# ---------------------------------------------------------------------------

_SKIP_DIRS = {".git", "__pycache__", "venv", ".venv", "node_modules", "reports",
              ".test_assets", ".test_data", ".claude", ".github", ".idea", ".vscode"}
_SKIP_SUFFIXES = (".db", ".db-wal", ".db-shm", ".sqlite", ".sqlite3", ".pyc", ".pyo",
                  ".pem", ".key", ".pfx", ".p12", ".log")
_ALLOWED_DOTFILES = {".gitignore"}
_TEXT_LANG = {
    ".py": "python", ".html": "django", ".css": "css", ".js": "javascript",
    ".md": "markdown", ".txt": "plaintext", ".svg": "xml", ".json": "json",
    ".toml": "ini", ".cfg": "ini", ".ini": "ini", ".yml": "yaml", ".yaml": "yaml",
    ".gitignore": "plaintext",
}
_MAX_TEXT_BYTES = 400_000


def _is_hidden_secret(name):
    low = name.lower()
    if low.startswith(".") and low not in _ALLOWED_DOTFILES:
        return True          # .env, .env.local, .secrets ... never listed
    if "secret" in low or low.startswith("credentials"):
        return True
    return low.endswith(_SKIP_SUFFIXES)


def _lang_for(name):
    if name in _TEXT_LANG:
        return _TEXT_LANG[name]
    return _TEXT_LANG.get(os.path.splitext(name)[1].lower())


@lru_cache(maxsize=1)
def file_index():
    """Every file a viewer may open, as {relative_path: info}."""
    index = {}
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = sorted(d for d in dirnames
                             if d not in _SKIP_DIRS and not d.startswith("."))
        for name in sorted(filenames):
            if _is_hidden_secret(name):
                continue
            full = os.path.join(dirpath, name)
            if os.path.islink(full):
                continue
            rel = os.path.relpath(full, ROOT).replace(os.sep, "/")
            lang = _lang_for(name)
            size = os.path.getsize(full)
            index[rel] = {"path": rel, "size": size, "lang": lang,
                          "text": bool(lang) and size <= _MAX_TEXT_BYTES}
    return index


def file_tree():
    """Nested folders/files for the IDE view."""
    root = {"name": "rocket-thruster-report-generator", "type": "dir", "children": {}}
    for rel, info in file_index().items():
        node = root
        parts = rel.split("/")
        for part in parts[:-1]:
            node = node["children"].setdefault(part, {"name": part, "type": "dir", "children": {}})
        node["children"][parts[-1]] = {"name": parts[-1], "type": "file", **info}

    def finish(n):
        if n["type"] == "file":
            return n
        kids = [finish(c) for c in n["children"].values()]
        kids.sort(key=lambda c: (c["type"] != "dir", c["name"].lower()))
        return {"name": n["name"], "type": "dir", "children": kids}

    return finish(root)


def read_source(rel):
    """Return (info, text) for an allowed text file, or (info, None) for a binary
    one. Raises KeyError for anything not in the index (including any path that
    tries to climb out of the app folder)."""
    rel = (rel or "").replace("\\", "/").lstrip("/")
    info = file_index()[rel]          # only indexed paths, never arbitrary ones
    full = os.path.realpath(os.path.join(ROOT, rel))
    if not full.startswith(ROOT + os.sep):
        raise KeyError(rel)
    if not info["text"]:
        return info, None
    with open(full, encoding="utf-8", errors="replace") as f:
        return info, f.read()


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8", errors="replace") as f:
        return f.read()


# ---------------------------------------------------------------------------
# Diagram graph
# ---------------------------------------------------------------------------
#
# Layers, left to right, in the order a request travels:
#   page     - HTML/Jinja the browser shows (templates/)
#   browser  - JavaScript running in the browser
#   route    - Flask view functions, one per URL (app.py)
#   logic    - helpers that do the work (Excel maths, PDF, SharePoint)
#   data     - functions that talk to the database (utils/db.py, counters.py)
#   storage  - database tables and outside services

PY_FILES = ["app.py"] + sorted(
    "utils/" + f for f in os.listdir(os.path.join(ROOT, "utils"))
    if f.endswith(".py") and f != "__init__.py")
JS_FILES = sorted("static/" + f for f in os.listdir(os.path.join(ROOT, "static"))
                  if f.endswith(".js"))
DATA_FILES = {"utils/db.py", "utils/counters.py"}

_TABLE_RE = re.compile(
    r"\b(CREATE TABLE IF NOT EXISTS|ALTER TABLE|INSERT(?: OR IGNORE)? INTO|UPDATE|DELETE FROM|FROM)\s+(\w+)",
    re.I)
_WRITE_WORDS = ("INSERT", "UPDATE", "DELETE", "CREATE", "ALTER")


def _lines(text):
    return text.split("\n")


def _snippet(lines, start, end):
    return "\n".join(lines[start - 1:end])


def _route_regex(rule):
    """'/reports/<int:report_id>/data/<which>' -> regex for a concrete path."""
    pat = re.sub(r"<(?:[^:<>]+:)?[^<>]+>", "[^/]+", re.escape(rule).replace("\\<", "<").replace("\\>", ">"))
    return re.compile("^" + pat + "$")


def _py_nodes():
    nodes, defs_by_file, imports_by_file, trees = {}, {}, {}, {}
    for rel in PY_FILES:
        src = _read(rel)
        lines = _lines(src)
        tree = ast.parse(src)
        trees[rel] = (tree, lines)
        defs, imports = {}, {}
        for item in tree.body:
            if isinstance(item, ast.ImportFrom) and item.module and item.module.startswith("utils."):
                target = item.module.replace(".", "/") + ".py"
                for alias in item.names:
                    imports[alias.asname or alias.name] = f"py:{target}:{alias.name}"
            if not isinstance(item, (ast.FunctionDef, ast.ClassDef)):
                continue
            start = min([d.lineno for d in getattr(item, "decorator_list", [])] + [item.lineno])
            end = item.end_lineno
            nid = f"py:{rel}:{item.name}"
            route, methods = None, None
            for d in getattr(item, "decorator_list", []):
                if (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
                        and d.func.attr == "route" and d.args
                        and isinstance(d.args[0], ast.Constant)):
                    route = d.args[0].value
                    methods = ["GET"]
                    for kw in d.keywords:
                        if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple)):
                            methods = [e.value for e in kw.value.elts if isinstance(e, ast.Constant)]
            if route:
                layer = "route"
            elif rel in DATA_FILES:
                layer = "data"
            else:
                layer = "logic"
            is_class = isinstance(item, ast.ClassDef)
            if isinstance(item, ast.FunctionDef):
                args = [a.arg for a in item.args.args]
                title = f"{item.name}({', '.join(args)})"
            else:
                title = f"class {item.name}"
            doc = ast.get_docstring(item) or ""
            nodes[nid] = {
                "id": nid, "layer": layer, "kind": "class" if is_class else "function",
                "name": item.name, "title": title, "file": rel, "start": start, "end": end,
                "lang": "python", "code": _snippet(lines, start, end),
                "route": route, "methods": methods, "doc": doc,
            }
            defs[item.name] = nid
        # Top-of-file settings (constants such as _DATABASE_URL or _THRUSTERS)
        stmts = [st for st in tree.body
                 if isinstance(st, (ast.Assign, ast.AnnAssign))]
        if stmts:
            names = set()
            for st in stmts:
                targets = st.targets if isinstance(st, ast.Assign) else [st.target]
                for t in targets:
                    for n in ast.walk(t):
                        if isinstance(n, ast.Name):
                            names.add(n.id)
            chunks = []
            for st in stmts:
                s0 = st.lineno
                # keep the comment lines directly above a constant
                while s0 > 1 and lines[s0 - 2].lstrip().startswith("#"):
                    s0 -= 1
                chunks.append(_snippet(lines, s0, st.end_lineno))
            nid = f"py:{rel}:<module>"
            fname = rel.split("/")[-1]
            nodes[nid] = {
                "id": nid, "layer": "data" if rel in DATA_FILES else ("route" if rel == "app.py" else "logic"),
                "kind": "module", "name": "<module>", "title": f"{fname} settings (top of file)",
                "file": rel, "start": stmts[0].lineno, "end": stmts[-1].end_lineno,
                "lang": "python", "code": "\n\n".join(chunks), "route": None, "methods": None,
                "doc": "", "names": sorted(names),
                "explain": f"Values set once when {fname} is first imported, then shared by its functions.",
            }
        defs_by_file[rel] = defs
        imports_by_file[rel] = imports
    return nodes, defs_by_file, imports_by_file, trees


def _table_nodes():
    """One shape per table, built from the CREATE TABLE statements in the code
    (the schema only; never any rows)."""
    nodes = {}
    for rel in sorted(DATA_FILES):
        src = _read(rel)
        lines = _lines(src)
        for m in re.finditer(r"CREATE TABLE IF NOT EXISTS\s+(\w+)", src):
            table = m.group(1)
            nid = f"table:{table}"
            if nid in nodes:
                continue
            start = src.count("\n", 0, m.start()) + 1
            # Walk to the closing parenthesis of the column list.
            depth, i = 0, src.index("(", m.end())
            j = i
            while j < len(src):
                if src[j] == "(":
                    depth += 1
                elif src[j] == ")":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            sql = src[m.start():j + 1]
            sql = "\n".join(l.strip() if k == 0 else "    " + l.strip()
                            for k, l in enumerate(sql.split("\n")))
            sql = re.sub(r"\n\s+\)$", "\n)", sql)
            cols = [c.split()[0] for c in re.findall(r"^\s*(\w+\s+[A-Z]+[^\n,]*)", sql, re.M)
                    if c.split()[0].upper() not in ("CREATE",)]
            extra = []
            alter = re.search(r"for col in \[(.*?)\]:", src[m.end():], re.S)
            if alter and table == "reports":
                for c in re.findall(r"['\"](\w+) [A-Z]", alter.group(1)):
                    if c not in cols and c not in extra:
                        extra.append(c)
            code = sql + ";"
            if extra:
                code += ("\n\n-- Added later with ALTER TABLE ... ADD COLUMN, so older\n"
                         "-- databases pick up new fields without a migration tool:\n-- "
                         + ", ".join(extra))
            end = src.count("\n", 0, j) + 1
            nodes[nid] = {
                "id": nid, "layer": "storage", "kind": "table", "name": table,
                "title": f"{table} table", "file": rel, "start": start, "end": end,
                "lang": "sql", "code": code, "columns": cols + extra,
                "explain": TABLE_EXPLAIN.get(table, ""),
            }
    return nodes


def _template_ranges(rel, lines, spec):
    def find(marker, frm):
        for k in range(frm, len(lines)):
            if marker in lines[k]:
                return k
        return None

    s = find(spec["start"], 0)
    if s is None:
        return None
    s = max(0, s + spec.get("start_offset", 0))
    if "until" in spec:
        e = find(spec["until"], s + 1)
        e = (e - 1 + spec.get("until_offset", 0)) if e is not None else len(lines) - 1
        while e > s and not lines[e].strip():
            e -= 1
    elif "end" in spec:
        e = find(spec["end"], s)
        e = e if e is not None else s
    else:
        e = s
    return s + 1, e + 1


def _page_nodes():
    nodes = {}
    for page, meta in PAGES.items():
        rel = "templates/" + meta["template"]
        lines = _lines(_read(rel))
        for spec in PIECES.get(page, []):
            rng = _template_ranges(rel, lines, spec)
            if not rng:
                continue
            start, end = rng
            nid = f"piece:{page}:{spec['id']}"
            nodes[nid] = {
                "id": nid, "layer": spec.get("layer", "page"),
                "kind": "script" if spec.get("layer") == "browser" else "piece",
                "name": spec["id"], "title": spec["title"], "file": rel,
                "start": start, "end": end,
                "lang": "javascript" if spec.get("layer") == "browser" and spec.get("pure_js") else "django",
                "code": _snippet(lines, start, end), "page": page,
                "selector": spec.get("selector"), "explain": spec.get("explain", ""),
                "extra_edges": spec.get("edges", []),
            }
    # The tooltip glossary macro shared by the pages.
    rel = "templates/_tips.html"
    src = _read(rel)
    nodes["tpl:_tips.html"] = {
        "id": "tpl:_tips.html", "layer": "page", "kind": "macro", "name": "tip",
        "title": "tip() help bubbles", "file": rel, "start": 1, "end": len(_lines(src)),
        "lang": "django", "code": src, "page": None, "selector": ".tip",
        "explain": EXPLAIN.get("tpl:_tips.html", ""),
    }
    return nodes


def _js_nodes():
    nodes = {}
    for rel in JS_FILES:
        src = _read(rel)
        funcs = re.findall(r"^\s*function\s+(\w+)\s*\(", src, re.M)
        nid = f"js:{rel}"
        nodes[nid] = {
            "id": nid, "layer": "browser", "kind": "jsfile", "name": rel.split("/")[-1],
            "title": rel.split("/")[-1], "file": rel, "start": 1, "end": len(_lines(src)),
            "lang": "javascript", "code": src, "functions": funcs,
            "explain": EXPLAIN.get(nid, ""),
        }
    return nodes


@lru_cache(maxsize=1)
def build_graph():
    py, defs_by_file, imports_by_file, trees = _py_nodes()
    tables = _table_nodes()
    pieces = _page_nodes()
    js = _js_nodes()
    nodes = {**pieces, **js, **py, **tables}
    for ext in EXTERNALS:
        nodes[ext["id"]] = {**ext, "layer": "storage", "kind": "external", "start": None, "end": None}

    edges = {}

    def add(a, b, kind):
        if a in nodes and b in nodes and a != b:
            key = (a, b)
            if key in edges and edges[key] != kind:
                kinds = set(edges[key].split(" & ")) | {kind}
                edges[key] = " & ".join(sorted(kinds))
            else:
                edges[key] = kind

    routes = {n["name"]: nid for nid, n in py.items() if n.get("route")}
    route_patterns = [(_route_regex(py[nid]["route"]), nid) for nid in routes.values()]

    render_vars = {}   # page -> {route id: names it hands the template}

    # Python: function calls (resolved through local defs and `from utils.x import`)
    for rel, (tree, _lines_) in trees.items():
        scope = {**defs_by_file[rel], **imports_by_file[rel]}
        for item in tree.body:
            if not isinstance(item, ast.FunctionDef):
                continue
            src_id = f"py:{rel}:{item.name}"
            mod = nodes.get(f"py:{rel}:<module>")
            if mod:
                used = {n.id for st in item.body for n in ast.walk(st)
                        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
                if used & set(mod["names"]) - {"app"}:
                    add(src_id, mod["id"], "uses")
            for sub in (n for st in item.body for n in ast.walk(st)):
                if isinstance(sub, ast.Call):
                    f = sub.func
                    name = f.id if isinstance(f, ast.Name) else None
                    if name and name in scope:
                        add(src_id, scope[name], "calls")
                    if name == "render_template" and sub.args and isinstance(sub.args[0], ast.Constant):
                        tpl = sub.args[0].value
                        for page, meta in PAGES.items():
                            if meta["template"] == tpl:
                                add(src_id, f"piece:{page}:{PIECES[page][0]['id']}", "renders")
                                names = {k.arg for k in sub.keywords if k.arg}
                                render_vars.setdefault(page, {}).setdefault(src_id, set()).update(names)
                    if name == "redirect":
                        for c in ast.walk(sub):
                            if (isinstance(c, ast.Call) and isinstance(c.func, ast.Name)
                                    and c.func.id == "url_for" and c.args
                                    and isinstance(c.args[0], ast.Constant)
                                    and c.args[0].value in routes):
                                add(src_id, routes[c.args[0].value], "redirects to")
            # SQL: which tables does this function read or write?
            code = py[src_id]["code"]
            for verb, table in _TABLE_RE.findall(code):
                tid = f"table:{table}"
                if tid in nodes:
                    add(src_id, tid, "writes" if verb.split()[0].upper() in _WRITE_WORDS else "reads")
            for ext in EXTERNALS:
                if any(word in code for word in ext.get("detect", [])):
                    add(src_id, ext["id"], ext.get("verb", "uses"))

    # {% set r = report or {} %} makes r carry the route's data too.
    for page, by_route in render_vars.items():
        tpl_src = _read("templates/" + PAGES[page]["template"])
        for names in by_route.values():
            for alias, rhs in re.findall(r"\{%-?\s*set\s+(\w+)\s*=(.*?)%\}", tpl_src, re.S):
                if any(re.search(r"\b" + re.escape(v) + r"\b", rhs) for v in list(names)):
                    names.add(alias)

    for nid, n in py.items():
        if n["kind"] == "module":
            for ext in EXTERNALS:
                if any(word in n["code"] for word in ext.get("detect", [])):
                    add(nid, ext["id"], ext.get("verb", "uses"))

    # Templates and scripts: links, forms, fetch() calls, script tags, tip()s
    for nid, n in pieces.items():
        code = n["code"]
        for ep in re.findall(r"url_for\(\s*['\"](\w+)['\"]", code):
            if ep in routes:
                verb = "requests" if n["layer"] == "browser" else "links to"
                if re.search(r"<form[^>]*action=\"\{\{\s*url_for\(\s*['\"]" + ep, code):
                    verb = "submits to"
                add(nid, routes[ep], verb)
        for fname in re.findall(r"url_for\(\s*['\"]static['\"]\s*,\s*filename=['\"]([\w.]+\.js)['\"]", code):
            add(nid, f"js:static/{fname}", "loads")
        for lit in re.findall(r"[`'\"](/[^`'\"\s]*)[`'\"]", code):
            path = re.sub(r"\$\{[^}]+\}", "x", lit)
            for rx, rid in route_patterns:
                if rx.match(path):
                    add(nid, rid, "requests")
        if "tip(" in code:
            add(nid, "tpl:_tips.html", "uses")
        for js_id, j in js.items():
            for fn in j["functions"]:
                if re.search(r"\b" + fn + r"\s*\(", code):
                    add(nid, js_id, "calls")
        # Data: which route hands this piece the values in its {{ ... }} and {% ... %}?
        jinja = " ".join(re.findall(r"\{\{.*?\}\}|\{%.*?%\}", code, re.S))
        for rid, names in render_vars.get(n.get("page"), {}).items():
            if any(re.search(r"\b" + re.escape(v) + r"\b", jinja) for v in names):
                add(nid, rid, "gets its data from")
        for target, verb in n.pop("extra_edges", []):
            add(nid, target, verb)

    for nid, n in nodes.items():
        if not n.get("explain"):
            n["explain"] = EXPLAIN.get(nid) or _first_sentence(n.get("doc", "")) or _default_explain(n)

    return {
        "nodes": list(nodes.values()),
        "edges": [{"from": a, "to": b, "kind": k} for (a, b), k in edges.items()],
        "pages": {p: {"title": m["title"], "template": m["template"],
                      "route": routes.get(m["endpoint"]),
                      "pieces": [f"piece:{p}:{s['id']}" for s in PIECES.get(p, [])]}
                  for p, m in PAGES.items()},
    }


def _first_sentence(doc):
    doc = " ".join(doc.split())
    if not doc:
        return ""
    m = re.match(r"(.+?[.!?])(\s|$)", doc)
    return m.group(1) if m else doc


def _default_explain(n):
    if n["layer"] == "route":
        return f"Flask runs this when the browser asks for {n['route']}."
    if n["layer"] == "data":
        return f"Talks to the database ({n['file']})."
    if n["layer"] == "logic":
        return f"A helper in {n['file']}."
    return ""
