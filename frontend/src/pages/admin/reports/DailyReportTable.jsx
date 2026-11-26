import React from 'react';
import { CsvButton } from './CsvButton';
import { EmptyState } from './EmptyState';
import {
  formatDate, formatLitres, formatMoney, formatPct,
  th, thNum, td, tdNum, headRow, bodyRow, totalsRow,
} from './reportUtils';

// Day-wise collections: one row per date that has collections (oldest first) plus a totals row.
export function DailyReportTable({ report, downloads, onDownloadCsv, csvDisabled }) {
  const days = Array.isArray(report?.days) ? report.days : [];
  const t = report?.totals || {};

  return (
    <div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
        <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)', margin: 0 }}>
          {days.length
            ? `${days.length} collection day${days.length === 1 ? '' : 's'} · ${t.farmers || 0} farmers supplied milk`
            : 'Daily intake by session'}
        </p>
        <CsvButton id="daily" label="Day-wise CSV" downloads={downloads} onDownload={onDownloadCsv} disabled={csvDisabled} />
      </div>

      {days.length === 0 ? (
        <EmptyState />
      ) : (
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', minWidth: 760, borderCollapse: 'collapse', fontSize: '0.88rem' }}>
            <thead>
              <tr style={headRow}>
                <th style={th}>Date</th>
                <th style={thNum}>Entries</th>
                <th style={thNum}>Farmers</th>
                <th style={thNum}>Morning</th>
                <th style={thNum}>Evening</th>
                <th style={thNum}>Total Litres</th>
                <th style={thNum}>Avg Fat</th>
                <th style={thNum}>Avg SNF</th>
                <th style={thNum}>Milk Value</th>
              </tr>
            </thead>
            <tbody>
              {days.map((d) => (
                <tr key={d.date} style={bodyRow}>
                  <td style={{ ...td, fontWeight: 600, whiteSpace: 'nowrap' }}>{formatDate(d.date, true)}</td>
                  <td style={tdNum}>{d.entries}</td>
                  <td style={tdNum}>{d.farmers}</td>
                  <td style={tdNum}>{formatLitres(d.morning_litres)}</td>
                  <td style={tdNum}>{formatLitres(d.evening_litres)}</td>
                  <td style={{ ...tdNum, fontWeight: 700 }}>{formatLitres(d.total_litres)}</td>
                  <td style={tdNum}>{formatPct(d.avg_fat)}</td>
                  <td style={tdNum}>{formatPct(d.avg_snf)}</td>
                  <td style={{ ...tdNum, fontWeight: 700 }}>{formatMoney(d.milk_value)}</td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr style={totalsRow}>
                <td style={td}>Total · {t.days_with_collection ?? days.length} days</td>
                <td style={tdNum}>{t.entries || 0}</td>
                <td style={tdNum} title="Distinct farmers across the period">{t.farmers || 0}</td>
                <td style={tdNum}>{formatLitres(t.morning_litres)}</td>
                <td style={tdNum}>{formatLitres(t.evening_litres)}</td>
                <td style={tdNum}>{formatLitres(t.total_litres)}</td>
                <td style={tdNum}>{formatPct(t.avg_fat)}</td>
                <td style={tdNum}>{formatPct(t.avg_snf)}</td>
                <td style={tdNum}>{formatMoney(t.milk_value)}</td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}
    </div>
  );
}
