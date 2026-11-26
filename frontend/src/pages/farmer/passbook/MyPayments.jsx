import React, { useEffect, useState } from 'react';
import { api } from '../../../services/api';
import { PaymentStatusBadge } from '../../../components/PaymentStatusBadge';
import { formatINR } from '../../../lib/paymentStatus';

// Farmer view of their milk bills: what was billed, its payment status, and why if held/failed.
export function MyPayments({ language, refreshKey }) {
  const [settlements, setSettlements] = useState([]);
  const [loaded, setLoaded] = useState(false);
  const kn = language === 'kn';

  useEffect(() => {
    let alive = true;
    api.getSettlements()
      .then((list) => { if (alive) setSettlements(list); })
      .catch(() => { if (alive) setSettlements([]); })
      .finally(() => { if (alive) setLoaded(true); });
    return () => { alive = false; };
  }, [refreshKey]);

  if (!loaded) return null;

  return (
    <section aria-labelledby="my-payments-title" style={{ marginBottom: '1.25rem' }}>
      <h2 id="my-payments-title" style={{ fontSize: '1.15rem', fontWeight: 800, color: 'var(--primary)', marginBottom: '0.6rem' }}>
        {kn ? 'ನನ್ನ ಪಾವತಿಗಳು' : 'My Payments'}
      </h2>
      {settlements.length === 0 ? (
        <div className="card" style={{ padding: '0.85rem', fontSize: '0.88rem', color: 'var(--text-muted)' }}>
          {kn ? 'ಇನ್ನೂ ಯಾವುದೇ ಹಾಲಿನ ಬಿಲ್ ಆಗಿಲ್ಲ.' : 'No milk bills have been generated for you yet.'}
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
          {settlements.map((s) => (
            <article key={s.id} className="card" data-settlement-id={s.id} style={{ padding: '0.85rem' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
                <div style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>
                  {s.period_start} → {s.period_end} · {s.total_litres} {kn ? 'ಲೀ' : 'L'}
                </div>
                <PaymentStatusBadge status={s.status} language={language} />
              </div>
              <div style={{ fontSize: '1.2rem', fontWeight: 800, color: 'var(--primary)', marginTop: '0.25rem' }}>
                {formatINR(s.status === 'completed' ? s.paid_amount : s.approved_amount)}
              </div>
              {s.status === 'completed' && (
                <div style={{ fontSize: '0.8rem', color: 'var(--status-settled)' }}>
                  {kn ? 'ಜಮೆ' : 'Paid'} {s.payment_date ? `${kn ? '' : 'on '}${s.payment_date}` : ''} · {s.payment_mode}
                  {s.reference_no ? ` · ${kn ? 'ಉಲ್ಲೇಖ' : 'Ref'}: ${s.reference_no}` : ''}
                </div>
              )}
              {s.status_note && s.status !== 'completed' && (
                <div style={{ fontSize: '0.8rem', marginTop: '0.2rem', color: 'var(--text-main)' }}>
                  {kn ? 'ಕಾರಣ' : 'Reason'}: {s.status_note}
                </div>
              )}
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
