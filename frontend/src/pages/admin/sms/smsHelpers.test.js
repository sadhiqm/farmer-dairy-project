import { describe, it, expect } from 'vitest';
import {
  getCharStats, jobMatchesFilter, jobInfo, canRetryJob, canCancelJob, buildSchemePayload, isWebLink, formatISODate,
} from './smsHelpers';

describe('buildSchemePayload', () => {
  const form = {
    title: ' Pashu Bhagya ', titleKn: '', category: 'subsidy', audience: 'all', village: 'Hosahalli', farmerId: '7',
    content: '50% subsidy', contentKn: '', eligibility: 'small farmers', benefits: 'Rs 25,000',
    contact: 'Secretary', link: 'https://ahvs.karnataka.gov.in', expiryDate: '2026-12-21', sendSms: true,
  };
  it('uses the API field names only', () => {
    const body = buildSchemePayload(form);
    expect(body).toEqual({
      title: 'Pashu Bhagya', category: 'subsidy', target_audience: 'all',
      content: '50% subsidy\n\nEligibility: small farmers\n\nBenefits: Rs 25,000',
      is_published: true, sms_notify: true, contact_info: 'Secretary',
      official_link: 'https://ahvs.karnataka.gov.in', expiry_date: '2026-12-21',
    });
    for (const old of ['send_sms', 'expires_at', 'contact_person', 'reference_link', 'eligibility_criteria', 'benefits']) {
      expect(body).not.toHaveProperty(old);
    }
  });
  it('sends the target that matches the audience', () => {
    expect(buildSchemePayload({ ...form, audience: 'village' }).target_village).toBe('Hosahalli');
    expect(buildSchemePayload({ ...form, audience: 'individual' }).target_farmer_id).toBe(7);
    expect(buildSchemePayload(form)).not.toHaveProperty('target_village');
  });
  it('leaves out empty optional fields', () => {
    const body = buildSchemePayload({ ...form, eligibility: '', benefits: ' ', contact: '', link: '', expiryDate: '', sendSms: false });
    expect(body.content).toBe('50% subsidy');
    expect(body.sms_notify).toBe(false);
    expect(body).not.toHaveProperty('contact_info');
    expect(body).not.toHaveProperty('expiry_date');
  });
});

describe('link and date display helpers', () => {
  it('only treats http(s) as links', () => {
    expect(isWebLink('https://x.test')).toBe(true);
    expect(isWebLink('javascript:alert(1)')).toBe(false);
  });
  it('formats a calendar date without shifting the day', () => {
    expect(formatISODate('2026-12-01', { day: 'numeric' })).toBe('1');
    expect(formatISODate(null)).toBe('');
  });
});

describe('SMS job filters and labels', () => {
  const job = (status, extra = {}) => ({ status, is_mock: false, error_message: null, ...extra });
  it('groups gateway states under the filter names', () => {
    expect(jobMatchesFilter(job('delivered'), 'delivered')).toBe(true);
    expect(jobMatchesFilter(job('sent'), 'delivered')).toBe(true);
    expect(jobMatchesFilter(job('queued'), 'pending')).toBe(true);
    expect(jobMatchesFilter(job('submitted'), 'pending')).toBe(true);
    expect(jobMatchesFilter(job('failed'), 'pending')).toBe(false);
    expect(jobMatchesFilter(job('failed'), 'all')).toBe(true);
  });
  it('only offers retry for failed jobs and cancel for queued ones', () => {
    expect(canRetryJob(job('failed'))).toBe(true);
    expect(canRetryJob(job('failed', { retry_count: 3, max_retries: 3 }))).toBe(false);
    expect(canRetryJob(job('queued'))).toBe(false);
    expect(canRetryJob(job('submitted'))).toBe(false);
    expect(canCancelJob(job('queued'))).toBe(true);
    expect(canCancelJob(job('submitted'))).toBe(false);
  });
  it('explains each job, preferring the gateway error', () => {
    expect(jobInfo(job('failed', { error_message: 'Twilio error 21608' }))).toBe('Twilio error 21608');
    expect(jobInfo(job('submitted', { is_mock: true }))).toMatch(/Simulated/);
    expect(jobInfo(job('delivered'))).toBe('Delivered to the phone');
  });
});

describe('getCharStats', () => {
  it('treats plain ASCII as single-part up to 160 characters', () => {
    expect(getCharStats('a'.repeat(160))).toEqual({ charLength: 160, isUnicode: false, maxSingle: 160, parts: 1 });
    expect(getCharStats('a'.repeat(161)).parts).toBe(2);
  });
  it('detects Kannada text as Unicode (70 / 67 per part)', () => {
    const s = getCharStats('ಹಾಲು ಸಂಗ್ರಹ');
    expect(s.isUnicode).toBe(true);
    expect(s.maxSingle).toBe(70);
    expect(getCharStats('ಹ'.repeat(71)).parts).toBe(2);
  });
  it('handles an empty message', () => {
    expect(getCharStats('')).toEqual({ charLength: 0, isUnicode: false, maxSingle: 160, parts: 1 });
  });
});
