export function getCharStats(message) {
  const charLength = message.length;
  // Any character outside ASCII forces the Unicode SMS encoding (70/67 chars per part).
  const isUnicode = Array.from(message).some((ch) => ch.codePointAt(0) > 0x7f);
  const maxSingle = isUnicode ? 70 : 160;
  const parts = charLength <= maxSingle ? 1 : Math.ceil(charLength / (isUnicode ? 67 : 153));
  return { charLength, isUnicode, maxSingle, parts };
}

// Job states from the API: queued, submitted, sent, delivered, failed, cancelled.
export const JOB_FILTERS = {
  all: null,
  delivered: ['sent', 'delivered'],
  pending: ['queued', 'submitted'],
  failed: ['failed'],
  cancelled: ['cancelled'],
};

export function jobMatchesFilter(job, filter) {
  const states = JOB_FILTERS[filter];
  return !states || states.includes(job.status);
}

// The API retries only failed jobs that are still under their retry limit, and cancels only queued ones.
export const canRetryJob = (job) => job.status === 'failed' && (job.retry_count ?? 0) < (job.max_retries ?? 3);
export const canCancelJob = (job) => job.status === 'queued';

// Body for POST /announcements, using the API's field names (the API rejects unknown fields).
// The API has no eligibility / benefits columns, so they are added to the scheme text farmers read.
export function buildSchemePayload({
  title, titleKn, category, audience, village, farmerId, content, contentKn,
  eligibility, benefits, contact, link, expiryDate, sendSms,
}) {
  const extra = [
    eligibility?.trim() && `Eligibility: ${eligibility.trim()}`,
    benefits?.trim() && `Benefits: ${benefits.trim()}`,
  ].filter(Boolean);
  const body = {
    title: (title || '').trim(),
    category,
    target_audience: audience,
    content: [(content || '').trim(), ...extra].filter(Boolean).join('\n\n'),
    is_published: true,
    sms_notify: Boolean(sendSms),
  };
  if (titleKn?.trim()) body.title_kn = titleKn.trim();
  if (contentKn?.trim()) body.content_kn = contentKn.trim();
  if (audience === 'village') body.target_village = village;
  if (audience === 'individual') body.target_farmer_id = parseInt(farmerId, 10);
  if (contact?.trim()) body.contact_info = contact.trim();
  if (link?.trim()) body.official_link = link.trim();
  if (expiryDate) body.expiry_date = expiryDate; // YYYY-MM-DD, last day farmers see it
  return body;
}

// Only http(s) links are rendered as clickable links.
export const isWebLink = (url) => /^https?:\/\//i.test(url || '');

// 'YYYY-MM-DD' -> readable local date (new Date('YYYY-MM-DD') would be UTC midnight).
export function formatISODate(iso, options = { month: 'short', day: 'numeric', year: 'numeric' }) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || '');
  if (!m) return iso || '';
  return new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])).toLocaleDateString([], options);
}

// One-line explanation shown next to each job.
export function jobInfo(job) {
  if (job.error_message) return job.error_message;
  if (job.is_mock) return 'Simulated - not sent to the phone';
  switch (job.status) {
    case 'queued': return 'Waiting to be sent';
    case 'submitted': return 'Accepted by the gateway, waiting for the operator';
    case 'sent': return 'Handed to the mobile operator';
    case 'delivered': return 'Delivered to the phone';
    case 'cancelled': return 'Cancelled before sending';
    default: return '-';
  }
}
