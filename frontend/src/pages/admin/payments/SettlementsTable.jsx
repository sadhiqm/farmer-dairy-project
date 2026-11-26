import React from 'react';
import { PaymentStatusBadge } from '../../../components/PaymentStatusBadge';
import { STATUS_META, STATUS_ORDER, actionLabel, formatINR } from '../../../lib/paymentStatus';

export function StatusFilterBar({ summary, active, onChange }) {
  const chips = [['all', 'All', null], ...STATUS_ORDER.map((s) => [s, STATUS_META[s].label, STATUS_META[s]])];
  return (
    <div role="tablist" aria-label="Filter settlements by status"
      style={{ display: 'flex', gap: '0.5rem', overflowX: 'auto', paddingBottom: '0.35rem', marginBottom: '0.85rem' }}>
      {chips.map(([key, label, meta]) => {
        const on = active === key;
        const s = summary[key] || { count: 0, amount: 0 };
        return (
          <button key={key} role="tab" aria-selected={on} onClick={() => onChange(key)}
            style={{
              flexShrink: 0, textAlign: 'left', padding: '0.45rem 0.75rem', borderRadius: 10, cursor: 'pointer', minHeight: 48,
              border: `1.5px solid ${on ? (meta?.color || 'var(--primary)') : 'var(--border)'}`,
              backgroundColor: on ? (meta?.bg || 'var(--primary-light)') : 'var(--bg-card)',
            }}>
            <div style={{ fontSize: '0.76rem', fontWeight: 700, color: meta?.color || 'var(--primary)' }}>{label} ({s.count})</div>
            <div style={{ fontSize: '0.8rem', fontWeight: 800 }}>{formatINR(s.amount)}</div>
          </button>
        );
      })}
    </div>
  );
}

const cell = { padding: '0.7rem 0.75rem', verticalAlign: 'top' };

export function SettlementsTable({ settlements, onChooseAction }) {
  if (!settlements.length) {
    return <p style={{ padding: '1.5rem 0', textAlign: 'center', color: 'var(--text-muted)' }}>No settlements match this filter.</p>;
  }
  return (
    <div style={{ overflowX: 'auto' }}>
      <table className="stack-table" style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.86rem' }}>
        <thead>
          <tr style={{ borderBottom: '2px solid var(--border)', textAlign: 'left', color: 'var(--text-muted)' }}>
            <th style={cell}>Bill</th>
            <th style={cell}>Farmer</th>
            <th style={cell}>Period</th>
            <th style={cell}>Milk</th>
            <th style={cell}>Approved</th>
            <th style={cell}>Paid</th>
            <th style={cell}>Mode &amp; reference</th>
            <th style={cell}>Status</th>
            <th style={cell}>Action</th>
          </tr>
        </thead>
        <tbody>
          {settlements.map((s) => (
            <tr key={s.id} style={{ borderBottom: '1px solid var(--border)' }}>
              <td style={{ ...cell, fontWeight: 700 }} data-label="Bill">#{s.id}</td>
              <td style={{ ...cell, fontWeight: 600 }} data-label="Farmer">
                {s.farmer_name} <span style={{ color: 'var(--text-muted)', fontSize: '0.76rem' }}>({s.farmer_uid})</span>
              </td>
              <td style={cell} data-label="Period"><span style={{ whiteSpace: 'nowrap' }}>{s.period_start}</span> → <span style={{ whiteSpace: 'nowrap' }}>{s.period_end}</span></td>
              <td style={{ ...cell, fontWeight: 700, whiteSpace: 'nowrap' }} data-label="Milk">{s.total_litres} L</td>
              <td style={{ ...cell, fontWeight: 700, color: 'var(--primary)', whiteSpace: 'nowrap' }} data-label="Approved">{formatINR(s.approved_amount)}</td>
              <td style={{ ...cell, fontWeight: 700, color: s.status === 'completed' ? 'var(--status-settled)' : 'var(--text-muted)' }} data-label="Paid">
                {s.status === 'completed' ? formatINR(s.paid_amount) : '—'}
              </td>
              <td style={cell} data-label="Mode & ref">
                <div>{s.payment_mode}</div>
                <div style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>
                  {s.reference_no ? `Ref: ${s.reference_no}` : 'No reference yet'}
                  {s.payment_date && <span style={{ whiteSpace: 'nowrap' }}> · {s.payment_date}</span>}
                </div>
              </td>
              <td style={cell} data-label="Status">
                <PaymentStatusBadge status={s.status} />
                {s.status_note && (
                  <div style={{ fontSize: '0.74rem', color: STATUS_META[s.status]?.color || 'var(--text-muted)', marginTop: '0.25rem', maxWidth: 220 }}>
                    {s.status_note}
                  </div>
                )}
              </td>
              <td style={cell} data-label="Action">
                {s.allowed_transitions?.length ? (
                  <select
                    className="form-input"
                    aria-label={`Change status of settlement ${s.id}`}
                    value=""
                    onChange={(e) => e.target.value && onChooseAction(s, e.target.value)}
                    style={{ minHeight: 40, padding: '0.35rem 0.5rem', fontSize: '0.8rem', minWidth: 170 }}
                  >
                    <option value="">Change status…</option>
                    {s.allowed_transitions.map((t) => <option key={t} value={t}>{actionLabel(s.status, t)}</option>)}
                  </select>
                ) : (
                  <button type="button" className="btn btn-outline" onClick={() => onChooseAction(s, null)}
                    style={{ minHeight: 36, padding: '0.3rem 0.65rem', fontSize: '0.78rem' }}>
                    View history
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
