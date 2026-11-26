import React, { useState } from 'react';
import { api } from '../../services/api';
import { RefreshCwIcon } from '../../components/Icons';
import { DateRangeBar } from './reports/DateRangeBar';
import { ReportSummaryCards } from './reports/ReportSummaryCards';
import { FarmerReportTable } from './reports/FarmerReportTable';
import { DailyReportTable } from './reports/DailyReportTable';
import { CsvButton } from './reports/CsvButton';
import { useReports, useDownloads } from './reports/useReports';
import { presetRange, rangeError } from './reports/reportUtils';

const TABS = [
  { id: 'farmers', label: 'Farmer-wise report' },
  { id: 'daily', label: 'Day-wise collections' },
];

const alertBox = {
  background: 'var(--status-overdue-bg)', color: 'var(--status-overdue)', padding: '0.75rem 1rem',
  borderRadius: 8, marginBottom: '1rem', fontSize: '0.9rem', fontWeight: 600,
  display: 'flex', flexWrap: 'wrap', gap: '0.75rem', alignItems: 'center', justifyContent: 'space-between',
};

export function AdminReports() {
  const [preset, setPreset] = useState('this_month');
  const [range, setRange] = useState(() => presetRange('this_month'));
  const [tab, setTab] = useState('farmers');
  const invalid = rangeError(range.start, range.end);
  const { loading, error, farmerReport, collectionReport, reload } = useReports(
    invalid ? null : range.start, invalid ? null : range.end
  );
  const downloads = useDownloads();
  const hasData = Boolean(farmerReport && collectionReport);

  const choosePreset = (id) => {
    setPreset(id);
    if (id !== 'custom') setRange(presetRange(id));
  };

  const csvProps = { downloads, csvDisabled: Boolean(invalid) };

  return (
    <div style={{ animation: 'fadeIn 0.2s ease' }}>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.5rem' }}>
        <div>
          <h1 style={{ fontSize: '1.6rem', fontWeight: 800, color: 'var(--primary)' }}>
            Farmer & Milk Collection Reports
          </h1>
          <p style={{ fontSize: '0.88rem', color: 'var(--text-muted)' }}>
            Farmer-wise supply and payments, day-wise intake, and CSV exports for any period
          </p>
        </div>
        <CsvButton
          id="raw"
          label="Raw collections CSV"
          variant="btn-outline"
          downloads={downloads}
          disabled={Boolean(invalid)}
          onDownload={() => api.downloadCollectionsCsv(range.start, range.end)}
        />
      </div>

      {downloads.error && (
        <div role="alert" style={alertBox}>
          <span>{downloads.error}</span>
          <button type="button" className="btn btn-outline" onClick={downloads.clearError} style={{ minHeight: 36, padding: '0.3rem 0.8rem', fontSize: '0.82rem' }}>
            Dismiss
          </button>
        </div>
      )}

      <DateRangeBar
        preset={preset}
        range={range}
        error={invalid}
        loading={loading}
        onPreset={choosePreset}
        onCustomChange={setRange}
      />

      {invalid ? null : error ? (
        <div className="card" role="alert" style={{ ...alertBox, marginBottom: '1.5rem' }}>
          <span>Could not load reports: {error}</span>
          <button type="button" className="btn btn-secondary touch-target" onClick={reload}>
            <RefreshCwIcon size={16} />
            <span>Retry</span>
          </button>
        </div>
      ) : !hasData ? (
        <div className="card" aria-busy="true" style={{ textAlign: 'center', padding: '2.5rem 1rem', color: 'var(--text-muted)', marginBottom: '1.5rem' }}>
          Loading reports…
        </div>
      ) : (
        <div aria-busy={loading} style={{ opacity: loading ? 0.6 : 1, transition: 'opacity 0.15s ease' }}>
          <ReportSummaryCards farmerTotals={farmerReport.totals || {}} collectionTotals={collectionReport.totals || {}} />

          <div className="card" style={{ marginBottom: '1.5rem' }}>
            <div role="group" aria-label="Report type" style={{ display: 'flex', flexWrap: 'wrap', gap: '0.25rem', borderBottom: '1px solid var(--border)', marginBottom: '1rem' }}>
              {TABS.map((t) => {
                const active = tab === t.id;
                return (
                  <button
                    key={t.id}
                    type="button"
                    aria-pressed={active}
                    onClick={() => setTab(t.id)}
                    className="btn"
                    style={{
                      background: 'transparent', borderRadius: 0, minHeight: 44, padding: '0.5rem 0.9rem',
                      borderBottom: `3px solid ${active ? 'var(--primary)' : 'transparent'}`,
                      color: active ? 'var(--primary)' : 'var(--text-muted)', fontWeight: active ? 800 : 600,
                    }}
                  >
                    {t.label}
                  </button>
                );
              })}
            </div>

            {tab === 'farmers' ? (
              <FarmerReportTable
                report={farmerReport}
                onDownloadCsv={() => api.downloadFarmerReportCsv(range.start, range.end)}
                {...csvProps}
              />
            ) : (
              <DailyReportTable
                report={collectionReport}
                onDownloadCsv={() => api.downloadDailyReportCsv(range.start, range.end)}
                {...csvProps}
              />
            )}
          </div>
        </div>
      )}

      <p style={{ fontSize: '0.8rem', color: 'var(--text-muted)', lineHeight: 1.5 }}>
        Reports and exports include only your cooperative's records. "Approved" amounts are billed in a settlement but not yet
        disbursed; "Pending" amounts have not been billed yet. Farmer passbook statements use the same figures.
      </p>
    </div>
  );
}
