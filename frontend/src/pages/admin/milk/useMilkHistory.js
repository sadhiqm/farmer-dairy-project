import { useState, useEffect, useMemo, useRef, useCallback } from 'react';
import { api } from '../../../services/api';
import { HISTORY_PAGE_SIZE, historyFilterParams } from './milkUtils';

const SEARCH_DEBOUNCE_MS = 300;

// Milk collection history, filtered and paged ON THE SERVER. The list and the summary totals are
// requested with the same filters, so the totals always describe the whole filtered set (not just
// the rows loaded so far).
export function useMilkHistory() {
  const [historySearch, setHistorySearch] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [filterStartDate, setFilterStartDate] = useState('');
  const [filterEndDate, setFilterEndDate] = useState('');
  const [filterSession, setFilterSession] = useState('all');
  const [filterStatus, setFilterStatus] = useState('all'); // payment status

  const [items, setItems] = useState([]);
  const [summary, setSummary] = useState(null);
  const [summaryError, setSummaryError] = useState('');
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState('');
  const [reloadKey, setReloadKey] = useState(0);
  const requestId = useRef(0); // responses for an older filter set are ignored

  useEffect(() => {
    const t = setTimeout(() => setDebouncedSearch(historySearch), SEARCH_DEBOUNCE_MS);
    return () => clearTimeout(t);
  }, [historySearch]);

  const rangeError = filterStartDate && filterEndDate && filterStartDate > filterEndDate
    ? 'Start date is after end date.' : '';

  const filters = useMemo(() => historyFilterParams({
    search: debouncedSearch, startDate: filterStartDate, endDate: filterEndDate,
    session: filterSession, paymentStatus: filterStatus,
  }), [debouncedSearch, filterStartDate, filterEndDate, filterSession, filterStatus]);

  useEffect(() => {
    const id = ++requestId.current;
    if (rangeError) {
      setItems([]);
      setSummary(null);
      setHasMore(false);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError('');
    setSummaryError('');
    Promise.allSettled([
      api.getCollections({ ...filters, limit: HISTORY_PAGE_SIZE + 1, offset: 0 }),
      api.getMilkSummary(filters),
    ]).then(([rows, totals]) => {
      if (id !== requestId.current) return;
      if (rows.status === 'fulfilled') {
        const list = Array.isArray(rows.value) ? rows.value : [];
        setItems(list.slice(0, HISTORY_PAGE_SIZE));
        setHasMore(list.length > HISTORY_PAGE_SIZE);
      } else {
        setItems([]);
        setHasMore(false);
        setError(rows.reason?.message || 'Could not load milk collection history.');
      }
      if (totals.status === 'fulfilled') {
        setSummary(totals.value || null);
      } else {
        setSummary(null);
        setSummaryError(totals.reason?.message || 'Totals unavailable.');
      }
      setLoading(false);
    });
  }, [filters, rangeError, reloadKey]);

  const loadMore = async () => {
    if (loadingMore || !hasMore) return;
    const id = requestId.current;
    setLoadingMore(true);
    try {
      const rows = await api.getCollections({ ...filters, limit: HISTORY_PAGE_SIZE + 1, offset: items.length });
      if (id !== requestId.current) return; // filters changed meanwhile
      const list = Array.isArray(rows) ? rows : [];
      setItems((prev) => {
        const seen = new Set(prev.map((r) => r.id));
        return [...prev, ...list.slice(0, HISTORY_PAGE_SIZE).filter((r) => !seen.has(r.id))];
      });
      setHasMore(list.length > HISTORY_PAGE_SIZE);
    } catch (e) {
      if (id === requestId.current) setError(e?.message || 'Could not load more records.');
    } finally {
      setLoadingMore(false);
    }
  };

  // Back to the first page with the current filters (after a save, correction or removal).
  const reload = useCallback(() => setReloadKey((k) => k + 1), []);

  const clearFilters = () => {
    setHistorySearch('');
    setDebouncedSearch('');
    setFilterStartDate('');
    setFilterEndDate('');
    setFilterSession('all');
    setFilterStatus('all');
  };

  const hasFilters = Boolean(historySearch.trim() || filterStartDate || filterEndDate || filterSession !== 'all' || filterStatus !== 'all');

  return {
    historySearch, setHistorySearch,
    filterStartDate, setFilterStartDate,
    filterEndDate, setFilterEndDate,
    filterSession, setFilterSession,
    filterStatus, setFilterStatus,
    clearFilters, hasFilters, rangeError,
    items, summary, summaryError, hasMore, loading, loadingMore, error,
    loadMore, reload,
  };
}
