import React, { useEffect, useState } from 'react';
import { api } from '../../../services/api';
import { Modal } from '../../../components/Modal';
import { KeyIcon, PlusIcon } from '../../../components/Icons';
import {
  clearPasswordWarning, emailError, firstError, generatePassword, passwordError, usernameError,
} from '../../../lib/accountRules';

const ROLE_LABELS = {
  admin: 'Administrator',
  supervisor: 'Supervisor',
};
const ROLE_HELP = {
  admin: 'Everything, including managing staff logins and deleting farmers.',
  supervisor: 'Daily work: farmers, milk, rates, payments, cattle, reports, SMS. Cannot manage staff or delete farmers.',
};
const cell = { padding: '0.65rem' };
const small = { minHeight: 32, padding: '0.2rem 0.6rem', fontSize: '0.78rem' };
const errBox = { padding: '0.7rem', backgroundColor: 'var(--status-overdue-bg)', color: 'var(--status-overdue)', borderRadius: 6, marginBottom: '0.8rem', fontWeight: 600, fontSize: '0.85rem' };
const okBox = { padding: '0.7rem', backgroundColor: 'var(--status-settled-bg)', color: 'var(--status-settled)', borderRadius: 6, marginBottom: '1rem', fontWeight: 600, fontSize: '0.88rem' };

function Field({ label, hint, children }) {
  return (
    <div className="form-group">
      <label className="form-label">{label}</label>
      {children}
      {hint && <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: 3 }}>{hint}</div>}
    </div>
  );
}

