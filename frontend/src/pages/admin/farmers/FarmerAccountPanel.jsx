import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../../../services/api';
import {
  bankAccountError, firstError, generatePin, ifscError, mobileError, pinError, postalPinError,
} from '../../../lib/accountRules';

const box = { marginTop: '1rem', padding: '0.9rem', border: '1px solid var(--border)', borderRadius: 8, backgroundColor: 'var(--bg-page)' };
const small = { minHeight: 36, padding: '0.3rem 0.75rem', fontSize: '0.8rem' };
const note = (bg, fg) => ({ padding: '0.6rem 0.75rem', borderRadius: 6, backgroundColor: bg, color: fg, fontSize: '0.82rem', marginBottom: '0.6rem' });
const okNote = note('var(--status-settled-bg)', 'var(--status-settled)');
const errNote = note('var(--status-overdue-bg)', 'var(--status-overdue)');

function Field({ label, children }) {
  return (
    <label style={{ display: 'block', fontSize: '0.78rem', fontWeight: 600 }}>
      {label}
      <div style={{ marginTop: 3 }}>{children}</div>
    </label>
  );
}

// Account actions for one farmer: edit details, reset PIN, deactivate / reactivate, delete.
// Deactivation is only offered once every litre is billed and every bill is paid or cancelled.
export function FarmerAccountPanel({ farmer, canDelete, onChanged }) {
  const [mode, setMode] = useState(null); // null | edit | pin | deactivate | reactivate | delete
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [clearance, setClearance] = useState(null);
  const [form, setForm] = useState({});
  const [pin, setPin] = useState('');
  const [confirmText, setConfirmText] = useState('');

  const open = async (next) => {
    setMode(next);
    setError('');
    setMessage('');
    setConfirmText('');
    setClearance(null);
    if (next === 'edit') {
      setForm({
        full_name: farmer.full_name || '', phone: farmer.phone || '', village: farmer.village || '',
        pin_code: farmer.pin_code || '', bank_account_no: farmer.bank_account_no || '',
        ifsc_code: farmer.ifsc_code || '', sms_enabled: farmer.sms_enabled !== false,
      });
    }
    if (next === 'pin') setPin(generatePin());
    if (next === 'deactivate' || next === 'delete') {
      try {
        setClearance(await api.getFarmerClearance(farmer.id));
      } catch (err) {
        setError(err.message);
      }
    }
  };

  const run = async (action, successText) => {
    setBusy(true);
    setError('');
    try {
      const result = await action();
      setMessage(successText(result));
      return result;
    } catch (err) {
      setError(err.message);
      return undefined;
    } finally {
      setBusy(false);
    }
  };

  const saveEdit = async (e) => {
    e.preventDefault();
    const problem = firstError(
      form.full_name.trim() ? '' : 'Full name is required.',
      form.village.trim() ? '' : 'Village is required.',
      mobileError(form.phone), postalPinError(form.pin_code), bankAccountError(form.bank_account_no), ifscError(form.ifsc_code),
    );
    if (problem) { setError(problem); return; }
    const updated = await run(() => api.updateFarmer(farmer.id, form), () => 'Details saved.');
    if (updated) { onChanged(updated); setMode(null); }
  };

  const savePin = async () => {
    const problem = pinError(pin);
    if (problem) { setError(problem); return; }
    const done = await run(() => api.resetFarmerPin(farmer.id, pin), () => `New PIN ${pin} is active. Share it with ${farmer.full_name}; the old PIN no longer works.`);
    if (done) setMode('pin-done');
  };

  const setActive = async (isActive) => {
    const updated = await run(() => api.updateFarmer(farmer.id, { is_active: isActive }),
      () => (isActive ? 'Farmer reactivated. They can log in again with their PIN.' : 'Farmer deactivated.'));
    if (updated) { onChanged(updated); setMode(null); }
  };

  const remove = async () => {
    const done = await run(() => api.deleteFarmer(farmer.id), (r) => r.message);
    if (done) onChanged(null, done.message);
  };

  return (
    <div style={{ marginTop: '1.25rem', paddingTop: '1rem', borderTop: '1px solid var(--border)' }}>
      <h4 style={{ fontWeight: 700, color: 'var(--primary)', marginBottom: '0.5rem' }}>Account</h4>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', alignItems: 'center' }}>
        <span className={`badge ${farmer.is_active ? 'badge-settled' : 'badge-overdue'}`}>{farmer.is_active ? 'Active' : 'Deactivated'}</span>
        {farmer.sms_enabled === false && <span className="badge badge-pending">SMS off</span>}
        <button type="button" className="btn btn-outline" style={small} onClick={() => open('edit')}>Edit details</button>
        <button type="button" className="btn btn-outline" style={small} onClick={() => open('pin')}>Reset PIN</button>
        {farmer.is_active
          ? <button type="button" className="btn btn-outline" style={{ ...small, color: '#b45309' }} onClick={() => open('deactivate')}>Deactivate…</button>
          : <button type="button" className="btn btn-outline" style={small} onClick={() => open('reactivate')}>Reactivate…</button>}
        {canDelete && <button type="button" className="btn btn-outline" style={{ ...small, color: '#dc2626' }} onClick={() => open('delete')}>Delete…</button>}
      </div>

      {message && <div style={{ ...okNote, marginTop: '0.75rem' }}>{message}</div>}

      {mode === 'edit' && (
        <form style={box} onSubmit={saveEdit}>
          {error && <div style={errNote}>{error}</div>}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(200px, 100%), 1fr))', gap: '0.6rem' }}>
            <Field label="Full name"><input className="form-input" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></Field>
            <Field label="Mobile number"><input className="form-input" type="tel" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} /></Field>
            <Field label="Village"><input className="form-input" value={form.village} onChange={(e) => setForm({ ...form, village: e.target.value })} /></Field>
            <Field label="Postal PIN code"><input className="form-input" inputMode="numeric" value={form.pin_code} onChange={(e) => setForm({ ...form, pin_code: e.target.value })} /></Field>
            <Field label="Bank account number"><input className="form-input" inputMode="numeric" value={form.bank_account_no} onChange={(e) => setForm({ ...form, bank_account_no: e.target.value })} /></Field>
            <Field label="IFSC code"><input className="form-input" value={form.ifsc_code} onChange={(e) => setForm({ ...form, ifsc_code: e.target.value.toUpperCase() })} /></Field>
          </div>
          <label style={{ display: 'flex', gap: '0.5rem', alignItems: 'center', fontSize: '0.85rem', margin: '0.75rem 0' }}>
            <input type="checkbox" checked={form.sms_enabled} onChange={(e) => setForm({ ...form, sms_enabled: e.target.checked })} />
            Send SMS to this farmer (broadcasts, reminders, payment updates)
          </label>
          <div style={{ display: 'flex', gap: '0.5rem' }}>
            <button type="submit" className="btn btn-primary" style={small} disabled={busy}>{busy ? 'Saving…' : 'Save changes'}</button>
            <button type="button" className="btn btn-outline" style={small} onClick={() => setMode(null)}>Cancel</button>
          </div>
        </form>
      )}

      {mode === 'pin' && (
        <div style={box}>
          {error && <div style={errNote}>{error}</div>}
          <p style={{ fontSize: '0.83rem', marginBottom: '0.6rem' }}>
            Use this when the farmer forgot the PIN. The old PIN stops working, a login lock-out is lifted, and the farmer gets an in-app notice.
          </p>
          <Field label="New 4-digit PIN">
            <div style={{ display: 'flex', gap: '0.5rem' }}>
              <input className="form-input" style={{ maxWidth: 120, fontFamily: 'monospace', fontSize: '1.1rem' }} inputMode="numeric" maxLength={4}
                value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, '').slice(0, 4))} />
              <button type="button" className="btn btn-outline" style={small} onClick={() => setPin(generatePin())}>New random PIN</button>
            </div>
          </Field>
          <div style={{ display: 'flex', gap: '0.5rem', marginTop: '0.75rem' }}>
            <button type="button" className="btn btn-primary" style={small} disabled={busy} onClick={savePin}>{busy ? 'Saving…' : 'Set new PIN'}</button>
            <button type="button" className="btn btn-outline" style={small} onClick={() => setMode(null)}>Cancel</button>
          </div>
        </div>
      )}

      {mode === 'deactivate' && (
        <div style={box}>
          {error && <div style={errNote}>{error}</div>}
          {!clearance && !error && <div style={{ fontSize: '0.85rem' }}>Checking milk bills and payments…</div>}
          {clearance && !clearance.can_deactivate && (
            <>
              <div style={{ ...errNote, fontWeight: 600 }}>Clear these before deactivating {farmer.full_name}:</div>
              <ul style={{ margin: '0 0 0.75rem 1.1rem', fontSize: '0.83rem', display: 'grid', gap: '0.35rem' }}>
                {clearance.blockers.map((b) => <li key={b}>{b}</li>)}
              </ul>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
                <Link to="/admin/payments" className="btn btn-primary" style={small}>Open Payments & Settlements</Link>
                <button type="button" className="btn btn-outline" style={small} onClick={() => open('deactivate')}>Check again</button>
                <button type="button" className="btn btn-outline" style={small} onClick={() => setMode(null)}>Close</button>
              </div>
            </>
          )}
          {clearance && clearance.can_deactivate && (
            <>
              <div style={okNote}>All milk is billed and every bill is paid or cancelled.</div>
              <p style={{ fontSize: '0.83rem', marginBottom: '0.75rem' }}>
                After deactivation the farmer cannot log in, no milk can be recorded for them and they get no SMS.
                Their passbook, bills and history are kept, and you can reactivate them at any time.
              </p>
              <div style={{ display: 'flex', gap: '0.5rem' }}>
                <button type="button" className="btn btn-primary" style={{ ...small, backgroundColor: '#b45309', borderColor: '#b45309' }} disabled={busy} onClick={() => setActive(false)}>
                  {busy ? 'Deactivating…' : 'Deactivate farmer'}
                </button>
                <button type="button" className="btn btn-outline" style={small} onClick={() => setMode(null)}>Cancel</button>
              </div>
            </>
          )}
        </div>
      )}

      {mode === 'reactivate' && (
        <div style={box}>
          {error && <div style={errNote}>{error}</div>}
          <p style={{ fontSize: '0.83rem', marginBottom: '0.75rem' }}>
            {farmer.full_name} will be able to log in again with their existing PIN, and milk can be recorded for them.
          </p>
          <div style={{ display: 'flex', gap: '0.5rem' }}>
            <button type="button" className="btn btn-primary" style={small} disabled={busy} onClick={() => setActive(true)}>{busy ? 'Saving…' : 'Reactivate farmer'}</button>
            <button type="button" className="btn btn-outline" style={small} onClick={() => setMode(null)}>Cancel</button>
          </div>
        </div>
      )}

      {mode === 'delete' && (
        <div style={box}>
          {error && <div style={errNote}>{error}</div>}
          {!clearance && !error && <div style={{ fontSize: '0.85rem' }}>Checking records…</div>}
          {clearance && !clearance.can_delete && (
            <>
              <div style={errNote}>
                {farmer.farmer_uid} has {clearance.milk_records_total} milk record(s) and {clearance.bills_total} bill(s). These must stay in the ledger,
                so the farmer cannot be deleted. Deactivate the farmer instead.
              </div>
              <button type="button" className="btn btn-outline" style={small} onClick={() => setMode(null)}>Close</button>
            </>
          )}
          {clearance && clearance.can_delete && (
            <>
              <p style={{ fontSize: '0.83rem', marginBottom: '0.6rem' }}>
                Only for farmers registered by mistake: this permanently removes the farmer, their login, cattle, reminders and notifications.
                Type <strong>{farmer.farmer_uid}</strong> to confirm.
              </p>
              <input className="form-input" style={{ maxWidth: 260 }} value={confirmText} onChange={(e) => setConfirmText(e.target.value)} placeholder={farmer.farmer_uid} />
              <div style={{ display: 'flex', gap: '0.5rem', marginTop: '0.75rem' }}>
                <button type="button" className="btn btn-primary" style={{ ...small, backgroundColor: '#dc2626', borderColor: '#dc2626' }}
                  disabled={busy || confirmText.trim().toUpperCase() !== farmer.farmer_uid.toUpperCase()} onClick={remove}>
                  {busy ? 'Deleting…' : 'Delete permanently'}
                </button>
                <button type="button" className="btn btn-outline" style={small} onClick={() => setMode(null)}>Cancel</button>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
