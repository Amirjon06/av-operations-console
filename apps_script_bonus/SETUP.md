# Apps Script version

A second implementation of the same application, built on Google Sheets and Apps
Script. The main submission is the Flask app in `../web_app`.

The logic in `Code.gs` is covered by `test_code.js`, which runs under Node and
supplies stand-ins for the Google services the script uses:

```bash
node test_code.js
```

Deployment has not been verified, since that requires a Google account. The steps
below take about five minutes.

## 1. Create the spreadsheet

1. Create a new Google Sheet.
2. Rename the first tab to `AV_Equipment_Inventory` and import
   `sample_data/AV_Equipment_Inventory.csv` using File > Import > Upload. Keep
   the header row.
3. Add a second tab named `Staff_Shift_Schedules` and import
   `sample_data/Staff_Shift_Schedules.csv` the same way.

Both tab names must match exactly, since `Code.gs` looks them up by name.

## 2. Add the script

1. In the spreadsheet, open Extensions > Apps Script.
2. Replace the contents of `Code.gs` with this folder's `Code.gs`.
3. Add an HTML file named `Index` and paste in this folder's `Index.html`.
4. Save.

## 3. Deploy

1. Deploy > New deployment.
2. Type: Web app.
3. Execute as: Me. Who has access: Anyone with the link, or restrict to your
   organisation.
4. Deploy, approve the requested permissions, and copy the URL.

The script needs permission to read the spreadsheet and to make external requests
through `UrlFetchApp`.

## 4. Check the roles

Sign in with `tech1` / `tech123` or `mgr1` / `mgr123`.

A technician sees the Equipment Inventory and Staff Schedules tabs. A manager
also sees Trigger Device Command, which builds a JSON payload, posts it to a test
endpoint and reports the status code.

## Access control

`triggerDeviceCommand()` calls `requireRole_(token, 'Manager')` before doing
anything, so calling it directly from the browser console as a technician returns
an error rather than a payload. Passwords are compared as SHA-256 hashes.
