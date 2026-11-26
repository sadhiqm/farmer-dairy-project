import { useState, useEffect } from 'react';
import { api } from '../../../services/api';
import { addDaysISO, todayISO } from '../../../lib/dates';
import { templates } from './smsTemplates';
import { getCharStats, jobMatchesFilter, buildSchemePayload } from './smsHelpers';

export function useSmsAdmin() {
  const [activeTab, setActiveTab] = useState('campaigns'); // 'campaigns' | 'schemes' | 'jobs'
  const [campaigns, setCampaigns] = useState([]);
  const [farmers, setFarmers] = useState([]);
  const [villages, setVillages] = useState([]);
  const [announcements, setAnnouncements] = useState([]);
  const [smsJobs, setSmsJobs] = useState([]);
  const [smsSummary, setSmsSummary] = useState(null);
  const [jobFilter, setJobFilter] = useState('all');
  const [loading, setLoading] = useState(true);
  const [refreshingJobs, setRefreshingJobs] = useState(false);

  // Broadcast Form State
  const [title, setTitle] = useState('');
  const [message, setMessage] = useState('');
  const [category, setCategory] = useState('cooperative_notice');
  const [historyCategory, setHistoryCategory] = useState('all');
  const [targetAudience, setTargetAudience] = useState('all'); // all, locality, individual
  const [targetLocality, setTargetLocality] = useState('');
  const [targetFarmerId, setTargetFarmerId] = useState('');

  // Broadcast Preview & Modal State
  const [previewData, setPreviewData] = useState(null);
  const [isPreviewOpen, setIsPreviewOpen] = useState(false);
  const [sending, setSending] = useState(false);
  const [resultMsg, setResultMsg] = useState('');
  const [errorMsg, setErrorMsg] = useState('');

  // Scheme Modal State
  const [isSchemeModalOpen, setIsSchemeModalOpen] = useState(false);
  const [schemeTitle, setSchemeTitle] = useState('');
  const [schemeTitleKn, setSchemeTitleKn] = useState('');
  const [schemeCategory, setSchemeCategory] = useState('subsidy');
  const [schemeAudience, setSchemeAudience] = useState('all');
  const [schemeVillage, setSchemeVillage] = useState('');
  const [schemeFarmerId, setSchemeFarmerId] = useState('');
  const [schemeContent, setSchemeContent] = useState('');
  const [schemeContentKn, setSchemeContentKn] = useState('');
  const [schemeEligibility, setSchemeEligibility] = useState('');
  const [schemeBenefits, setSchemeBenefits] = useState('');
  const [schemeContact, setSchemeContact] = useState('');
  const [schemeLink, setSchemeLink] = useState('');
  // Local calendar date (toISOString() is UTC and gives yesterday before 05:30 IST).
  const [schemeExpiresAt, setSchemeExpiresAt] = useState(() => addDaysISO(todayISO(), 30));
  const [schemeSendSms, setSchemeSendSms] = useState(true);
  const [schemeSubmitting, setSchemeSubmitting] = useState(false);


  const loadData = async () => {
    try {
      setLoading(true);
      const [cList, fList, vList, aList, sData, jList] = await Promise.all([
        api.getSMSCampaigns().catch(() => []),
        api.getFarmers().catch(() => []),
        api.getVillages().catch(() => []),
        api.getAnnouncements().catch(() => []),
        api.getSMSSummary().catch(() => null),
        api.getSMSJobs({ limit: 50 }).catch(() => [])
      ]);
      setCampaigns(cList);
      setFarmers(fList);
      setVillages(vList);
      setAnnouncements(aList);
      setSmsSummary(sData);
      setSmsJobs(jList);

      if (vList.length > 0) {
        if (!targetLocality) setTargetLocality(vList[0]);
        if (!schemeVillage) setSchemeVillage(vList[0]);
      }
      if (fList.length > 0) {
        if (!targetFarmerId) setTargetFarmerId(fList[0].id.toString());
        if (!schemeFarmerId) setSchemeFarmerId(fList[0].id.toString());
      }
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const handleApplyTemplate = (tmplId) => {
    const tmpl = templates.find(t => t.id === tmplId);
    if (tmpl) {
      setTitle(tmpl.title);
      setMessage(tmpl.text);
      if (tmpl.category) setCategory(tmpl.category);
    }
  };

  const handleRequestPreview = async (e) => {
    e.preventDefault();
    setErrorMsg('');
    setResultMsg('');

    if (!message.trim()) {
      setErrorMsg("Message body cannot be empty.");
      return;
    }
    // Never let a targeted message fall back to "everyone".
    if (targetAudience === 'locality' && !targetLocality) {
      setErrorMsg("Select the village / locality to send to.");
      return;
    }
    if (targetAudience === 'individual' && !targetFarmerId) {
      setErrorMsg("Select the farmer to send to.");
      return;
    }

    try {
      const res = await api.previewSMS({
        title,
        message,
        category,
        target_audience: targetAudience,
        target_locality: targetAudience === 'locality' ? targetLocality : null,
        target_farmer_id: targetAudience === 'individual' ? parseInt(targetFarmerId) : null
      });
      setPreviewData(res);
      setIsPreviewOpen(true);
    } catch (err) {
      setErrorMsg(err.message);
    }
  };

  const handleConfirmSend = async () => {
    setSending(true);
    setErrorMsg('');
    setResultMsg('');

    try {
      const res = await api.sendSMS({
        title,
        message,
        category,
        target_audience: targetAudience,
        target_locality: targetAudience === 'locality' ? targetLocality : null,
        target_farmer_id: targetAudience === 'individual' ? parseInt(targetFarmerId) : null
      });

      setIsPreviewOpen(false);
      setResultMsg(res.is_mock_delivery
        ? `Broadcast recorded for ${res.recipient_count} farmers (simulated - not sent to phones).`
        : `Broadcast is being sent to ${res.recipient_count} farmers. See "SMS Delivery Queue & Jobs" for each message.`);
      setTitle('');
      setMessage('');
      loadData();
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setSending(false);
    }
  };

  // Scheme Creation
  const handleCreateScheme = async (e) => {
    e.preventDefault();
    if (schemeSubmitting) return; // double-click guard
    setErrorMsg('');
    if (schemeAudience === 'village' && !schemeVillage) {
      setErrorMsg('Select the village for this scheme.');
      return;
    }
    if (schemeAudience === 'individual' && !schemeFarmerId) {
      setErrorMsg('Select the farmer for this scheme.');
      return;
    }
    setSchemeSubmitting(true);
    try {
      await api.createAnnouncement(buildSchemePayload({
        title: schemeTitle, titleKn: schemeTitleKn, category: schemeCategory,
        audience: schemeAudience, village: schemeVillage, farmerId: schemeFarmerId,
        content: schemeContent, contentKn: schemeContentKn,
        eligibility: schemeEligibility, benefits: schemeBenefits,
        contact: schemeContact, link: schemeLink, expiryDate: schemeExpiresAt, sendSms: schemeSendSms,
      }));
      setIsSchemeModalOpen(false);
      setResultMsg(schemeSendSms
        ? "New scheme published; farmers are notified in the app and by SMS."
        : "New scheme published; farmers are notified in the app.");
      // Reset form
      setSchemeTitle('');
      setSchemeTitleKn('');
      setSchemeContent('');
      setSchemeContentKn('');
      setSchemeEligibility('');
      setSchemeBenefits('');
      setSchemeContact('');
      setSchemeLink('');
      loadData();
    } catch (err) {
      setErrorMsg(err.message);
    } finally {
      setSchemeSubmitting(false);
    }
  };

  const handleTogglePublishScheme = async (annc) => {
    try {
      await api.updateAnnouncement(annc.id, { is_published: !annc.is_published });
      loadData();
    } catch (err) {
      alert("Error: " + err.message);
    }
  };

  const handleDeleteScheme = async (id) => {
    if (!window.confirm("Are you sure you want to delete this announcement?")) return;
    try {
      await api.deleteAnnouncement(id);
      loadData();
    } catch (err) {
      alert("Error deleting scheme: " + err.message);
    }
  };

  const handleRetryJob = async (jobId) => {
    try {
      await api.retrySMSJob(jobId);
      loadData();
    } catch (err) {
      alert("Error retrying SMS job: " + err.message);
    }
  };

  const handleCancelJob = async (jobId) => {
    try {
      await api.cancelSMSJob(jobId);
      loadData();
    } catch (err) {
      alert("Error cancelling SMS job: " + err.message);
    }
  };

  // With a live gateway, first ask it for delivered/failed updates, then reload the lists.
  const handleRefreshJobs = async () => {
    setRefreshingJobs(true);
    setErrorMsg('');
    try {
      if (smsSummary && smsSummary.is_mock_gateway === false) {
        const res = await api.refreshSMSStatuses();
        setResultMsg(res.message);
      }
    } catch (err) {
      setErrorMsg(`Could not check delivery status: ${err.message}`);
    } finally {
      await loadData();
      setRefreshingJobs(false);
    }
  };


  // Character calculation
  const { charLength, isUnicode, maxSingle, parts } = getCharStats(message);

  const filteredJobs = smsJobs.filter((job) => jobMatchesFilter(job, jobFilter));

  return {
    activeTab, setActiveTab,
    campaigns, farmers, villages, announcements, smsJobs, smsSummary,
    jobFilter, setJobFilter, loading,
    title, setTitle, message, setMessage,
    category, setCategory, historyCategory, setHistoryCategory,
    filteredCampaigns: historyCategory === 'all' ? campaigns : campaigns.filter((c) => (c.category || 'cooperative_notice') === historyCategory),
    targetAudience, setTargetAudience,
    targetLocality, setTargetLocality,
    targetFarmerId, setTargetFarmerId,
    previewData, isPreviewOpen, setIsPreviewOpen,
    sending, resultMsg, errorMsg,
    isSchemeModalOpen, setIsSchemeModalOpen,
    schemeTitle, setSchemeTitle, schemeTitleKn, setSchemeTitleKn,
    schemeCategory, setSchemeCategory, schemeAudience, setSchemeAudience,
    schemeVillage, setSchemeVillage, schemeFarmerId, setSchemeFarmerId,
    schemeContent, setSchemeContent, schemeContentKn, setSchemeContentKn,
    schemeEligibility, setSchemeEligibility, schemeBenefits, setSchemeBenefits,
    schemeContact, setSchemeContact, schemeLink, setSchemeLink, schemeExpiresAt, setSchemeExpiresAt,
    schemeSendSms, setSchemeSendSms, schemeSubmitting,
    templates, charStats: { charLength, isUnicode, maxSingle, parts }, filteredJobs,
    loadData, handleApplyTemplate, handleRequestPreview, handleConfirmSend,
    handleCreateScheme, handleTogglePublishScheme, handleDeleteScheme,
    handleRetryJob, handleCancelJob, handleRefreshJobs, refreshingJobs
  };
}
