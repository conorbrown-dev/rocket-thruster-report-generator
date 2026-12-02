"""Upload report files to a SharePoint document library via Microsoft Graph.

Auth is app-only (client credentials): the app authenticates as itself using a
registered Azure AD application, independent of the signed-in user. All settings
come from environment variables so nothing site-specific is hard-coded:

    SHAREPOINT_TENANT_ID       Azure AD tenant (directory) ID
    SHAREPOINT_CLIENT_ID       App registration (client) ID
    SHAREPOINT_CLIENT_SECRET   App registration client secret value
    SHAREPOINT_SITE_URL        Full site URL, e.g.
                               https://contoso.sharepoint.com/sites/ThrusterReports
    SHAREPOINT_LIBRARY         (optional) Document library display name.
                               Defaults to the site's default library ("Documents").
    SHAREPOINT_BASE_FOLDER     (optional) Root folder for reports.
                               Defaults to "Thruster_Reports".

If the required variables are unset, save_report_to_sharepoint() returns
(False, reason) without raising, so report creation still succeeds (the record
is in the database) and the caller can surface a warning.
"""

import os
import urllib.parse

import requests

GRAPH = "https://graph.microsoft.com/v1.0"
_SCOPE = ["https://graph.microsoft.com/.default"]

_DEFAULT_BASE_FOLDER = "Thruster_Reports"
_SIMPLE_UPLOAD_LIMIT = 4 * 1024 * 1024      # <= 4 MB: single PUT; larger: upload session
_CHUNK = 5 * 1024 * 1024                     # upload-session chunk size (multiple of 320 KiB)
_TIMEOUT = 60

# msal caches tokens in-memory; keep the app across requests so we reuse them.
_token_app = None


class SharePointError(Exception):
    pass


# Friendly hints for the two ways a Sites.Selected misconfiguration shows up as a 403.
_SITE_403_HINT = (
    "access denied resolving the site. The app registration authenticated, but is "
    "not authorized for this site. If it uses the Sites.Selected permission, an admin "
    "must also grant it access to this specific site (Graph POST "
    "/sites/{id}/permissions with role 'write', or Grant-PnPAzureADAppSitePermission). "
    "Verify SHAREPOINT_CLIENT_ID points at the registration that holds the grant."
)
_WRITE_403_HINT = (
    "access denied writing to the site. The app can reach the site but was refused a "
    "write. This usually means the Sites.Selected grant is read-only — an admin must "
    "re-grant with the 'write' role (Graph POST /sites/{id}/permissions with role "
    "'write', or Grant-PnPAzureADAppSitePermission -Permissions Write)."
)


def _raise_for_status(resp, hint=None):
    """Like Response.raise_for_status, but turn a 403 into a friendly SharePointError."""
    if resp.status_code == 403 and hint:
        raise SharePointError("%s Graph said: %s" % (
            hint, _http_error_detail_from_response(resp)))
    resp.raise_for_status()


def _config():
    return {
        "tenant_id": os.environ.get("SHAREPOINT_TENANT_ID"),
        "client_id": os.environ.get("SHAREPOINT_CLIENT_ID"),
        "client_secret": os.environ.get("SHAREPOINT_CLIENT_SECRET"),
        "site_url": os.environ.get("SHAREPOINT_SITE_URL"),
        "library": os.environ.get("SHAREPOINT_LIBRARY"),
        "base_folder": os.environ.get("SHAREPOINT_BASE_FOLDER", _DEFAULT_BASE_FOLDER),
    }


def _missing_config(cfg):
    return [k for k in ("tenant_id", "client_id", "client_secret", "site_url") if not cfg[k]]


def _encode(path):
    """URL-encode a drive-relative path, preserving the folder separators."""
    return urllib.parse.quote(path, safe="/")


