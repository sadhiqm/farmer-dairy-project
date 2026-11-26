import React from 'react';
import { DownloadIcon } from '../../../components/Icons';

// CSV download button wired to useDownloads(): disabled while any download runs (or when the
// range is invalid) and shows progress on the one that is running.
export function CsvButton({ id, label, downloads, onDownload, disabled = false, variant = 'btn-secondary', style }) {
  const isBusy = downloads.busy === id;
  const isDisabled = disabled || Boolean(downloads.busy);
  return (
    <button
      type="button"
      className={`btn ${variant} touch-target`}
      onClick={() => downloads.run(id, onDownload)}
      disabled={isDisabled}
      aria-busy={isBusy}
      style={{ ...(isDisabled ? { opacity: 0.6, cursor: 'not-allowed' } : {}), ...style }}
    >
      <DownloadIcon size={18} />
      <span>{isBusy ? 'Preparing CSV…' : label}</span>
    </button>
  );
}
