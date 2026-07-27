"""
AV Operations Console.

Flask backend serving a JSON API over two data sources, an AV equipment
inventory and a staff shift schedule, with role based access control.

Roles:
    Technician  read all data
    Manager     read all data and send device commands

Access control is applied server side by the require_permission decorator.

Run:    python app.py
Tests:  python test_app.py
"""

import csv
import hashlib
import hmac
import json
import os
import secrets
from datetime import datetime, timezone
from functools import wraps

from flask import Flask, jsonify, redirect, render_template, request, session, url_for

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
AUDIT_LOG_PATH = os.path.join(BASE_DIR, "command_audit_log.jsonl")

# Test endpoint used in place of real hardware. In production this is the
# device control URL, for example http://10.20.4.11/api/command
TEST_ENDPOINT = "https://httpbin.org/post"

app = Flask(__name__)
# Set SECRET_KEY in the environment when deploying. The random fallback means
# sessions do not survive a restart.
app.secret_key = os.environ.get("SECRET_KEY", secrets.token_hex(32))


# ---------------------------------------------------------------------------
# Authentication and authorisation
# ---------------------------------------------------------------------------

def hash_password(raw: str) -> str:
    """Return the SHA-256 hash of a password. Plaintext is never stored."""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


USERS = {
    "tech1": {
        "password_hash": hash_password("tech123"),
        "role": "Technician",
        "display_name": "Jessica Lee",
        "initials": "JL",
    },
    "mgr1": {
        "password_hash": hash_password("mgr123"),
        "role": "Manager",
        "display_name": "Michael Chen",
        "initials": "MC",
    },
}

# Permissions granted to each role.
ROLE_PERMISSIONS = {
    "Technician": {"view_data"},
    "Manager": {"view_data", "trigger_device_command"},
}


def permissions_for(role: str) -> set:
    """Permissions granted to a role. Unknown roles get nothing."""
    return ROLE_PERMISSIONS.get(role, set())


def can(role: str, permission: str) -> bool:
    """True if the role is allowed to perform the action."""
    return permission in permissions_for(role)


def current_user():
    username = session.get("username")
    return USERS.get(username) if username else None


