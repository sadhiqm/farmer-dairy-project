import React, { useMemo, useState } from 'react';
import { SearchIcon } from '../../../components/Icons';
import { deductionAmount } from '../../../lib/paymentStatus';
import { CsvButton } from './CsvButton';
import { EmptyState } from './EmptyState';
import {
  formatDate, formatLitres, formatMoney, formatPct, sumMoney, sumNumber,
  th, thNum, td, tdNum, headRow, bodyRow, totalsRow,
} from './reportUtils';

const MONEY_KEYS = ['milk_value', 'paid_amount', 'approved_amount', 'pending_amount'];

// Sum of the optional deductions field, in whole paise.
const sumDeductions = (list) => list.reduce((acc, r) => acc + Math.round((deductionAmount(r) || 0) * 100), 0) / 100;

function matches(row, needle) {
  return [row.full_name, row.farmer_uid, row.village].some((v) => (v || '').toLowerCase().includes(needle));
}

// Farmer-wise report: one row per farmer with collections in the period, searchable, with a
// totals row (server totals when unfiltered, recomputed in paise for a filtered view).
export function FarmerReportTable({ report, downloads, onDownloadCsv, csvDisabled }) {
  const [search, setSearch] = useState('');
  const rows = useMemo(() => (Array.isArray(report?.rows) ? report.rows : []), [report]);
  const needle = search.trim().toLowerCase();
  const visible = useMemo(() => (needle ? rows.filter((r) => matches(r, needle)) : rows), [rows, needle]);

  // Deductions / short payments: shown only when the server sends a numeric deductions field.
  const showDeductions = useMemo(() => rows.some((r) => deductionAmount(r) !== null), [rows]);

  const totals = useMemo(() => {
    if (!needle) {
      const t = { ...(report?.totals || {}), farmers: report?.totals?.farmers ?? rows.length };
      t.deductions_total = deductionAmount(report?.totals) ?? sumDeductions(rows);
      return t;
    }
    const t = { farmers: visible.length, sessions: sumNumber(visible, 'sessions'), total_litres: sumNumber(visible, 'total_litres') };
    MONEY_KEYS.forEach((k) => { t[k] = sumMoney(visible, k); });
    t.deductions_total = sumDeductions(visible);
    return t;
  }, [needle, report, rows, visible]);

  return (
    <div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <div style={{ position: 'relative', flex: '1 1 260px', maxWidth: 420 }}>
          <span style={{ position: 'absolute', left: 12, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-light)', display: 'flex' }}>
            <SearchIcon size={18} />
          </span>
          <input
            type="search"
            className="form-input"
            placeholder="Search name, farmer ID or village"
            aria-label="Search farmers"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            style={{ paddingLeft: '2.4rem' }}
          />
        </div>
        <CsvButton id="farmers" label="Farmer report CSV" downloads={downloads} onDownload={onDownloadCsv} disabled={csvDisabled} />
      </div>

      {rows.length === 0 ? (
        <EmptyState />
      ) : visible.length === 0 ? (
        <EmptyState title={`No farmers match "${search.trim()}"`} hint="Try a different name, farmer ID or village." />
      ) : (
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', minWidth: 940, borderCollapse: 'collapse', fontSize: '0.88rem' }}>
            <caption style={{ textAlign: 'left', fontSize: '0.8rem', color: 'var(--text-muted)', paddingBottom: '0.5rem' }}>
              {needle ? `Showing ${visible.length} of ${rows.length} farmers` : `${rows.length} farmers, highest supply first`}
            </caption>
            <thead>
              <tr style={headRow}>
                <th style={th}>Farmer</th>
                <th style={th}>Village</th>
                <th style={thNum}>Sessions</th>
                <th style={thNum}>Litres</th>
                <th style={thNum}>Avg Fat / SNF</th>
                <th style={thNum}>Milk Value</th>
                <th style={thNum}>Paid</th>
                <th style={thNum}>Approved</th>
                <th style={thNum}>Pending</th>
                {showDeductions && <th style={thNum}>Deductions</th>}
                <th style={th}>Last Entry</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((r) => (
                <tr key={r.farmer_id} style={bodyRow}>
                  <td style={td}>
                    <div style={{ fontWeight: 700 }}>{r.full_name}</div>
                    <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)', display: 'flex', flexWrap: 'wrap', gap: '0.4rem', alignItems: 'center' }}>
                      <span>{r.farmer_uid}</span>
                      {!r.is_active && <span className="badge badge-overdue" style={{ padding: '0.1rem 0.5rem', fontSize: '0.7rem' }}>Inactive</span>}
                    </div>
                  </td>
                  <td style={td}>{r.village || '—'}</td>
                  <td style={tdNum}>{r.sessions}</td>
                  <td style={{ ...tdNum, fontWeight: 700 }}>{formatLitres(r.total_litres)}</td>
                  <td style={tdNum}>{formatPct(r.avg_fat)} / {formatPct(r.avg_snf)}</td>
                  <td style={{ ...tdNum, fontWeight: 700 }}>{formatMoney(r.milk_value)}</td>
                  <td style={{ ...tdNum, color: 'var(--status-settled)' }}>{formatMoney(r.paid_amount)}</td>
                  <td style={{ ...tdNum, color: 'var(--status-approved)' }}>{formatMoney(r.approved_amount)}</td>
                  <td style={{ ...tdNum, color: 'var(--status-pending)', fontWeight: 600 }}>{formatMoney(r.pending_amount)}</td>
                  {showDeductions && (
                    <td style={{ ...tdNum, color: 'var(--status-overdue)' }}>
                      {deductionAmount(r) === null ? '—' : formatMoney(deductionAmount(r))}
                    </td>
                  )}
                  <td style={{ ...td, whiteSpace: 'nowrap' }}>{formatDate(r.last_collection_date)}</td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr style={totalsRow}>
                <td style={td}>Total · {totals.farmers} farmer{totals.farmers === 1 ? '' : 's'}</td>
                <td style={td} />
                <td style={tdNum}>{totals.sessions || 0}</td>
                <td style={tdNum}>{formatLitres(totals.total_litres)}</td>
                <td style={tdNum}>{needle ? '' : `${formatPct(totals.avg_fat)} / ${formatPct(totals.avg_snf)}`}</td>
                <td style={tdNum}>{formatMoney(totals.milk_value)}</td>
                <td style={tdNum}>{formatMoney(totals.paid_amount)}</td>
                <td style={tdNum}>{formatMoney(totals.approved_amount)}</td>
                <td style={tdNum}>{formatMoney(totals.pending_amount)}</td>
                {showDeductions && <td style={tdNum}>{formatMoney(totals.deductions_total)}</td>}
                <td style={td} />
              </tr>
            </tfoot>
          </table>
        </div>
      )}
    </div>
  );
}
