# AV Operations Console

Sample app for the Cloud and API Automation Developer position.

Combines an AV equipment inventory and a staff shift schedule into one interface,
restricts device control by role, and generates JSON payloads for AV hardware.

## Run it

```bash
cd web_app
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5050

Port 5050 instead of 5000 because macOS uses 5000 for AirPlay and returns a 403.

## Accounts

| Username | Password | Role | Can do |
|---|---|---|---|
| `mgr1` | `mgr123` | Manager | View data, send device commands |
| `tech1` | `tech123` | Technician | View data only |

Both are listed on the sign in page. The selector in the top bar switches between
them.

## Data

The two spreadsheets are CSV files in `web_app/data/`. 24 devices across 8 rooms,
and 10 staff shifts. `load_equipment()` and `load_schedules()` in `app.py` are the
only functions that read them, so switching to the Google Sheets API means
replacing those two.

## How to check the requirements

**Roles.** Sign in as `tech1`. Device Control is locked, and opening it shows the
403 the server returns. Switch to `mgr1` and it unlocks.

**Trigger a command.** As a manager, open Device Control, pick a device and a
command, press Send Command.

**See the payload.** It shows in the JSON Payload Output panel next to the
builder and updates as you change the dropdowns. It also gets logged.

```json
{
  "command": "set_input",
  "device": "PJ-001",
  "room": "Kimmel 905",
  "ip_address": "10.20.4.11",
  "requested_by": "mgr1",
  "timestamp": "2026-07-27T17:17:26Z",
  "value": "HDMI2"
}
```

Each device only offers the commands in its `supported_commands` column, and the
server rejects anything outside that list.

## Access control

Permissions live in one `ROLE_PERMISSIONS` map and are applied by the
`require_permission` decorator on the API. It is not just a hidden button:

```console
$ curl -b technician_session -X POST localhost:5050/api/command \
    -d '{"device_id":"PJ-001","command":"power_on"}'

{"error":"Forbidden.",
 "detail":"The Technician role does not have 'trigger_device_command' permission.",
 "required_permission":"trigger_device_command"}
```

Passwords are SHA-256 hashed and compared in constant time.

## Tests

```bash
cd web_app && python test_app.py           # 33 tests
cd apps_script_bonus && node test_code.js  # 32 tests
```

Apps Script can't run outside Google, so `test_code.js` mocks the Google services
and runs the real functions from `Code.gs`.

## Layout

```
web_app/            Flask API and front end (main submission)
apps_script_bonus/  Google Apps Script version
streamlit_app/      Earlier Streamlit version
```

The Apps Script version does the same role check inside `triggerDeviceCommand()`.
Its logic is tested but I have not deployed it to a Google account yet.

---

Student project built for a job application. Not affiliated with NYU. The NYU
name and torch mark belong to New York University.