def require_login(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            return jsonify({"error": "Authentication required."}), 401
        return fn(*args, **kwargs)
    return wrapper


def require_permission(permission: str):
    """Return 403 unless the signed in user's role grants the permission."""
    def decorator(fn):
        @wraps(fn)
        @require_login
        def wrapper(*args, **kwargs):
            user = current_user()
            if not can(user["role"], permission):
                return jsonify({
                    "error": "Forbidden.",
                    "detail": f"The {user['role']} role does not have '{permission}' permission.",
                    "required_permission": permission,
                }), 403
            return fn(*args, **kwargs)
        return wrapper
    return decorator


# ---------------------------------------------------------------------------
# Data access. These functions are the only place the source files are read.
# ---------------------------------------------------------------------------

def load_csv(filename: str):
    """Read a source spreadsheet into a list of dicts."""
    with open(os.path.join(DATA_DIR, filename), newline="") as f:
        return list(csv.DictReader(f))


def load_equipment():
    """Spreadsheet A. supported_commands is one comma separated cell in the
    sheet and is split into a list here."""
    rows = load_csv("av_equipment_inventory.csv")
    for row in rows:
        row["supported_commands"] = [
            c.strip() for c in row["supported_commands"].split(",") if c.strip()
        ]
    return rows


def load_schedules():
    """Spreadsheet B."""
    return load_csv("staff_shift_schedules.csv")


def build_operations_view(on_date: str):
    """Join equipment to staff shifts on room for the given date."""
    equipment = load_equipment()
    shifts = [s for s in load_schedules() if s["shift_date"] == on_date]
    by_room = {}
    for shift in shifts:
        by_room.setdefault(shift["room"], []).append(shift)

    rows = []
    for device in equipment:
        staff = by_room.get(device["room"], [])
        primary = staff[0] if staff else None
        rows.append({
            **device,
            "staff_on_duty": primary["name"] if primary else "No one scheduled",
            "staff_role": primary["role"] if primary else "Unassigned",
            "shift": (f"{primary['start_time']} – {primary['end_time']}" if primary else "—"),
            "covered": bool(primary),
        })
    return rows


def build_summary(on_date: str):
    equipment = load_equipment()
    shifts = [s for s in load_schedules() if s["shift_date"] == on_date]
    rooms = {d["room"] for d in equipment}
    active_rooms = {d["room"] for d in equipment if d["status"] == "Online"}
    ops = build_operations_view(on_date)
    return {
        "total_equipment": len(equipment),
        "total_rooms": len(rooms),
        "active_rooms": len(active_rooms),
        "shifts_today": len(shifts),
        "alerts": sum(1 for d in equipment if d["status"] == "Offline"),
        "uncovered_devices": sum(1 for r in ops if not r["covered"]),
        "uncovered_rooms": sorted({r["room"] for r in ops if not r["covered"]}),
    }


# ---------------------------------------------------------------------------
# Audit log. Each command is appended as one JSON object per line.
# ---------------------------------------------------------------------------

def append_audit(entry: dict) -> None:
    try:
        with open(AUDIT_LOG_PATH, "a") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError:
        pass  # a read only filesystem should not fail the command


def read_audit(limit: int = 50):
    if not os.path.exists(AUDIT_LOG_PATH):
        return []
    try:
        with open(AUDIT_LOG_PATH) as f:
            entries = [json.loads(line) for line in f if line.strip()]
        return list(reversed(entries))[:limit]
    except (OSError, json.JSONDecodeError):
        return []


# ---------------------------------------------------------------------------
# Pages
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    if not current_user():
        return redirect(url_for("login_page"))
    return render_template("index.html")


@app.route("/login")
def login_page():
    if current_user():
        return redirect(url_for("index"))
    return render_template("login.html")


# ---------------------------------------------------------------------------
# Auth API
# ---------------------------------------------------------------------------

@app.post("/api/login")
def api_login():
    body = request.get_json(silent=True) or {}
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    user = USERS.get(username)

    # compare_digest avoids leaking timing information.
    if not user or not hmac.compare_digest(user["password_hash"], hash_password(password)):
        return jsonify({"error": "Invalid username or password."}), 401

    session["username"] = username
    return jsonify({"ok": True, "user": public_user(username, user)})


@app.post("/api/logout")
def api_logout():
    session.clear()
    return jsonify({"ok": True})


def public_user(username: str, user: dict) -> dict:
    """Build the user object sent to the client. Excludes the password hash."""
    return {
        "username": username,
        "display_name": user["display_name"],
        "initials": user["initials"],
        "role": user["role"],
        "permissions": sorted(permissions_for(user["role"])),
    }


@app.get("/api/session")
@require_login
def api_session():
    username = session["username"]
    return jsonify({"user": public_user(username, USERS[username])})


# ---------------------------------------------------------------------------
# Data API (any authenticated role)
# ---------------------------------------------------------------------------

DEFAULT_DATE = "2026-07-27"


@app.get("/api/equipment")
@require_login
def api_equipment():
    return jsonify({"equipment": load_equipment()})


@app.get("/api/schedules")
@require_login
def api_schedules():
    return jsonify({"schedules": load_schedules()})


@app.get("/api/operations")
@require_login
def api_operations():
    on_date = request.args.get("date", DEFAULT_DATE)
    return jsonify({"date": on_date, "operations": build_operations_view(on_date)})


@app.get("/api/summary")
@require_login
def api_summary():
    on_date = request.args.get("date", DEFAULT_DATE)
    return jsonify(build_summary(on_date))


@app.get("/api/logs")
@require_login
def api_logs():
    return jsonify({"logs": read_audit()})


# ---------------------------------------------------------------------------
# Device control (Manager only)
# ---------------------------------------------------------------------------

@app.post("/api/command")
@require_permission("trigger_device_command")
def api_command():
    """Build a JSON control payload for a device and optionally send it.

    The command is checked against the device's supported_commands column, so an
    unsupported command is rejected with 400 before anything is sent.
    """
    body = request.get_json(silent=True) or {}
    device_id = body.get("device_id")
    command = body.get("command")
    value = body.get("value")
    send_live = bool(body.get("send_live"))

    device = next((d for d in load_equipment() if d["device_id"] == device_id), None)
    if not device:
        return jsonify({"error": f"Unknown device: {device_id}"}), 404
    if command not in device["supported_commands"]:
        return jsonify({
            "error": f"{device_id} does not support '{command}'.",
            "supported_commands": device["supported_commands"],
        }), 400

    user = current_user()
    payload = {
        "command": command,
        "device": device_id,
        "device_name": device["device_name"],
        "room": device["room"],
        "ip_address": device["ip_address"],
        "requested_by": session["username"],
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if value not in (None, ""):
        payload["value"] = value

    result = {"payload": payload, "transmitted": False, "http_status": None, "response": None}

    if send_live and HAS_REQUESTS:
        try:
            resp = requests.post(TEST_ENDPOINT, json=payload, timeout=6)
            result["transmitted"] = True
            result["http_status"] = resp.status_code
            result["response"] = resp.text[:1500]
        except Exception as exc:  # a network failure should not return a 500
            result["error"] = f"Could not reach endpoint: {exc}"

    append_audit({
        "timestamp": payload["timestamp"],
        "user": session["username"],
        "role": user["role"],
        "device": device_id,
        "command": command,
        "payload": payload,
        "http_status": result["http_status"],
    })

    return jsonify(result)


if __name__ == "__main__":
    # Port 5050 rather than Flask's usual 5000: on recent macOS the AirPlay
    # Receiver service binds 5000 and answers with HTTP 403, which looks like an
    # application bug. Override with PORT=... if 5050 is taken too.
    port = int(os.environ.get("PORT", 5050))
    print(f"\n  AV Operations Console running at  http://127.0.0.1:{port}\n")
    app.run(host="127.0.0.1", port=port, debug=False)
