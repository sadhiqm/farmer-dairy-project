// Client-side checks that mirror backend/app/account_rules.py, so forms can explain a problem before
// submitting. The server stays the authority and repeats every check.

const GUESSABLE_PINS = new Set(['1234', '4321', '0123', '9876']);

export function normalizeMobile(raw) {
  let digits = String(raw || '').replace(/\D/g, '');
  if (digits.length === 12 && digits.startsWith('91')) digits = digits.slice(2);
  else if (digits.length === 11 && digits.startsWith('0')) digits = digits.slice(1);
  return /^[6-9]\d{9}$/.test(digits) ? digits : null;
}

export function mobileError(raw) {
  return normalizeMobile(raw) ? '' : 'Enter a valid 10-digit mobile number (starting with 6, 7, 8 or 9).';
}

export function pinError(pin) {
  if (!/^\d{4}$/.test(pin || '')) return 'PIN must be exactly 4 digits.';
  if (new Set(pin).size === 1 || GUESSABLE_PINS.has(pin)) return 'Choose a less guessable PIN (not 1111, 1234, ...).';
  return '';
}

export function ifscError(value) {
  const v = String(value || '').replace(/\s/g, '').toUpperCase();
  return !v || /^[A-Z]{4}0[A-Z0-9]{6}$/.test(v) ? '' : 'IFSC code must look like SBIN0001234.';
}

export function bankAccountError(value) {
  const v = String(value || '').replace(/\s/g, '');
  return !v || /^\d{9,18}$/.test(v) ? '' : 'Bank account number must be 9 to 18 digits.';
}

export function postalPinError(value) {
  const v = String(value || '').replace(/\s/g, '');
  return !v || /^[1-9]\d{5}$/.test(v) ? '' : 'Postal PIN code must be 6 digits.';
}

export function usernameError(value) {
  return /^[a-z0-9][a-z0-9._-]{2,49}$/.test(String(value || '').trim().toLowerCase())
    ? '' : 'Username: 3-50 letters, digits, dot, dash or underscore.';
}

export function emailError(value) {
  return /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(String(value || '').trim()) ? '' : 'Enter a valid email address.';
}

export function passwordError(password, username = '') {
  const p = password || '';
  if (p.length < 8 || p.length > 128) return 'Password must be 8 to 128 characters.';
  if (!/[A-Za-z]/.test(p) || !/\d/.test(p)) return 'Password must contain a letter and a digit.';
  if (username && p.toLowerCase().includes(username.trim().toLowerCase())) return 'Password must not contain the username.';
  return '';
}

function randomInt(max) {
  const buf = new Uint32Array(1);
  window.crypto.getRandomValues(buf);
  return buf[0] % max;
}

// Random 4-digit PIN that passes pinError (crypto-backed, never a guessable pattern).
export function generatePin() {
  for (;;) {
    const pin = String(randomInt(10000)).padStart(4, '0');
    if (!pinError(pin)) return pin;
  }
}

// Readable temporary password: 4 letters + 4 digits (no look-alike characters).
export function generatePassword() {
  const letters = 'abcdefghjkmnpqrstuvwxyz';
  let out = '';
  for (let i = 0; i < 4; i += 1) out += letters[randomInt(letters.length)];
  for (let i = 0; i < 4; i += 1) out += String(randomInt(10));
  return out.charAt(0).toUpperCase() + out.slice(1);
}

export function firstError(...messages) {
  return messages.find(Boolean) || '';
}

// "Change your default password" reminder, set at login and cleared once the password is changed.
export const PASSWORD_WARNING_KEY = 'dairysathi_pw_warning';
export const PASSWORD_CHANGED_EVENT = 'dairysathi:password-changed';

export function hasPasswordWarning() {
  try { return localStorage.getItem(PASSWORD_WARNING_KEY) === '1'; } catch { return false; }
}

export function clearPasswordWarning() {
  try { localStorage.removeItem(PASSWORD_WARNING_KEY); } catch { /* ignore */ }
  window.dispatchEvent(new Event(PASSWORD_CHANGED_EVENT));
}
