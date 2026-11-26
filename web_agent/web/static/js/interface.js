// Paper Agent's sidebar, floating menus, and progressive tool panels.
import {request} from './api.js';
import {t} from './preferences.js';

export function initInterface(onError) {
  const $ = selector => document.querySelector(selector);
  let activeMenu = null, floatingPanel = null;
  function closeMenu() {
    if (!activeMenu) return;
    floatingPanel.classList.remove('floating');
    floatingPanel.style.left = floatingPanel.style.top = '';
    activeMenu.append(floatingPanel);
    activeMenu.open = false;
    activeMenu = floatingPanel = null;
  }
  function setTools(open) {
    $('#tools-menu').hidden = !open;
    $('#tools-toggle').setAttribute('aria-expanded', String(open));
    if (open) $('#tools-menu .tool-action:not(:disabled)')?.focus();
  }
  function updateSidebarLabel() {
    const collapsed = $('#app').classList.contains('sidebar-collapsed');
    const button = $('#sidebar-hide');
    const key = collapsed ? 'showSidebar' : 'hideSidebar';
    button.dataset.i18nAria = key;
    button.dataset.i18nTitle = key;
    button.setAttribute('aria-label', t(key));
    button.title = t(key);
    button.setAttribute('aria-expanded', String(!collapsed));
    $('#sidebar-show').setAttribute('aria-expanded', String(!collapsed));
  }
  function setSidebar(collapsed) {
    closeMenu();
    $('#account-menu').hidden = true;
    $('#account-trigger').setAttribute('aria-expanded', 'false');
    $('#app').classList.toggle('sidebar-collapsed', collapsed);
    updateSidebarLabel();
    if (collapsed && matchMedia('(max-width: 520px)').matches) $('#sidebar-show').focus();
  }
  // Each page entry starts with the compact rail (hidden drawer on mobile).
  setSidebar(true);
  $('#sidebar-hide').addEventListener('click', () => setSidebar(!$('#app').classList.contains('sidebar-collapsed')));
  $('#sidebar-show').addEventListener('click', () => setSidebar(false));
  $('#search-toggle').addEventListener('click', () => {
    if ($('#app').classList.contains('sidebar-collapsed')) setSidebar(false);
    const panel = $('#sidebar-search'); panel.hidden = !panel.hidden;
    $('#search-toggle').setAttribute('aria-expanded', String(!panel.hidden));
    if (!panel.hidden) $('#session-search').focus();
  });
  $('#tools-toggle').addEventListener('click', () => setTools($('#tools-menu').hidden));
  document.querySelectorAll('[data-tool]').forEach(button => button.addEventListener('click', () => {
    const section = document.querySelector(`[data-tool-section="${button.dataset.tool}"]`);
    section.hidden = !section.hidden;
    button.setAttribute('aria-expanded', String(!section.hidden));
  }));
  document.addEventListener('toggle', event => {
    if (!event.target.matches('.session-menu') || !event.target.open || activeMenu === event.target) return;
    closeMenu(); activeMenu = event.target;
    floatingPanel = activeMenu.querySelector('.menu-panel');
    const anchor = activeMenu.querySelector('summary').getBoundingClientRect();
    document.body.append(floatingPanel); floatingPanel.classList.add('floating');
    floatingPanel.style.left = `${Math.max(8, Math.min(anchor.right - floatingPanel.offsetWidth, innerWidth - floatingPanel.offsetWidth - 8))}px`;
    floatingPanel.style.top = `${Math.max(8, Math.min(anchor.bottom + 3, innerHeight - floatingPanel.offsetHeight - 8))}px`;
  }, true);
  document.addEventListener('click', event => {
    if (!event.target.closest('.session-menu, .menu-panel')) closeMenu();
    document.querySelectorAll('.chat-actions[open],.answer-more[open]').forEach(menu=>{if(!menu.contains(event.target))menu.open=false;});
    if (!event.target.closest('#tools-menu, #tools-toggle')) setTools(false);
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      if (!$('#tools-menu').hidden) { setTools(false); $('#tools-toggle').focus(); }
      closeMenu();
      document.querySelectorAll('.chat-actions[open],.answer-more[open]').forEach(menu=>{menu.open=false;menu.querySelector('summary')?.focus();});
    }
    if (!$('#tools-menu').hidden && event.target.closest('#tools-menu') && ['ArrowDown', 'ArrowUp'].includes(event.key)) {
      const buttons = [...$('#tools-menu').querySelectorAll('.tool-action:not(:disabled)')];
      const next = buttons.indexOf(document.activeElement) + (event.key === 'ArrowDown' ? 1 : -1);
      buttons[(next + buttons.length) % buttons.length]?.focus(); event.preventDefault();
    }
  });
  window.addEventListener('resize', closeMenu);
  document.addEventListener('preferences-changed', updateSidebarLabel);
  $('#sessions').addEventListener('scroll', closeMenu);
  $('#chat-content').addEventListener('scroll',()=>document.querySelectorAll('.answer-more[open]').forEach(menu=>menu.open=false),{passive:true});
  document.addEventListener('session-list-rendering', closeMenu);
  let previousFocus = null;
  const closeDocument = () => { $('#document-overlay').hidden = true; $('#document-image').removeAttribute('src');previousFocus?.focus(); };
  $('#document-close').addEventListener('click', closeDocument);
  $('#document-overlay').addEventListener('click', event => { if (event.target === $('#document-overlay')) closeDocument(); });
  document.addEventListener('keydown', event => {
    if ($('#document-overlay').hidden) return;
    if (event.key === 'Escape') closeDocument();
    if (event.key === 'Tab') { event.preventDefault(); $('#document-close').focus(); }
  });
  document.addEventListener('click', async event => {
    const button = event.target.closest('[data-document-id]');
    if (!button) return;
    try {
      const source = await request(`/api/documents/${button.dataset.documentId}`);
      previousFocus = button;
      $('#document-heading').textContent = source.name;
      $('#document-body').hidden=!!source.image_url;$('#document-image').hidden=!source.image_url;$('#document-image').alt=source.name;if(source.image_url)$('#document-image').src=source.image_url;$('#document-body').textContent = source.text||'';
      $('#document-overlay').hidden = false;
      $('#document-close').focus();
    } catch (error) { onError(error); }
  });
}
