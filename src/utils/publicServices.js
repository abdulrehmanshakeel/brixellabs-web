// Shared helper to merge live DB services (/api/services/) into static public service lists
// while preserving rich static icons, routes, gradients, and SSG pre-rendered markup.

const KNOWN_DB_TO_STATIC_IDS = {
  'srv-uiux': ['srv-uiux', 'uiux'],
  'srv-webdev': ['srv-webdev', 'webdev'],
  'srv-fullstack': ['srv-webdev', 'webdev'],
  'srv-saas': ['srv-saas', 'customsoftware'],
  'srv-mobiledev': ['srv-mobiledev', 'mobiledev'],
  'srv-shopify': ['srv-shopify', 'shopifydev'],
  'srv-apidev': ['srv-apidev', 'apidev'],
  'srv-aiml': ['srv-aiml', 'aiml'],
  'srv-nlp': ['srv-nlp', 'nlp'],
  'srv-chatbot': ['srv-nlp', 'nlp'],
  'srv-computervision': ['srv-computervision', 'computervision'],
  'srv-vision': ['srv-computervision', 'computervision'],
  'srv-agenticai': ['srv-agenticai', 'agenticai'],
  'srv-agentic': ['srv-agenticai', 'agenticai'],
  'srv-dataanalytics': ['srv-dataanalytics', 'dataanalytics'],
  'srv-analytics': ['srv-dataanalytics', 'dataanalytics'],
  'srv-webscraping': ['srv-webscraping', 'webscraping'],
};

const KNOWN_DB_IDS = new Set(Object.keys(KNOWN_DB_TO_STATIC_IDS));

export function decodeHtmlEntities(value) {
  if (typeof value !== 'string') return '';
  return value
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&#x27;/g, "'")
    .replace(/&#39;/g, "'");
}

export function normalizeCategoryBucket(category) {
  const c = decodeHtmlEntities(category || '').toLowerCase();
  if (c.includes('ai') || c.includes('ml') || c.includes('automation') || c.includes('intelligence')) {
    return 'ai';
  }
  if (c.includes('data') || c.includes('analytic') || c.includes('scrap')) {
    return 'data';
  }
  return 'dev';
}

export async function fetchPublicServicesState() {
  if (typeof window === 'undefined' || typeof fetch !== 'function') {
    return { hiddenIds: new Set(), customServices: [] };
  }

  try {
    const res = await fetch('/api/services/', {
      method: 'GET',
      headers: { Accept: 'application/json' },
    });
    if (!res.ok) return { hiddenIds: new Set(), customServices: [] };

    const data = await res.json();
    const list = Array.isArray(data) ? data : (Array.isArray(data?.results) ? data.results : []);

    const hiddenIds = new Set();
    const customServices = [];

    for (const item of list) {
      if (!item || !item.id) continue;
      const isKnown = KNOWN_DB_IDS.has(item.id);
      if (isKnown) {
        if (item.active === false) {
          for (const mapped of KNOWN_DB_TO_STATIC_IDS[item.id]) {
            hiddenIds.add(mapped);
          }
        }
        continue;
      }

      if (item.active !== false) {
        customServices.push({
          id: item.id,
          title: decodeHtmlEntities(item.title),
          category: decodeHtmlEntities(item.category || 'Engineering'),
          description: decodeHtmlEntities(item.description || ''),
          bullets: Array.isArray(item.bullets) ? item.bullets.map(decodeHtmlEntities).filter(Boolean) : [],
          bucket: normalizeCategoryBucket(item.category),
        });
      }
    }

    return { hiddenIds, customServices };
  } catch {
    return { hiddenIds: new Set(), customServices: [] };
  }
}

