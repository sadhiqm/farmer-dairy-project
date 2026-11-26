import { useState, useEffect, useCallback } from 'react';
import { api } from '../../../services/api';

// Farmer list for the milk entry form. (History and rate rules are loaded by their own hooks.)
export function useMilkCollections() {
  const [farmers, setFarmers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');

  const loadFarmers = useCallback(async () => {
    try {
      const list = await api.getFarmers();
      setFarmers(Array.isArray(list) ? list : []);
      setLoadError('');
    } catch (e) {
      setLoadError(e?.message || 'Failed to load farmers from the server. Please verify the connection.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadFarmers();
  }, [loadFarmers]);

  return { farmers, loading, loadError, loadFarmers };
}
