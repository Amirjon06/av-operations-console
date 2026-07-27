/**
 * AV Operations Console, Google Apps Script version.
 *
 * Reads two tabs of a Google Sheet and serves a web app with role based access
 * control and JSON device control.
 *
 * Required sheet tabs:
 *   AV_Equipment_Inventory
 *     device_id | device_name | type | room | ip_address | status | supported_commands
 *   Staff_Shift_Schedules
 *     staff_id | name | role | room | shift_date | start_time | end_time
 *
 * Deployment steps are in SETUP.md.
 * Logic is covered by test_code.js, which runs with Node.
 */

const EQUIPMENT_SHEET_NAME = 'AV_Equipment_Inventory';
const SCHEDULE_SHEET_NAME = 'Staff_Shift_Schedules';
const SESSION_TTL_SECONDS = 6 * 60 * 60; // 6 hours

// Passwords are compared as SHA-256 hashes. In a real deployment these
// accounts would come from a staff directory or SSO rather than from code.
function hashPassword_(raw) {
  const digest = Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, raw, Utilities.Charset.UTF_8);
  return digest.map(function (b) { return ('0' + (b & 0xff).toString(16)).slice(-2); }).join('');
}

const USER_DB = {
  tech1: { passwordHash: hashPassword_('tech123'), role: 'Technician', displayName: 'Jessica Lee' },
  mgr1: { passwordHash: hashPassword_('mgr123'), role: 'Manager', displayName: 'Michael Chen' },
};

function doGet(e) {
  return HtmlService.createHtmlOutputFromFile('Index')
    .setTitle('AV Ops Console')
    .addMetaTag('viewport', 'width=device-width, initial-scale=1');
}

// Returns a session token held in the server side cache. The client only ever
// receives the token.
function login(username, password) {
  const user = USER_DB[username];
  if (!user || user.passwordHash !== hashPassword_(password)) {
    return { success: false, message: 'Invalid username or password.' };
  }
  const token = Utilities.getUuid();
  CacheService.getScriptCache().put(
    token,
    JSON.stringify({ username: username, role: user.role, displayName: user.displayName }),
    SESSION_TTL_SECONDS
  );
  return { success: true, token: token, role: user.role, displayName: user.displayName };
}

function getSession_(token) {
  const raw = CacheService.getScriptCache().get(token);
  if (!raw) return null;
  return JSON.parse(raw);
}

function requireRole_(token, role) {
  const session = getSession_(token);
  if (!session) throw new Error('Not authenticated. Please log in again.');
  if (role && session.role !== role) throw new Error('Forbidden: this action requires the ' + role + ' role.');
  return session;
}

// Data access. Read only, and requires a valid session.
function sheetToObjects_(sheetName) {
  const sheet = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(sheetName);
  if (!sheet) throw new Error('Sheet not found: ' + sheetName);
  const values = sheet.getDataRange().getValues();
  const headers = values.shift();
  return values.map(function (row) {
    const obj = {};
    headers.forEach(function (h, i) { obj[h] = row[i]; });
    return obj;
  });
}

function getEquipment(token) {
  requireRole_(token, null); // any signed in role may read
  return sheetToObjects_(EQUIPMENT_SHEET_NAME);
}

function getSchedules(token) {
  requireRole_(token, null);
  return sheetToObjects_(SCHEDULE_SHEET_NAME);
}

// Manager only. requireRole_ re-checks the role on the server, so calling this
// directly with google.script.run as a Technician is still rejected.
function triggerDeviceCommand(token, deviceId, command, value) {
  const session = requireRole_(token, 'Manager');

  const equipment = sheetToObjects_(EQUIPMENT_SHEET_NAME);
  const device = equipment.filter(function (d) { return d.device_id === deviceId; })[0];
  if (!device) throw new Error('Unknown device: ' + deviceId);

  const payload = {
    command: command,
    device: deviceId,
    ip_address: device.ip_address,
    issued_by: session.username,
    timestamp: new Date().toISOString(),
  };
  if (value !== null && value !== undefined && value !== '') payload.value = value;

  // Test endpoint. Replace with the device control URL in production.
  let httpStatus = null;
  try {
    const response = UrlFetchApp.fetch('https://httpbin.org/post', {
      method: 'post',
      contentType: 'application/json',
      payload: JSON.stringify(payload),
      muteHttpExceptions: true,
    });
    httpStatus = response.getResponseCode();
  } catch (err) {
    httpStatus = 'unreachable';
  }

  return { payload: payload, httpStatus: httpStatus };
}