def _get_token(cfg):
    global _token_app
    import msal
    if _token_app is None:
        _token_app = msal.ConfidentialClientApplication(
            client_id=cfg["client_id"],
            authority=f"https://login.microsoftonline.com/{cfg['tenant_id']}",
            client_credential=cfg["client_secret"],
        )
    result = _token_app.acquire_token_silent(_SCOPE, account=None)
    if not result:
        result = _token_app.acquire_token_for_client(scopes=_SCOPE)
    if "access_token" not in result:
        raise SharePointError(result.get("error_description") or "could not acquire access token")
    return result["access_token"]


def _resolve_site_id(session, site_url):
    parsed = urllib.parse.urlparse(site_url)
    if not parsed.netloc or not parsed.path:
        raise SharePointError(f"invalid SHAREPOINT_SITE_URL: {site_url!r}")
    r = session.get(f"{GRAPH}/sites/{parsed.netloc}:{parsed.path}", timeout=_TIMEOUT)
    _raise_for_status(r, _SITE_403_HINT)
    return r.json()["id"]


def _resolve_drive_id(session, site_id, library):
    if not library:
        r = session.get(f"{GRAPH}/sites/{site_id}/drive", timeout=_TIMEOUT)
        r.raise_for_status()
        return r.json()["id"]
    r = session.get(f"{GRAPH}/sites/{site_id}/drives", timeout=_TIMEOUT)
    r.raise_for_status()
    for d in r.json().get("value", []):
        if d.get("name", "").lower() == library.lower():
            return d["id"]
    raise SharePointError(f"document library {library!r} not found on site")


def _ensure_folder(session, drive_id, path):
    """Create the drive-relative folder path, one segment at a time (idempotent)."""
    check = session.get(f"{GRAPH}/drives/{drive_id}/root:/{_encode(path)}", timeout=_TIMEOUT)
    if check.status_code == 200:
        return
    parent, _, name = path.rpartition("/")
    if parent:
        _ensure_folder(session, drive_id, parent)
        create_url = f"{GRAPH}/drives/{drive_id}/root:/{_encode(parent)}:/children"
    else:
        create_url = f"{GRAPH}/drives/{drive_id}/root/children"
    r = session.post(create_url, timeout=_TIMEOUT, json={
        "name": name,
        "folder": {},
        "@microsoft.graph.conflictBehavior": "fail",
    })
    if r.status_code == 409:      # created concurrently — fine
        return
    _raise_for_status(r, _WRITE_403_HINT)


def _upload_file(session, drive_id, folder_path, name, data):
    item_path = f"{folder_path}/{name}"
    if len(data) <= _SIMPLE_UPLOAD_LIMIT:
        r = session.put(
            f"{GRAPH}/drives/{drive_id}/root:/{_encode(item_path)}:/content",
            data=data,
            headers={"Content-Type": "application/octet-stream"},
            timeout=_TIMEOUT,
        )
        _raise_for_status(r, _WRITE_403_HINT)
        return r.json().get("webUrl")

    # Large file: resumable upload session. The returned uploadUrl is pre-authorized,
    # so chunk PUTs must NOT carry the Authorization header.
    created = session.post(
        f"{GRAPH}/drives/{drive_id}/root:/{_encode(item_path)}:/createUploadSession",
        json={"item": {"@microsoft.graph.conflictBehavior": "replace"}},
        timeout=_TIMEOUT,
    )
    _raise_for_status(created, _WRITE_403_HINT)
    upload_url = created.json()["uploadUrl"]
    size = len(data)
    web_url = None
    for start in range(0, size, _CHUNK):
        end = min(start + _CHUNK, size) - 1
        chunk = data[start:end + 1]
        resp = requests.put(upload_url, data=chunk, timeout=_TIMEOUT, headers={
            "Content-Length": str(len(chunk)),
            "Content-Range": f"bytes {start}-{end}/{size}",
        })
        resp.raise_for_status()
        if resp.status_code in (200, 201):
            web_url = resp.json().get("webUrl")
    return web_url


