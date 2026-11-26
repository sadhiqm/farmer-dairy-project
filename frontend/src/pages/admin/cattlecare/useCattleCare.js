import { useState, useEffect, useRef } from 'react';
import { api } from '../../../services/api';
import { addDaysISO, todayISO } from '../../../lib/dates';

// '' -> null, '4.5' -> 4.5 (so 0 stays 0 and an emptied field is sent as "no value").
export const numberOrNull = (value) => {
  if (value === '' || value === null || value === undefined) return null;
  const n = parseFloat(value);
  return Number.isFinite(n) ? n : null;
};

// All state, data loading and handlers for the Cattle Care admin page.
export function useCattleCare() {
  const [farmers, setFarmers] = useState([]);
  const [cattleList, setCattleList] = useState([]);
  const [reminders, setReminders] = useState([]);
  const [templates, setTemplates] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [herdError, setHerdError] = useState('');
  const [statusFilter, setStatusFilter] = useState('all');

  // Feedback State
  const [actionSuccess, setActionSuccess] = useState('');
  const [actionError, setActionError] = useState('');

  // Double-submit guard: the ref blocks a second click before React re-renders, the state disables buttons.
  const busyRef = useRef({});
  const [busy, setBusy] = useState({});
  const runOnce = async (key, fn) => {
    if (busyRef.current[key]) return;
    busyRef.current[key] = true;
    setBusy((b) => ({ ...b, [key]: true }));
    try {
      await fn();
    } finally {
      busyRef.current[key] = false;
      setBusy((b) => ({ ...b, [key]: false }));
    }
  };

  // New Reminder Modal
  const [isReminderModalOpen, setIsReminderModalOpen] = useState(false);
  const [targetFarmerId, setTargetFarmerIdState] = useState('');
  const [targetCattleId, setTargetCattleId] = useState('');
  const [remTitle, setRemTitle] = useState('');
  const [remTitleKn, setRemTitleKn] = useState('');
  const [careType, setCareType] = useState('vaccination');
  const [dueDate, setDueDate] = useState(() => addDaysISO(todayISO(), 7));
  const [remGuidance, setRemGuidance] = useState('');
  const [vetNotes, setVetNotes] = useState('');
  const [formSuccess, setFormSuccess] = useState('');
  const [reminderError, setReminderError] = useState('');

  // The animal must belong to the chosen farmer, so changing the farmer clears it.
  const setTargetFarmerId = (id) => {
    setTargetFarmerIdState(id);
    setTargetCattleId('');
  };

  // Register Cattle Modal
  const [isCattleModalOpen, setIsCattleModalOpen] = useState(false);
  const [cattleFarmerId, setCattleFarmerId] = useState('');
  const [cTag, setCTag] = useState('');
  const [cName, setCName] = useState('');
  const [cBreed, setCBreed] = useState('Gir');
  const [cAge, setCAge] = useState('3.5');
  const [cYield, setCYield] = useState('12');
  const [cStatus, setCStatus] = useState('Milking');
  const [cNotes, setCNotes] = useState('');
  const [cattleError, setCattleError] = useState('');

  // Edit Cattle Modal
  const [editingCattle, setEditingCattle] = useState(null);
  const [editName, setEditName] = useState('');
  const [editBreed, setEditBreed] = useState('Gir');
  const [editAge, setEditAge] = useState('');
  const [editYield, setEditYield] = useState('');
  const [editStatus, setEditStatus] = useState('Milking');
  const [editNotes, setEditNotes] = useState('');
  const [editSuccess, setEditSuccess] = useState('');
  const [editError, setEditError] = useState('');

  // Complete Administration Modal
  const [isCompletionModalOpen, setIsCompletionModalOpen] = useState(false);
  const [completingRem, setCompletingRem] = useState(null);
  const [adminBy, setAdminBy] = useState('Dr. Ramesh Hegde (KMF Vet)');
  const [completionNotes, setCompletionNotes] = useState('');
  const [nextDueDate, setNextDueDate] = useState(() => addDaysISO(todayISO(), 182));

  const loadData = async () => {
    setLoading(true);
    // Each list loads on its own: one failing call must not show up as an empty herd.
    const [fRes, cRes, rRes, tRes] = await Promise.allSettled([
      api.getFarmers(),
      api.getCattle(),
      api.getReminders(),
      api.getReminderTemplates()
    ]);
    const failed = [];
    if (fRes.status === 'fulfilled') setFarmers(fRes.value); else failed.push(['farmers', fRes.reason]);
    if (cRes.status === 'fulfilled') { setCattleList(cRes.value); setHerdError(''); }
    else { failed.push(['cattle herd', cRes.reason]); setHerdError(cRes.reason?.message || 'Request failed'); }
    if (rRes.status === 'fulfilled') setReminders(rRes.value); else failed.push(['reminders', rRes.reason]);
    if (tRes.status === 'fulfilled') setTemplates(tRes.value); else failed.push(['reminder templates', tRes.reason]);
    setLoadError(failed.length
      ? `Could not load ${failed.map(([what]) => what).join(', ')} (${failed[0][1]?.message || 'request failed'}). `
        + 'What is shown may be incomplete; reload the page to try again.'
      : '');

    const fList = fRes.status === 'fulfilled' ? fRes.value : [];
    if (fList.length > 0) {
      if (!targetFarmerId) setTargetFarmerIdState(fList[0].id.toString());
      if (!cattleFarmerId) setCattleFarmerId(fList[0].id.toString());
    }
    setLoading(false);
  };

  useEffect(() => {
    loadData();
  }, []);

  const handleApplyTemplate = (tpl) => {
    setRemTitle(tpl.title);
    setRemTitleKn(tpl.title_kn || '');
    setCareType(tpl.care_type);
    setVetNotes(tpl.default_notes || '');
  };

  const handleOpenEditCattle = (c) => {
    setEditingCattle(c);
    setEditName(c.name || '');
    setEditBreed(c.breed || 'Gir');
    setEditAge(c.age_years ?? '');
    setEditYield(c.daily_yield_estimate ?? '');
    setEditStatus(c.milking_status || 'Milking');
    setEditNotes(c.health_notes || '');
    setEditSuccess('');
    setEditError('');
  };

  const handleSaveEditCattle = (e) => {
    e.preventDefault();
    if (!editingCattle) return;
    return runOnce('editCattle', async () => {
      setEditError('');
      try {
        await api.updateCattle(editingCattle.id, {
          name: editName.trim(),
          breed: editBreed,
          age_years: numberOrNull(editAge),            // empty = clear the age
          daily_yield_estimate: numberOrNull(editYield) ?? 0,
          milking_status: editStatus,
          health_notes: editNotes.trim()               // empty = clear the notes
        });
        setEditSuccess('Cattle profile updated successfully.');
        loadData();
        setTimeout(() => {
          setEditingCattle(null);
          setEditSuccess('');
        }, 1200);
      } catch (err) {
        setEditError(err.message);
      }
    });
  };

  const handleCreateReminder = (e) => {
    e.preventDefault();
    return runOnce('createReminder', async () => {
      setReminderError('');
      try {
        await api.createReminder({
          farmer_id: parseInt(targetFarmerId, 10),
          cattle_id: targetCattleId ? parseInt(targetCattleId, 10) : null,
          title: remTitle,
          title_kn: remTitleKn || undefined,
          care_type: careType,
          due_date: dueDate,
          guidance: remGuidance || undefined,
          veterinarian_notes: vetNotes || undefined
        });
        setFormSuccess("Cattle care schedule saved and farmer notified!");
        setRemTitle('');
        setRemTitleKn('');
        setRemGuidance('');
        setVetNotes('');
        setTargetCattleId('');
        loadData();
        setTimeout(() => {
          setIsReminderModalOpen(false);
          setFormSuccess('');
        }, 1500);
      } catch (err) {
        setReminderError(err.message);
      }
    });
  };

  const handleCreateCattle = (e) => {
    e.preventDefault();
    return runOnce('createCattle', async () => {
      setCattleError('');
      try {
        await api.createCattle({
          farmer_id: parseInt(cattleFarmerId, 10),
          tag_number: cTag.trim(),
          name: cName.trim(),
          breed: cBreed,
          age_years: numberOrNull(cAge),
          daily_yield_estimate: numberOrNull(cYield) ?? 0,
          milking_status: cStatus,
          health_notes: cNotes.trim() || undefined
        });
        setIsCattleModalOpen(false);
        setCTag('');
        setCName('');
        setCNotes('');
        loadData();
      } catch (err) {
        setCattleError(err.message);
      }
    });
  };

  const openCompletionModal = (rem) => {
    setCompletingRem(rem);
    setCompletionNotes(rem.veterinarian_notes || '');
    setIsCompletionModalOpen(true);
  };

  const handleConfirmCompletion = (e) => {
    e.preventDefault();
    if (!completingRem) return;
    return runOnce('complete', async () => {
      try {
        await api.updateReminder(completingRem.id, {
          status: 'completed',
          administered_by: adminBy.trim() || 'Cooperative Vet Officer',
          veterinarian_notes: completionNotes.trim() || undefined,
          next_due_date: nextDueDate || undefined
        });
        setIsCompletionModalOpen(false);
        setActionSuccess(`Recorded administration for "${completingRem.title}". Next due date updated.`);
        setTimeout(() => setActionSuccess(''), 4000);
        loadData();
      } catch (err) {
        alert("Error recording completion: " + err.message);
      }
    });
  };

  const handleSendReminderSMS = (rem) => runOnce(`sms-${rem.id}`, async () => {
    setActionError('');
    setActionSuccess('');
    try {
      const res = await api.dispatchVaccinationSMS(rem.id);
      setActionSuccess(res.is_mock
        ? `SMS recorded for ${res.recipient_name || rem.farmer_name || 'farmer'} (simulated - not sent to the phone).`
        : `SMS sent to ${res.recipient_name || rem.farmer_name || 'farmer'} (${res.phone_number}).`);
      setTimeout(() => setActionSuccess(''), 4000);
    } catch (err) {
      setActionError("Failed to send SMS: " + err.message);
      setTimeout(() => setActionError(''), 6000);
    }
  });

  const handleCancelReminder = async (remId) => {
    if (!window.confirm("Are you sure you want to cancel this scheduled reminder?")) return;
    return runOnce(`cancel-${remId}`, async () => {
      try {
        await api.deleteReminder(remId);
        setActionSuccess("Reminder cancelled.");
        setTimeout(() => setActionSuccess(''), 3000);
        loadData();
      } catch (err) {
        alert("Error cancelling reminder: " + err.message);
      }
    });
  };

  const filteredReminders = reminders.filter(r => {
    if (statusFilter === 'all') return true;
    return r.status === statusFilter;
  });

  // Only the chosen farmer's animals can be picked for a reminder.
  const farmerCattle = cattleList.filter((c) => String(c.farmer_id) === String(targetFarmerId));

  return {
    farmers, cattleList, reminders, templates, loading, loadError, herdError, statusFilter, setStatusFilter,
    actionSuccess, actionError, busy,
    isReminderModalOpen, setIsReminderModalOpen, targetFarmerId, setTargetFarmerId,
    targetCattleId, setTargetCattleId, farmerCattle, reminderError,
    remTitle, setRemTitle, remTitleKn, setRemTitleKn, careType, setCareType,
    dueDate, setDueDate, remGuidance, setRemGuidance, vetNotes, setVetNotes, formSuccess,
    isCattleModalOpen, setIsCattleModalOpen, cattleFarmerId, setCattleFarmerId, cattleError,
    cTag, setCTag, cName, setCName, cBreed, setCBreed, cAge, setCAge,
    cYield, setCYield, cStatus, setCStatus, cNotes, setCNotes,
    editingCattle, setEditingCattle, editName, setEditName, editBreed, setEditBreed,
    editAge, setEditAge, editYield, setEditYield, editStatus, setEditStatus,
    editNotes, setEditNotes, editSuccess, editError,
    isCompletionModalOpen, setIsCompletionModalOpen, completingRem,
    adminBy, setAdminBy, completionNotes, setCompletionNotes, nextDueDate, setNextDueDate,
    handleApplyTemplate, handleOpenEditCattle, handleSaveEditCattle, handleCreateReminder,
    handleCreateCattle, openCompletionModal, handleConfirmCompletion,
    handleSendReminderSMS, handleCancelReminder, filteredReminders
  };
}
