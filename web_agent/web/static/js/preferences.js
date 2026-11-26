// Adapted from settings.js: presentation preferences and accessible modal only.
import {applyTranslations, supportedLanguages, translate} from './i18n.js';

const STORAGE_KEY = 'web-agent-preferences-v1';
const defaults = {language: 'zh-CN', theme: 'system', fontSize: 'normal', sendMode: 'enter',
  streamSpeed: 'normal', autoScroll: true, showSteps: false, showReasoning: false, reduceMotion: false};
const enums = {language: supportedLanguages, theme: ['system', 'light', 'dark'],
  fontSize: ['small', 'normal', 'large'], sendMode: ['enter', 'ctrl-enter'], streamSpeed: ['slow', 'normal', 'instant']};
let preferences = {...defaults};
try {
  const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || localStorage.getItem('interview-agent-preferences-v1') || '{}');
  for (const key of Object.keys(defaults)) {
    if (enums[key] ? enums[key].includes(saved[key]) : typeof saved[key] === 'boolean') preferences[key] = saved[key];
  }
} catch (_) { /* Use defaults if browser storage is unavailable. */ }

export const getPreferences = () => ({...preferences});
export const t = (key, params) => translate(preferences.language, key, params);

export function applyPreferences(root = document) {
  const systemDark = matchMedia('(prefers-color-scheme: dark)').matches;
  document.documentElement.lang = preferences.language;
  document.documentElement.dataset.theme = preferences.theme === 'system' ? (systemDark ? 'dark' : 'light') : preferences.theme;
  document.documentElement.dataset.fontSize = preferences.fontSize;
  document.documentElement.dataset.reduceMotion = String(preferences.reduceMotion);
  document.title = t('brand');
  applyTranslations(preferences.language, root);
  root.querySelectorAll('[data-timestamp]').forEach(node => {
    node.textContent = t('turnLabel', {number: node.dataset.turn,
      time: Number.isNaN(new Date(node.dataset.timestamp).getTime()) ? t('unknownTime') : new Date(node.dataset.timestamp).toLocaleString(preferences.language)});
  });
  root.querySelectorAll('.execution-process').forEach(node => { node.open = preferences.showSteps; });
  root.querySelectorAll('.model-reasoning').forEach(node => { node.open = preferences.showReasoning; });
}

export function initPreferences() {
  const overlay = document.querySelector('#settings-overlay');
  const panel = document.querySelector('#settings-panel');
  const trigger = document.querySelector('#settings-trigger');
  const tabs = [...panel.querySelectorAll('[data-settings-tab]')];
  const pages = [...panel.querySelectorAll('[data-settings-page]')];
  function selectTab(name, focus = false) {
    tabs.forEach(tab => {
      const selected = tab.dataset.settingsTab === name;
      tab.setAttribute('aria-selected', String(selected));
      tab.tabIndex = selected ? 0 : -1;
      if (selected && focus) tab.focus();
    });
    pages.forEach(page => { page.hidden = page.dataset.settingsPage !== name; });
  }
  const setOpen = open => {
    overlay.hidden = !open;
    trigger.setAttribute('aria-expanded', String(open));
    document.body.classList.toggle('modal-open', open);
    if (open) {
      document.querySelector('#account-menu').hidden = true;
      document.querySelector('#account-trigger').setAttribute('aria-expanded','false');
      selectTab('general', true);
    } else document.querySelector('#account-trigger').focus();
  };
  for (const key of Object.keys(defaults)) {
    const control = document.querySelector(`#pref-${key}`);
    if (control.type === 'checkbox') control.checked = preferences[key];
    else control.value = preferences[key];
    control.addEventListener('change', () => {
      preferences[key] = control.type === 'checkbox' ? control.checked : control.value;
      try { localStorage.setItem(STORAGE_KEY, JSON.stringify(preferences)); } catch (_) {}
      applyPreferences();
      document.dispatchEvent(new Event('preferences-changed'));
    });
  }
  trigger.addEventListener('click', () => setOpen(true));
  tabs.forEach(tab => tab.addEventListener('click', () => selectTab(tab.dataset.settingsTab)));
  panel.querySelector('.settings-nav').addEventListener('keydown', event => {
    if (!['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(event.key)) return;
    event.preventDefault();
    const index = tabs.indexOf(document.activeElement);
    const direction = ['ArrowDown', 'ArrowRight'].includes(event.key) ? 1 : -1;
    selectTab(tabs[(index + direction + tabs.length) % tabs.length].dataset.settingsTab, true);
  });
  document.querySelector('#settings-close').addEventListener('click', () => setOpen(false));
  overlay.addEventListener('click', event => { if (event.target === overlay) setOpen(false); });
  document.addEventListener('keydown', event => {
    if (overlay.hidden) return;
    if (event.key === 'Escape') setOpen(false);
    if (event.key === 'Tab') {
      const controls = [...panel.querySelectorAll('button, select, input')].filter(node => !node.closest('[hidden]') && !node.disabled && node.tabIndex !== -1);
      const first = controls[0], last = controls.at(-1);
      if (event.shiftKey && [panel, first].includes(document.activeElement)) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    }
  });
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => applyPreferences());
  applyPreferences();
}
