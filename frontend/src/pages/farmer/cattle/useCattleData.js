import { useState, useEffect } from 'react';
import { api } from '../../../services/api';

export function useCattleData() {
  const [cattleList, setCattleList] = useState([]);
  const [reminders, setReminders] = useState([]);
  const [breeds, setBreeds] = useState([]);
  const [selectedBreed, setSelectedBreed] = useState(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');

  const loadData = async () => {
    setLoading(true);
    // Load each list on its own, so one failure is reported instead of showing "no cows".
    const [cRes, rRes, bRes] = await Promise.allSettled([
      api.getCattle(),
      api.getReminders(),
      api.getBreeds()
    ]);
    if (cRes.status === 'fulfilled') setCattleList(cRes.value);
    if (rRes.status === 'fulfilled') setReminders(rRes.value);
    if (bRes.status === 'fulfilled') {
      setBreeds(bRes.value);
      if (bRes.value.length > 0 && !selectedBreed) {
        setSelectedBreed(bRes.value[0]);
      }
    }
    const failed = [cRes, rRes, bRes].find((r) => r.status === 'rejected');
    setLoadError(failed ? (failed.reason?.message || 'Could not load your cattle details.') : '');
    setLoading(false);
  };

  useEffect(() => {
    loadData();
  }, []);

  return { cattleList, reminders, breeds, selectedBreed, setSelectedBreed, loading, loadError, loadData };
}