def save_report_to_sharepoint(files, location, report_number):
    """Upload report files to SharePoint under {base}/{location}/{report_number}/.

    `files` is an iterable of (filename, bytes); entries with falsy bytes are skipped.
    Returns (True, folder_or_file_url) on success or (False, reason) on failure.
    Never raises — the caller decides how to surface a failure.
    """
    cfg = _config()
    missing = _missing_config(cfg)
    if missing:
        return False, "SharePoint is not configured (missing: %s)" % ", ".join(
            "SHAREPOINT_" + m.upper() for m in missing
        )

    stage = "starting"
    try:
        session = requests.Session()
        session.headers["Authorization"] = f"Bearer {_get_token(cfg)}"

        stage = "resolving site %r" % cfg["site_url"]
        site_id = _resolve_site_id(session, cfg["site_url"])

        stage = "resolving document library %r" % (cfg["library"] or "(default)")
        drive_id = _resolve_drive_id(session, site_id, cfg["library"])

        loc = (location or "Unknown").strip() or "Unknown"
        folder_path = "/".join(p for p in (cfg["base_folder"], loc, report_number) if p)
        stage = "creating folder %r" % folder_path
        _ensure_folder(session, drive_id, folder_path)

        first_url = None
        for name, data in files:
            if not data:
                continue
            stage = "uploading %r" % name
            url = _upload_file(session, drive_id, folder_path, name, data)
            first_url = first_url or url
        return True, first_url or folder_path
    except requests.HTTPError as e:
        return False, f"Graph API error while {stage}: {_http_error_detail(e)}"
    except SharePointError as e:
        return False, f"SharePoint error while {stage}: {e}"
    except Exception as e:
        return False, f"Unexpected error while {stage}: {e}"


def delete_report_from_sharepoint(location, report_number):
    """Delete a report's folder — {base}/{location}/{report_number}/ and everything
    inside it — from SharePoint. Graph removes a folder's contents with it.

    Returns (True, info) on success, including when the folder was already absent,
    or (False, reason) on failure. Never raises — the caller decides how to surface it.
    """
    cfg = _config()
    missing = _missing_config(cfg)
    if missing:
        return False, "SharePoint is not configured (missing: %s)" % ", ".join(
            "SHAREPOINT_" + m.upper() for m in missing
        )
    if not report_number:
        return False, "no report number given to locate the SharePoint folder"

    stage = "starting"
    try:
        session = requests.Session()
        session.headers["Authorization"] = f"Bearer {_get_token(cfg)}"

        stage = "resolving site %r" % cfg["site_url"]
        site_id = _resolve_site_id(session, cfg["site_url"])

        stage = "resolving document library %r" % (cfg["library"] or "(default)")
        drive_id = _resolve_drive_id(session, site_id, cfg["library"])

        loc = (location or "Unknown").strip() or "Unknown"
        folder_path = "/".join(p for p in (cfg["base_folder"], loc, report_number) if p)
        stage = "deleting folder %r" % folder_path
        r = session.delete(
            f"{GRAPH}/drives/{drive_id}/root:/{_encode(folder_path)}", timeout=_TIMEOUT
        )
        if r.status_code == 404:
            return True, "folder %r was already absent" % folder_path
        _raise_for_status(r, _WRITE_403_HINT)
        return True, folder_path
    except requests.HTTPError as e:
        return False, f"Graph API error while {stage}: {_http_error_detail(e)}"
    except SharePointError as e:
        return False, f"SharePoint error while {stage}: {e}"
    except Exception as e:
        return False, f"Unexpected error while {stage}: {e}"


def _http_error_detail(e):
    """Build a diagnostic string from an HTTPError: status, Graph error code, message."""
    if e.response is None:
        return str(e)
    return _http_error_detail_from_response(e.response)


def _http_error_detail_from_response(resp):
    """Build a diagnostic string from a response: status, Graph error code, message."""
    code = message = None
    try:
        err = resp.json().get("error", {})
        code = err.get("code")
        message = err.get("message")
        # Graph often nests the real cause under error.innerError.
        inner = err.get("innerError", {})
        message = message or inner.get("message")
    except ValueError:
        message = (resp.text or "").strip()[:300]
    parts = [f"HTTP {resp.status_code}"]
    if code:
        parts.append(code)
    parts.append(message or str(e))
    return " — ".join(parts)
