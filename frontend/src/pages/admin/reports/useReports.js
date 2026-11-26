import { useCallback, useEffect, useState } from 'react';
import { api } from '../../../services/api';

// Loads the farmer-wise and day-wise reports for a date range. Pass null dates to skip loading
// (e.g. while a custom range is invalid). Previous data stays visible while a new range loads.
export function useReports(start, end) {
  const [state, setState] = useState({ loading: true, error: '', farmerReport: null, collectionReport: null });
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    if (!start || !end) return undefined;
    let cancelled = false;
    setState((s) => ({ ...s, loading: true, error: '' }));
    const params = { start_date: start, end_date: end };
    Promise.all([api.getFarmerReport(params), api.getCollectionReport(params)])
      .then(([farmerReport, collectionReport]) => {
        if (!cancelled) setState({ loading: false, error: '', farmerReport, collectionReport });
      })
      .catch((e) => {
        if (!cancelled) {
          setState({ loading: false, error: e?.message || 'Could not load reports.', farmerReport: null, collectionReport: null });
        }
      });
    return () => { cancelled = true; };
  }, [start, end, reloadKey]);

  const reload = useCallback(() => setReloadKey((k) => k + 1), []);
  return { ...state, reload };
}

// One CSV download at a time: `busy` holds the id of the running download so every CSV button can
// be disabled and the active one can show progress.
export function useDownloads() {
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');

  const run = useCallback(async (id, download) => {
    setBusy(id);
    setError('');
    try {
      await download();
    } catch (e) {
      setError(e?.message || 'Download failed. Please try again.');
    } finally {
      setBusy('');
    }
  }, []);

  return { busy, error, run, clearError: () => setError('') };
}
