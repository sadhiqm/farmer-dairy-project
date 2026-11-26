// SMS campaign categories (must match SMSCategory in backend/app/schemas.py).
export const SMS_CATEGORIES = [
  { id: 'scheme', label: 'Government scheme', color: '#065F46', bg: '#D1FAE5' },
  { id: 'vaccination_camp', label: 'Vaccination camp alert', color: '#92400E', bg: '#FEF3C7' },
  { id: 'cooperative_notice', label: 'Cooperative announcement', color: '#1E40AF', bg: '#DBEAFE' },
  { id: 'payment', label: 'Payment update', color: '#3730A3', bg: '#E0E7FF' },
  { id: 'advisory', label: 'Dairy advisory', color: '#9D174D', bg: '#FCE7F3' },
];

export const categoryMeta = (id) => SMS_CATEGORIES.find((c) => c.id === id) || SMS_CATEGORIES[2];

export const templates = [
  {
    id: 'scheme_pashu_bhagya',
    category: 'scheme',
    name: 'Govt Scheme: Karnataka Pashu Bhagya 2026 Subsidy',
    title: 'Pashu Bhagya Scheme 50% Subsidy',
    text: 'Govt of Karnataka Pashu Bhagya Scheme: 50% subsidy available for crossbred cows & shed upgrade. Submit verified Aadhaar & land records at cooperative office by Oct 30.'
  },
  {
    id: 'fmd_camp',
    category: 'vaccination_camp',
    name: 'Vaccination Camp: Free FMD & BQ Vaccination',
    title: 'Free Cattle Vaccination Camp This Saturday',
    text: 'KMF Veterinary Camp Notice: Free FMD (Foot & Mouth) & Black Quarter vaccination camp at village dairy chilling centre this Saturday 8 AM to 2 PM. Please bring all cattle.'
  },
  {
    id: 'deworming_camp',
    category: 'vaccination_camp',
    name: 'Vaccination Camp: Deworming & Brucellosis Drive',
    title: 'Deworming & Brucellosis Vaccination Drive',
    text: 'Cooperative Vet Camp: Deworming for all cattle and Brucellosis vaccination for female calves (4-8 months) at the society office on Monday 9 AM. Carry ear-tag numbers.'
  },
  {
    id: 'general_body_meeting',
    category: 'cooperative_notice',
    name: 'Cooperative Notice: Annual General Body Meeting',
    title: 'Annual General Body Meeting',
    text: 'Dear Member, the Annual General Body Meeting of the cooperative is on Sunday 10 AM at the society hall. Agenda: audited accounts, bonus declaration and board elections. Attendance requested.'
  },
  {
    id: 'payment_ready',
    category: 'payment',
    name: 'Billing: Weekly Milk Payout Disbursed',
    title: 'Milk Payment Credited to Bank Account',
    text: 'Dear Farmer, your milk payment for the previous billing period has been processed and credited to your registered bank account via NEFT. Download e-passbook on DairySathi.'
  },
  {
    id: 'weather_alert',
    category: 'advisory',
    name: 'Advisory: Monsoon Cattle Foot Rot Prevention',
    title: 'Monsoon Cattle Health Advisory',
    text: 'Urgent Advisory: Keep cattle shed floors dry with lime powder to prevent foot-rot and mastitis during heavy rains. Contact cooperative vet Dr. Ramesh Hegde (9845123456) for care.'
  }
];
