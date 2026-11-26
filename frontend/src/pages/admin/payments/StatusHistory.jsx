import React from 'react';
import { PaymentStatusBadge } from '../../../components/PaymentStatusBadge';

function when(iso) {
  if (!iso) return '';
  const d = new Date(iso.endsWith('Z') ? iso : `${iso}Z`);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' });
}

// Audit trail: every status change, who made it and why.
export function StatusHistory({ history = [] }) {
  if (!history.length) return null;
  return (
    <details style={{ marginTop: '1rem', borderTop: '1px solid var(--border)', paddingTop: '0.75rem' }}>
      <summary style={{ cursor: 'pointer', fontWeight: 700, fontSize: '0.86rem', color: 'var(--primary)' }}>
        Status history ({history.length})
      </summary>
      <ol style={{ listStyle: 'none', margin: '0.6rem 0 0', padding: 0 }}>
        {[...history].reverse().map((h) => (
          <li key={h.id} style={{ padding: '0.45rem 0', borderBottom: '1px dashed var(--border)', fontSize: '0.82rem' }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem', alignItems: 'center' }}>
              {h.from_status ? <><PaymentStatusBadge status={h.from_status} size="sm" /><span aria-hidden="true">→</span></> : <span style={{ color: 'var(--text-muted)' }}>Created as</span>}
              <PaymentStatusBadge status={h.to_status} size="sm" />
              <span style={{ color: 'var(--text-muted)' }}>{when(h.changed_at)}{h.admin_name ? ` · ${h.admin_name}` : ''}</span>
            </div>
            {h.note && <div style={{ marginTop: '0.2rem', color: 'var(--text-main)' }}>{h.note}</div>}
          </li>
        ))}
      </ol>
    </details>
  );
}
