# AV Operations Console

A web application that combines an AV equipment inventory and a staff shift
schedule into one interface, restricts device control by user role, and generates
JSON control payloads for network connected AV hardware.

Submitted as the sample application for the Cloud and API Automation Developer
position.

## Running it

```bash
cd web_app
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5050

The app listens on port 5050 rather than the Flask default of 5000, because
current versions of macOS use port 5000 for the AirPlay Receiver service and
return HTTP 403. Set the `PORT` variable to use a different port.

## Accounts

| Username | Password | Role | Permissions |
|---|---|---|---|
| `mgr1` | `mgr123` | Manager | View data, send device commands |
| `tech1` | `tech123` | Technician | View data |

Both accounts are listed on the sign in page with a button that fills the form.
The account selector in the top bar switches between them without signing out.

## Source data

| File | Represents | Contents |
|---|---|---|
| `web_app/data/av_equipment_inventory.csv` | Spreadsheet A | 24 devices across 8 rooms |
| `web_app/data/staff_shift_schedules.csv` | Spreadsheet B | 10 shifts, 8 of them on the reporting date |

Both files are CSV and open in Excel or Google Sheets. `load_equipment()` and
`load_schedules()` in `app.py` are the only functions that read them, so moving
to the Google Sheets API means replacing those two functions.

## Features

The two sources are joined on the room column. The Schedules page shows which
technician is on duty for each device, and the dashboard reports how many devices
are in rooms with no one scheduled. Neither source contains that information on
its own.

The Equipment page lists all hardware with filters for type and status and a text
search across name, ID and room.

Device Control is available to managers. Selecting a device and a command builds
a payload:

```json
{
  "command": "set_input",
  "device": "PJ-001",
  "device_name": "Epson Projector 6000",
  "room": "Kimmel 905",
  "ip_address": "10.20.4.11",
  "requested_by": "mgr1",
  "timestamp": "2026-07-27T17:17:26Z",
  "value": "HDMI2"
}
```

The command list for each device comes from its `supported_commands` column, and
the server rejects any command outside that list. The payload is shown before it
is sent and can be copied or downloaded. Selecting the transmit option sends it by
HTTP POST and reports the status code returned.

Every command is written to `command_audit_log.jsonl` and listed on the Logs page.

## API

| Endpoint | Method | Access | Purpose |
|---|---|---|---|
| `/api/login` | POST | Public | Authenticate |
| `/api/logout` | POST | Public | End the session |
| `/api/session` | GET | Authenticated | Current user and permissions |
| `/api/equipment` | GET | Authenticated | Spreadsheet A |
| `/api/schedules` | GET | Authenticated | Spreadsheet B |
| `/api/operations` | GET | Authenticated | The joined view |
| `/api/summary` | GET | Authenticated | Dashboard counts |
| `/api/logs` | GET | Authenticated | Command history |
| `/api/command` | POST | Manager | Build and send a device command |

## Access control

Permissions are defined in a single `ROLE_PERMISSIONS` map and applied by the
`require_permission` decorator. The check runs on the server, so removing the
button from the page is not what prevents a technician from sending a command:

```console
$ curl -b technician_session -X POST localhost:5050/api/command \
    -H 'Content-Type: application/json' \
    -d '{"device_id":"PJ-001","command":"power_on"}'

{"error":"Forbidden.",
 "detail":"The Technician role does not have 'trigger_device_command' permission.",
 "required_permission":"trigger_device_command"}
```

Passwords are stored and compared as SHA-256 hashes using a constant time
comparison, and the hash is never sent to the client.

## Tests

```bash
cd web_app && python test_app.py          # 33 tests
cd apps_script_bonus && node test_code.js # 32 tests
```

The Python tests cover authentication, unauthenticated access, role permissions,
CSV parsing, the join, command validation and the audit log. They use the Flask
test client, so no server needs to be running.

Apps Script cannot execute outside Google, so `test_code.js` supplies stand-ins
for the Google services the script uses and runs the real functions from
`Code.gs` against the sample CSVs. This verifies the login, session, role and
payload logic. Deployment still needs to be confirmed in a Google account.

## Deployment

The application runs under gunicorn and includes a `Procfile` and `render.yaml`.

To deploy on Render: push the repository to GitHub, create a new Web Service,
point it at the repository, and Render will read `render.yaml`. Set `SECRET_KEY`
in the environment; sessions do not persist across restarts without it.

Note that the audit log is written to local disk, which is not persistent on most
free hosting tiers. A database would replace it in a real deployment.

## Testing each requirement

**Roles.** Sign in as `tech1`. Device Control shows a lock, and opening it
displays the 403 the API returns. Switch to `mgr1` using the account selector and
the page becomes available.

**Triggering a command.** As a manager, open Device Control, choose a device and
command, then press Send Command.

**Viewing the payload.** It appears in the JSON Payload Output panel and updates
as the selections change, before anything is sent. It is also recorded on the
Logs page.

## Other implementations

| Directory | Stack | Status |
|---|---|---|
| `web_app/` | Flask, REST API, HTML/CSS/JS | Main submission |
| `streamlit_app/` | Python, Streamlit | Working, tested with Streamlit's AppTest |
| `apps_script_bonus/` | Google Apps Script, Sheets | Logic tested, deployment not yet verified |

The Apps Script version enforces the same role check inside
`triggerDeviceCommand()`, so calling it from the browser console as a technician
is rejected.

## Production changes

Point the loader functions at the Google Sheets API instead of local CSV files,
and replace the test endpoint with each device's control URL. The join, access
control, payload construction and audit log are unaffected. Accounts would move
to NYU SSO or a staff directory, and `SECRET_KEY` would be set in the
environment.

## Files

```
web_app/
  app.py                     API, authentication, access control
  test_app.py                Test suite
  requirements.txt
  Procfile                   Deployment
  templates/                 Dashboard and sign in pages
  static/css/styles.css      Light and dark themes
  static/js/app.js           Front end
  static/img/                NYU torch mark
  data/                      The two source spreadsheets

apps_script_bonus/
  Code.gs                    Apps Script backend
  Index.html                 Apps Script front end
  test_code.js               Logic tests
  SETUP.md                   Deployment steps
  sample_data/               CSVs to import into Google Sheets

streamlit_app/               Streamlit implementation
render.yaml                  Deployment configuration
```

---

This is a student project built as a sample application for a job posting. It is
not affiliated with or endorsed by New York University. The NYU name and torch
mark are the property of New York University.
