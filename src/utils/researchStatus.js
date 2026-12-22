// Presentation only: retain original saved metadata without endorsing it.
export function researchStatusLabel(status, fallback = 'Research artifact') {
  if (typeof status !== 'string' || !status.trim()) return fallback;
  if (/^(peer reviewed|crawled live|verified|empirically proven|\d+(?:\.\d+)?% confidence)$/i.test(status.trim())) {
    return 'Unverified status';
  }
  return status;
}

const tavilyCategory = /^verified web intelligence\s*\/{1,2}\s*tavily$/i;

export function cardCategoryLabel(category, fallback = 'Research') {
  const label = typeof category === 'string' && category.trim() ? category.trim() : fallback;
  if (tavilyCategory.test(label)) return 'Tavily search';

  const readable = label.replace(/\s+\/{1,2}\s+|\s*\/\/\s*/g, ' · ');
  return readable.charAt(0).toUpperCase() + readable.slice(1);
}

export function cardStatusLabel(status, category) {
  const label = researchStatusLabel(status, '').trim();
  if (/^active$/i.test(label)) return '';
  if (/^live web retrieval$/i.test(label)) {
    return tavilyCategory.test(typeof category === 'string' ? category.trim() : '') ? '' : 'Web result';
  }
  return label.charAt(0).toUpperCase() + label.slice(1);
}