export function AdminUsers() {
  const [users, setUsers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [forbidden, setForbidden] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  // One dialog at a time: { kind: 'add' | 'edit' | 'password' | 'deactivate' | 'reactivate' | 'delete', user }
  const [dialog, setDialog] = useState(null);
  const [form, setForm] = useState({});
  const [dialogError, setDialogError] = useState('');
  const [busy, setBusy] = useState(false);

  const [pw, setPw] = useState({ current: '', next: '', confirm: '' });
  const [pwMessage, setPwMessage] = useState('');
  const [pwError, setPwError] = useState('');

  const load = async () => {
    setLoading(true);
    try {
      setUsers(await api.getUsers());
      setForbidden(false);
    } catch (err) {
      if (err.status === 403) setForbidden(true);
      else setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, []);

  const openDialog = (kind, user = null) => {
    setDialogError('');
    setDialog({ kind, user });
    if (kind === 'add') setForm({ full_name: '', username: '', email: '', role: 'supervisor', password: generatePassword() });
    if (kind === 'edit') setForm({ full_name: user.full_name, email: user.email, role: user.role });
    if (kind === 'password') setForm({ password: generatePassword() });
  };

  const submit = async (action, successText) => {
    setBusy(true);
    setDialogError('');
    try {
      const result = await action();
      setDialog(null);
      setMessage(successText(result));
      await load();
    } catch (err) {
      setDialogError(err.message);
    } finally {
      setBusy(false);
    }
  };

  const onSubmitDialog = (e) => {
    e.preventDefault();
    const { kind, user } = dialog;
    if (kind === 'add') {
      const problem = firstError(
        form.full_name.trim() ? '' : 'Full name is required.',
        usernameError(form.username), emailError(form.email), passwordError(form.password, form.username),
      );
      if (problem) { setDialogError(problem); return; }
      submit(() => api.createUser({ ...form, username: form.username.trim().toLowerCase(), email: form.email.trim() }),
        (u) => `Created ${u.username} (${ROLE_LABELS[u.role]}). Give them the password "${form.password}" and ask them to change it after logging in.`);
    } else if (kind === 'edit') {
      const problem = firstError(form.full_name.trim() ? '' : 'Full name is required.', emailError(form.email));
      if (problem) { setDialogError(problem); return; }
      submit(() => api.updateUser(user.id, form), (u) => `Saved ${u.username}.`);
    } else if (kind === 'password') {
      const problem = passwordError(form.password, user.username);
      if (problem) { setDialogError(problem); return; }
      submit(() => api.resetUserPassword(user.id, form.password),
        () => `New password for ${user.username}: "${form.password}". Their old password no longer works.`);
    } else if (kind === 'deactivate' || kind === 'reactivate') {
      submit(() => api.updateUser(user.id, { is_active: kind === 'reactivate' }),
        (u) => (u.is_active ? `${u.username} can log in again.` : `${u.username} is deactivated and was signed out.`));
    } else if (kind === 'delete') {
      submit(() => api.deleteUser(user.id), (r) => r.message);
    }
  };

  const changeMyPassword = async (e) => {
    e.preventDefault();
    setPwMessage('');
    const problem = firstError(
      pw.current ? '' : 'Enter your current password.',
      passwordError(pw.next),
      pw.next === pw.confirm ? '' : 'The two new passwords do not match.',
      pw.next && pw.next === pw.current ? 'The new password must be different from the current one.' : '',
    );
    setPwError(problem);
    if (problem) return;
    try {
      await api.changeMyPassword(pw.current, pw.next);
      clearPasswordWarning();
      setPw({ current: '', next: '', confirm: '' });
      setPwMessage('Password changed. Use the new password next time you log in.');
    } catch (err) {
      setPwError(err.message);
    }
  };

  const titles = {
    add: 'Add staff user', edit: 'Edit staff user', password: 'Reset password',
    deactivate: 'Deactivate user', reactivate: 'Reactivate user', delete: 'Delete user',
  };

  return (
    <div style={{ animation: 'fadeIn 0.2s ease' }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.25rem' }}>
        <div>
          <h1 style={{ fontSize: '1.6rem', fontWeight: 800, color: 'var(--primary)' }}>Users & Access</h1>
          <p style={{ fontSize: '0.88rem', color: 'var(--text-muted)' }}>Staff logins for the admin portal. Farmers are managed under Farmer Management.</p>
        </div>
        {!forbidden && (
          <button className="btn btn-primary touch-target" onClick={() => openDialog('add')}>
            <PlusIcon size={18} /> <span>Add staff user</span>
          </button>
        )}
      </div>

      {message && <div style={okBox}>{message}</div>}
      {error && <div style={errBox}>{error}</div>}

      {forbidden ? (
        <div className="card" style={{ color: 'var(--text-muted)' }}>
          Only an administrator can manage staff logins. You can still change your own password below.
        </div>
      ) : (
        <div className="card">
          <div style={{ overflowX: 'auto' }}>
            <table className="stack-table" style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.86rem' }}>
              <thead>
                <tr style={{ borderBottom: '2px solid var(--border)', textAlign: 'left', color: 'var(--text-muted)' }}>
                  <th style={cell}>Name</th><th style={cell}>Username</th><th style={cell}>Email</th>
                  <th style={cell}>Role</th><th style={cell}>Status</th><th style={{ ...cell, textAlign: 'right' }}>Actions</th>
                </tr>
              </thead>
              <tbody>
                {loading ? (
                  <tr><td colSpan="6" style={{ ...cell, textAlign: 'center' }}>Loading users…</td></tr>
                ) : users.map((u) => (
                  <tr key={u.id} style={{ borderBottom: '1px solid var(--border)', opacity: u.is_active ? 1 : 0.7 }}>
                    <td style={{ ...cell, fontWeight: 600 }} data-label="Name">
                      {u.full_name} {u.is_self && <span className="badge badge-settled" style={{ fontSize: '0.68rem' }}>You</span>}
                    </td>
                    <td style={{ ...cell, fontFamily: 'monospace' }} data-label="Username">{u.username}</td>
                    <td style={{ ...cell, wordBreak: 'break-all' }} data-label="Email">{u.email}</td>
                    <td style={cell} data-label="Role" title={ROLE_HELP[u.role]}>{ROLE_LABELS[u.role] || u.role}</td>
                    <td style={cell} data-label="Status">
                      <span className={`badge ${u.is_active ? 'badge-settled' : 'badge-overdue'}`}>{u.is_active ? 'Active' : 'Deactivated'}</span>
                    </td>
                    <td style={{ ...cell, textAlign: 'right' }} data-label="Actions">
                      {u.is_self ? (
                        <span style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>Change your password below</span>
                      ) : (
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', justifyContent: 'flex-end' }}>
                          <button className="btn btn-outline" style={small} onClick={() => openDialog('edit', u)}>Edit</button>
                          <button className="btn btn-outline" style={small} onClick={() => openDialog('password', u)}>Reset password</button>
                          {u.is_active
                            ? <button className="btn btn-outline" style={{ ...small, color: '#b45309' }} onClick={() => openDialog('deactivate', u)}>Deactivate</button>
                            : <button className="btn btn-outline" style={small} onClick={() => openDialog('reactivate', u)}>Reactivate</button>}
                          <button
                            className="btn btn-outline"
                            style={{ ...small, color: '#dc2626' }}
                            disabled={u.activity_count > 0}
                            title={u.activity_count > 0 ? `Named in ${u.activity_count} record(s): deactivate instead so the history keeps the name` : 'Delete this login'}
                            onClick={() => openDialog('delete', u)}
                          >
                            Delete
                          </button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', marginTop: '0.75rem', display: 'grid', gap: '0.2rem' }}>
            <div><strong>Administrator:</strong> {ROLE_HELP.admin}</div>
            <div><strong>Supervisor:</strong> {ROLE_HELP.supervisor}</div>
            <div>The cooperative always keeps at least one active administrator, and nobody can deactivate or demote themselves.</div>
          </div>
        </div>
      )}

      {/* Change my password (every staff member) */}
      <div className="card" style={{ marginTop: '1.25rem', maxWidth: 520 }}>
        <h3 style={{ fontSize: '1.05rem', fontWeight: 700, color: 'var(--primary)', marginBottom: '0.75rem', display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
          <KeyIcon size={18} /> Change my password
        </h3>
        {pwMessage && <div style={okBox}>{pwMessage}</div>}
        {pwError && <div style={errBox}>{pwError}</div>}
        <form onSubmit={changeMyPassword}>
          <Field label="Current password"><input className="form-input" type="password" autoComplete="current-password" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} /></Field>
          <Field label="New password" hint="At least 8 characters with a letter and a digit."><input className="form-input" type="password" autoComplete="new-password" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} /></Field>
          <Field label="Repeat new password"><input className="form-input" type="password" autoComplete="new-password" value={pw.confirm} onChange={(e) => setPw({ ...pw, confirm: e.target.value })} /></Field>
          <button type="submit" className="btn btn-primary">Change password</button>
        </form>
      </div>

      <Modal isOpen={!!dialog} onClose={() => !busy && setDialog(null)} title={dialog ? titles[dialog.kind] : ''} maxWidth={520}>
        {dialog && (
          <form onSubmit={onSubmitDialog}>
            {dialogError && <div style={errBox}>{dialogError}</div>}

            {(dialog.kind === 'add' || dialog.kind === 'edit') && (
              <>
                <Field label="Full name"><input className="form-input" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} /></Field>
                {dialog.kind === 'add' && (
                  <Field label="Username" hint="Used to log in. Letters, digits, dot, dash or underscore.">
                    <input className="form-input" autoComplete="off" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} />
                  </Field>
                )}
                <Field label="Email"><input className="form-input" type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></Field>
                <Field label="Role" hint={ROLE_HELP[form.role]}>
                  <select className="form-input" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
                    <option value="supervisor">Supervisor</option>
                    <option value="admin">Administrator</option>
                  </select>
                </Field>
                {dialog.kind === 'add' && (
                  <Field label="First password" hint="Share it with the person; they can change it after logging in.">
                    <div style={{ display: 'flex', gap: '0.5rem' }}>
                      <input className="form-input" style={{ fontFamily: 'monospace' }} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
                      <button type="button" className="btn btn-outline" style={small} onClick={() => setForm({ ...form, password: generatePassword() })}>New</button>
                    </div>
                  </Field>
                )}
              </>
            )}

            {dialog.kind === 'password' && (
              <Field label={`New password for ${dialog.user.username}`} hint="Their old password stops working and any login lock-out is lifted.">
                <div style={{ display: 'flex', gap: '0.5rem' }}>
                  <input className="form-input" style={{ fontFamily: 'monospace' }} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
                  <button type="button" className="btn btn-outline" style={small} onClick={() => setForm({ ...form, password: generatePassword() })}>New</button>
                </div>
              </Field>
            )}

            {dialog.kind === 'deactivate' && (
              <p style={{ fontSize: '0.88rem', marginBottom: '1rem' }}>
                <strong>{dialog.user.full_name}</strong> will be signed out at once and cannot log in. Everything they recorded stays, with their name.
                You can reactivate the login later.
              </p>
            )}
            {dialog.kind === 'reactivate' && (
              <p style={{ fontSize: '0.88rem', marginBottom: '1rem' }}>
                <strong>{dialog.user.full_name}</strong> will be able to log in again with their existing password.
              </p>
            )}
            {dialog.kind === 'delete' && (
              <p style={{ fontSize: '0.88rem', marginBottom: '1rem' }}>
                Permanently delete the login <strong>{dialog.user.username}</strong>? This is only possible because the account has never recorded anything.
              </p>
            )}

            <div style={{ display: 'flex', gap: '0.5rem', justifyContent: 'flex-end' }}>
              <button type="button" className="btn btn-outline" onClick={() => setDialog(null)} disabled={busy}>Cancel</button>
              <button type="submit" className="btn btn-primary" disabled={busy}
                style={dialog.kind === 'delete' ? { backgroundColor: '#dc2626', borderColor: '#dc2626' } : dialog.kind === 'deactivate' ? { backgroundColor: '#b45309', borderColor: '#b45309' } : undefined}>
                {busy ? 'Saving…' : { add: 'Create user', edit: 'Save', password: 'Set password', deactivate: 'Deactivate', reactivate: 'Reactivate', delete: 'Delete' }[dialog.kind]}
              </button>
            </div>
          </form>
        )}
      </Modal>
    </div>
  );
}
