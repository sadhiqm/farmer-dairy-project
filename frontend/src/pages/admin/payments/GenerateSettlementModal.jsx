import React, { useMemo, useState } from 'react';
import { Modal } from '../../../components/Modal';
import { PAYMENT_MODES, billableFarmers, billingInfo, formatINR } from '../../../lib/paymentStatus';
import { addDaysISO, todayISO } from '../../../lib/dates';

export function GenerateSettlementModal({ isOpen, onClose, farmers, onGenerate }) {
  const [farmerId, setFarmerId] = useState('');
  const [startDate, setStartDate] = useState(() => addDaysISO(todayISO(), -14));
  const [endDate, setEndDate] = useState(() => todayISO());
  const [paymentMode, setPaymentMode] = useState('Direct Deposit');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const options = useMemo(() => billableFarmers(farmers), [farmers]);
  const selected = options.find((f) => String(f.id) === String(farmerId)) || options[0];

  const submit = async (e) => {
    e.preventDefault();
    if (!selected) return;
    setError('');
    setBusy(true);
    try {
      await onGenerate({ farmer_id: selected.id, period_start: startDate, period_end: endDate, payment_mode: paymentMode });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal isOpen={isOpen} onClose={onClose} title="Generate Milk Bill (Settlement)" maxWidth={580}>
      <p style={{ fontSize: '0.84rem', color: 'var(--text-muted)', marginTop: 0 }}>
        Bills every <strong>pending</strong> milk collection of the farmer in the period. The bill starts as
        <strong> Pending payment</strong>; mark it Paid once the bank transfer is done.
      </p>
      {error && (
        <div role="alert" style={{ padding: '0.75rem', backgroundColor: 'var(--status-overdue-bg)', color: 'var(--status-overdue)', borderRadius: 6, marginBottom: '0.85rem', fontWeight: 600 }}>
          {error}
        </div>
      )}
      <form onSubmit={submit}>
        <div className="form-group">
          <label className="form-label" htmlFor="gen-farmer">Farmer *</label>
          <select id="gen-farmer" className="form-input" value={selected ? selected.id : ''} onChange={(e) => setFarmerId(e.target.value)} required>
            {options.length === 0 && <option value="" disabled>No farmers to bill</option>}
            {options.map((f) => {
              const { amount, label } = billingInfo(f);
              return (
                <option key={f.id} value={f.id}>
                  {f.full_name} ({f.farmer_uid}){f.is_active === false ? ' [deactivated]' : ''} — {label} {formatINR(amount)}
                </option>
              );
            })}
          </select>
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(180px, 100%), 1fr))', gap: '0.75rem' }}>
          <div className="form-group">
            <label className="form-label" htmlFor="gen-start">Period start *</label>
            <input id="gen-start" type="date" className="form-input" value={startDate} max={endDate} onChange={(e) => setStartDate(e.target.value)} required />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="gen-end">Period end *</label>
            <input id="gen-end" type="date" className="form-input" value={endDate} min={startDate} onChange={(e) => setEndDate(e.target.value)} required />
          </div>
        </div>
        <div className="form-group">
          <label className="form-label" htmlFor="gen-mode">Intended payment mode</label>
          <select id="gen-mode" className="form-input" value={paymentMode} onChange={(e) => setPaymentMode(e.target.value)}>
            {PAYMENT_MODES.map((m) => <option key={m} value={m}>{m}</option>)}
          </select>
        </div>
        <button type="submit" disabled={busy || !selected} className="btn btn-primary" style={{ width: '100%', minHeight: 48 }}>
          {busy ? 'Generating…' : 'Generate bill'}
        </button>
      </form>
    </Modal>
  );
}
