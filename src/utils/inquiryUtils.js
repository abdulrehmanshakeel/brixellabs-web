/**
 * Pure display & normalization helpers for Messages & Inquiries.
 * Never uses dangerouslySetInnerHTML; decoded strings are rendered strictly as React text nodes.
 */

const ENTITY_DECODE_MAP = {
  '&amp;': '&',
  '&lt;': '<',
  '&gt;': '>',
  '&quot;': '"',
  '&#x27;': "'",
  '&#39;': "'",
  '&#x2F;': '/',
  '&#x60;': '`',
};

export function decodeDisplayText(value) {
  if (value === null || value === undefined) return '';
  return String(value).replace(
    /&(amp|lt|gt|quot|#x27|#39|#x2F|#x60);/g,
    (match) => ENTITY_DECODE_MAP[match] || match
  );
}

/**
 * Mirrors backend phone_utils.normalize_phone_digits / build_whatsapp_url.
 * Returns null if missing or invalid; never invents a phone number.
 */
export function buildSafeWhatsAppUrl(rawPhone, recipientName = '') {
  if (!rawPhone || typeof rawPhone !== 'string') return null;
  const trimmed = rawPhone.trim();
  if (!trimmed) return null;
  if (!/^\+?[\d\s\-().]+$/.test(trimmed)) return null;
  const plusCount = (trimmed.match(/\+/g) || []).length;
  if (plusCount > 1 || (plusCount === 1 && !trimmed.startsWith('+'))) return null;

  let digits = trimmed.replace(/\D/g, '');
  if (!trimmed.startsWith('+') && digits.startsWith('00')) {
    digits = digits.slice(2);
  }
  if (digits.length < 7 || digits.length > 15) return null;

  const cleanName = decodeDisplayText(recipientName).trim();
  const greeting = cleanName
    ? `Hi ${cleanName}, thanks for contacting BrixelLabs!`
    : 'Hi, thanks for contacting BrixelLabs!';
  return `https://wa.me/${digits}?text=${encodeURIComponent(greeting)}`;
}

export function formatInquiryDate(isoString) {
  if (!isoString) return '—';
  const d = new Date(isoString);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}
