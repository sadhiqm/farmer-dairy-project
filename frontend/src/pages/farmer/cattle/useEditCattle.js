import { useRef, useState } from 'react';
import { api } from '../../../services/api';
import { numberOrNull } from './useAddCattle';

export function useEditCattle(language, loadData) {
  const [editingCattle, setEditingCattle] = useState(null);
  const [editName, setEditName] = useState('');
  const [editBreed, setEditBreed] = useState('Gir');
  const [editAge, setEditAge] = useState('');
  const [editGender, setEditGender] = useState('Female');
  const [editStatus, setEditStatus] = useState('Milking');
  const [editYield, setEditYield] = useState('');
  const [editNotes, setEditNotes] = useState('');
  const [editError, setEditError] = useState('');
  const [editSuccess, setEditSuccess] = useState('');
  const [editSubmitting, setEditSubmitting] = useState(false);
  const submittingRef = useRef(false);

  const handleOpenEdit = (cow) => {
    setEditingCattle(cow);
    setEditName(cow.name);
    setEditBreed(cow.breed);
    setEditAge(cow.age_years === null || cow.age_years === undefined ? '' : String(cow.age_years));
    setEditGender(cow.gender || 'Female');
    setEditStatus(cow.milking_status || 'Milking');
    setEditYield((cow.daily_yield_estimate ?? 0).toString());
    setEditNotes(cow.health_notes || '');
    setEditError('');
    setEditSuccess('');
  };

  const handleUpdateCattle = async (e) => {
    e.preventDefault();
    if (submittingRef.current) return; // double-tap guard
    setEditError('');
    setEditSuccess('');

    if (!editName.trim()) {
      setEditError(language === 'kn' ? "ದಯವಿಟ್ಟು ಹೆಸರನ್ನು ನಮೂದಿಸಿ." : "Please enter a name.");
      return;
    }

    submittingRef.current = true;
    setEditSubmitting(true);
    try {
      await api.updateCattle(editingCattle.id, {
        name: editName.trim(),
        breed: editBreed,
        age_years: numberOrNull(editAge),             // emptied field = clear the age
        gender: editGender,
        milking_status: editStatus,
        daily_yield_estimate: numberOrNull(editYield) ?? 0,
        health_notes: editNotes.trim()                // "" = clear the notes
      });

      setEditSuccess(language === 'kn' ? "ವಿವರಗಳು ಯಶಸ್ವಿಯಾಗಿ ತಿದ್ದುಪಡಿಯಾಗಿದೆ!" : "Cattle profile updated successfully!");
      loadData();
      setTimeout(() => {
        setEditingCattle(null);
        setEditSuccess('');
      }, 1500);
    } catch (err) {
      setEditError(err.message || "Failed to update profile");
    } finally {
      submittingRef.current = false;
      setEditSubmitting(false);
    }
  };

  return {
    editingCattle, setEditingCattle,
    editName, setEditName,
    editBreed, setEditBreed,
    editAge, setEditAge,
    editStatus, setEditStatus,
    editYield, setEditYield,
    editNotes, setEditNotes,
    editError, editSuccess, editSubmitting,
    handleOpenEdit,
    handleUpdateCattle
  };
}
