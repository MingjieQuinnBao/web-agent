// All UI copy is in one catalog. User-authored titles and model answers stay intact.
export const translations = await (await fetch(new URL('../locales.json', import.meta.url))).json();
export const supportedLanguages = Object.keys(translations);

export function translate(language, key, params = {}) {
  const template = translations[language]?.[key] ?? translations['zh-CN'][key] ?? key;
  return template.replace(/\{(\w+)\}/g, (match, name) => Object.hasOwn(params, name) ? String(params[name]) : match);
}

export function markTranslation(element, key, params = {}) {
  element.dataset.i18n = key;
  element.dataset.i18nParams = JSON.stringify(params);
  return element;
}

export function applyTranslations(language, root = document) {
  const targets = root.matches?.('[data-i18n], [data-i18n-placeholder], [data-i18n-aria], [data-i18n-title]') ? [root] : [];
  targets.push(...root.querySelectorAll('[data-i18n], [data-i18n-placeholder], [data-i18n-aria], [data-i18n-title]'));
  for (const node of targets) {
    const params = JSON.parse(node.dataset.i18nParams || '{}');
    if (node.dataset.i18n) node.textContent = translate(language, node.dataset.i18n, params);
    if (node.dataset.i18nPlaceholder) node.setAttribute('placeholder', translate(language, node.dataset.i18nPlaceholder));
    if (node.dataset.i18nAria) node.setAttribute('aria-label', translate(language, node.dataset.i18nAria));
    if (node.dataset.i18nTitle) node.setAttribute('title', translate(language, node.dataset.i18nTitle));
  }
}

// Compatibility for the four display strings saved before steps used stable IDs.
const legacySteps = {'讀取對話紀錄': 'readHistory', '檢索參考文件': 'retrieveDocuments',
  '產生回答': 'generateResponse', '儲存完成': 'saveComplete'};
export const stepKey = value => {
  const code = typeof value === 'object' && value ? value.code : value;
  return `step.${legacySteps[code] || code}`;
};

export function sessionTitleKey(session) {
  if (session.title_custom || session.turns?.length || session.turn_count) return null;
  if (['新對話', '新对话', 'New chat', ''].includes(session.title)) return 'untitled';
  if (['匯入對話', '导入对话', 'Imported chat'].includes(session.title)) return 'importedChat';
  return null;
}
