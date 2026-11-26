import React, { useEffect, useState } from 'react';
import { Modal } from '../../../components/Modal';
import { PaymentStatusBadge } from '../../../components/PaymentStatusBadge';
import {
  PAYMENT_MODES, QUICK_REASONS, actionLabel, consequences, isCash,
  validateStatusChange, buildStatusPayload, formatINR,
} from '../../../lib/paymentStatus';
import { StatusHistory } from './StatusHistory';
import { todayISO as todayIso } from '../../../lib/dates';

function initialForm(settlement) {
  return {
    note: '',
    paymentMode: settlement?.payment_mode || 'Direct Deposit',
    referenceNo: '',
    paymentDate: todayIso(),
    paidAmount: settlement ? String(settlement.approved_amount) : '',
    confirmed: false,
  };
}

const label = { display: 'block', fontSize: '0.82rem', fontWeight: 700, marginBottom: '0.3rem' };

export function StatusChangeModal({ settlement, target, onClose, onSubmit }) {
  const [form, setForm] = useState(() => initialForm(settlement));
  const [saving, setSaving] = useState(false);
  const [serverError, setServerError] = useState('');

  useEffect(() => { setForm(initialForm(settlement)); setServerError(''); }, [settlement, target]);

  if (!settlement || !target) return null;
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const error = validateStatusChange(target, form, settlement);
  const destructive = target === 'cancelled' || target === 'failed';
  const needsReason = ['on_hold', 'failed', 'cancelled'].includes(target);
  const shortPaid = target === 'completed' && Number(form.paidAmount) < settlement.approved_amount - 0.005;

  const confirmText = {
    completed: `I confirm ${formatINR(form.paidAmount || 0)} has been paid to ${settlement.farmer_name}${isCash(form.paymentMode) ? ' in cash' : form.referenceNo ? ` (ref ${form.referenceNo.trim()})` : ''}.`,
    cancelled: 'I understand this bill will be cancelled permanently and its milk records re-opened for billing.',
    failed: `I confirm the payment to ${settlement.farmer_name} did not go through.`,
    on_hold: `Put this payment on hold and notify ${settlement.farmer_name}.`,
    approved: `Move this bill back to Pending payment and notify ${settlement.farmer_name}.`,
  }[target];

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (error) return;
    setSaving(true);
    setServerError('');
    try {
      await onSubmit(buildStatusPayload(target, form));
    } catch (err) {
      setServerError(err.message || 'Could not update the settlement.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal isOpen onClose={saving ? () => {} : onClose} title={`${actionLabel(settlement.status, target)} — Settlement #${settlement.id}`} maxWidth={620}>
      {/* What is being changed */}
      <div style={{ padding: '0.85rem', backgroundColor: 'var(--primary-light)', borderRadius: 8, marginBottom: '0.9rem', fontSize: '0.88rem', lineHeight: 1.55 }}>
        <div><strong>{settlement.farmer_name}</strong> <span style={{ color: 'var(--text-muted)' }}>({settlement.farmer_uid})</span></div>
        <div>Period: {settlement.period_start} to {settlement.period_end} · {settlement.total_litres} L</div>
        <div>Approved amount: <strong style={{ color: 'var(--primary)', fontSize: '1.05rem' }}>{formatINR(settlement.approved_amount)}</strong></div>
        <div style={{ color: 'var(--text-muted)' }}>
          {settlement.farmer_bank_last4
            ? <>Bank account ending <strong>{settlement.farmer_bank_last4}</strong>{settlement.farmer_ifsc ? ` · IFSC ${settlement.farmer_ifsc}` : ''}</>
            : <span style={{ color: '#B45309', fontWeight: 600 }}>No bank account on file for this farmer</span>}
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', marginTop: '0.45rem', flexWrap: 'wrap' }}>
          <PaymentStatusBadge status={settlement.status} />
          <span aria-hidden="true">→</span>
          <PaymentStatusBadge status={target} />
        </div>
      </div>

      <ul style={{ margin: '0 0 1rem 1.1rem', fontSize: '0.84rem', color: 'var(--text-main)', lineHeight: 1.5 }}>
        {consequences(target, settlement).map((c) => <li key={c}>{c}</li>)}
      </ul>

      <form onSubmit={handleSubmit}>
        {target === 'completed' && (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(200px, 100%), 1fr))', gap: '0.75rem', marginBottom: '0.75rem' }}>
            <div>
              <label style={label} htmlFor="pay-mode">Payment mode *</label>
              <select id="pay-mode" className="form-input" value={form.paymentMode} onChange={(e) => set({ paymentMode: e.target.value })}>
                {PAYMENT_MODES.map((m) => <option key={m} value={m}>{m}</option>)}
              </select>
            </div>
            <div>
              <label style={label} htmlFor="pay-ref">Bank / UTR reference {isCash(form.paymentMode) ? '(optional)' : '*'}</label>
              <input id="pay-ref" className="form-input" value={form.referenceNo} placeholder="e.g. SBIN526112345678"
                onChange={(e) => set({ referenceNo: e.target.value })} autoComplete="off" />
            </div>
            <div>
              <label style={label} htmlFor="pay-date">Payment date *</label>
              <input id="pay-date" type="date" className="form-input" value={form.paymentDate}
                min={settlement.period_start} max={todayIso()} onChange={(e) => set({ paymentDate: e.target.value })} />
            </div>
            <div>
              <label style={label} htmlFor="pay-amount">Amount paid (₹) *</label>
              <input id="pay-amount" type="number" step="0.01" min="0" max={settlement.approved_amount} className="form-input"
                value={form.paidAmount} onChange={(e) => set({ paidAmount: e.target.value })} />
            </div>
          </div>
        )}

        {(needsReason || target === 'approved' || shortPaid) && (
          <div style={{ marginBottom: '0.75rem' }}>
            <label style={label} htmlFor="status-note">
              {needsReason ? 'Reason *' : shortPaid ? 'Note explaining the short payment *' : 'Note (optional)'}
            </label>
            {needsReason && (
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', marginBottom: '0.4rem' }}>
                {(QUICK_REASONS[target] || []).map((r) => (
                  <button type="button" key={r} onClick={() => set({ note: r })} className="btn btn-outline"
                    style={{ minHeight: 30, padding: '0.2rem 0.55rem', fontSize: '0.74rem' }}>
                    {r}
                  </button>
                ))}
              </div>
            )}
            <textarea id="status-note" className="form-input" rows={2} maxLength={500} value={form.note}
              onChange={(e) => set({ note: e.target.value })}
              placeholder={needsReason ? 'This reason is shown to the farmer' : ''} />
          </div>
        )}

        <label style={{ display: 'flex', gap: '0.55rem', alignItems: 'flex-start', fontSize: '0.86rem', margin: '0.5rem 0 0.9rem', cursor: 'pointer' }}>
          <input type="checkbox" checked={form.confirmed} onChange={(e) => set({ confirmed: e.target.checked })}
            style={{ width: 18, height: 18, marginTop: 2, flexShrink: 0 }} />
          <span>{confirmText}</span>
        </label>

        {(serverError || (error && form.confirmed)) && (
          <div role="alert" style={{ padding: '0.65rem 0.8rem', backgroundColor: 'var(--status-overdue-bg)', color: 'var(--status-overdue)', borderRadius: 6, marginBottom: '0.75rem', fontSize: '0.85rem', fontWeight: 600 }}>
            {serverError || error}
          </div>
        )}

        <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap' }}>
          <button type="button" onClick={onClose} disabled={saving} className="btn btn-outline" style={{ flex: '1 1 140px', minHeight: 46 }}>
            Go back
          </button>
          <button type="submit" disabled={!!error || saving} className="btn btn-primary"
            style={{ flex: '2 1 220px', minHeight: 46, opacity: error || saving ? 0.55 : 1, ...(destructive ? { backgroundColor: '#B91C1C', borderColor: '#B91C1C' } : {}) }}>
            {saving ? 'Saving…' : `Confirm: ${actionLabel(settlement.status, target)}`}
          </button>
        </div>
      </form>

      <StatusHistory history={settlement.history} />
    </Modal>
  );
}
