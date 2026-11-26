import {request} from './api.js';
import {applyPreferences, getPreferences, t} from './preferences.js';
import {stepKey} from './i18n.js';

const $ = selector => document.querySelector(selector);
const params = new URL(location.href).searchParams;
const sessionId = params.get('session') || '';
let runs = [], selected = params.get('run') || '';
const node = (tag, className, text) => {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
};
function reportError(error) {
  const box = $('#diagnostic-error');
  box.hidden = false;
  box.textContent = t(`error.${error.code || 'internalError'}`, error.params || {});
}
function block(title, content, open = false) {
  const details = node('details', 'diagnostic-block');
  details.open = open;
  details.append(node('summary', '', title), node('pre', '', typeof content === 'string' ? content : JSON.stringify(content, null, 2)));
  return details;
}
function field(label, value) {
  const item = node('div', 'diagnostic-field');
  item.append(node('span', '', label), node('strong', '', value ?? '—'));
  return item;
}
function renderMetrics() {
  const metrics = $('#diagnostic-metrics');
  metrics.replaceChildren(
    field(t('totalRuns'), runs.length),
    field(t('successfulRuns'), runs.filter(run => run.status === 'completed').length),
    field(t('recoveredRuns'), runs.filter(run => run.recovered).length),
    field(t('totalTokens'), runs.reduce((sum, run) => sum + (run.usage?.total_tokens || 0), 0).toLocaleString(getPreferences().language)));
}
function renderList() {
  const query = $('#run-search').value.toLocaleLowerCase();
  const status = $('#run-status').value;
  const list = $('#run-list');
  list.replaceChildren();
  runs.filter(run => (status === 'all' || run.status === status) &&
    `${run.question || ''} ${run.model || ''} ${run.actual_model || ''} ${run.id}`.toLocaleLowerCase().includes(query)).forEach(run => {
    const button = node('button', `run-item${run.id === selected ? ' active' : ''}`);
    button.type = 'button';
    button.append(node('strong', '', run.question || run.id.slice(0, 10)),
      node('span', '', `${run.actual_model || run.model || '—'} · ${t(`status.${run.status}`)}`),
      node('small', '', `${new Date(run.created_at).toLocaleString(getPreferences().language)} · ${run.seconds ?? '—'}s`));
    button.addEventListener('click', () => select(run.id).catch(reportError));
    list.append(button);
  });
  if (!list.childElementCount) list.append(node('p', 'sub', t('noRuns')));
}
async function select(id) {
  const run = await request(`/api/runs/${id}`);
  selected = id;
  const url = new URL(location.href); url.searchParams.set('run', id); history.replaceState(null, '', url);
  renderList();
  const detail = $('#diagnostic-detail'); detail.replaceChildren();
  const header = node('header', 'run-detail-header');
  header.append(node('h2', '', run.question || id));
  const links = node('div', 'head-actions');
  const chat = node('a', 'export-link', t('backToChat'));
  chat.href = `/?session=${run.session_id}`;
  const raw = node('a', 'export-link', t('rawRecord'));
  raw.href = `/api/runs/${id}`; raw.target = '_blank'; raw.rel = 'noopener';
  links.append(chat, raw); header.append(links); detail.append(header);
  const overview = node('div', 'diagnostic-overview');
  overview.append(field(t('runStatus'), t(`status.${run.status}`)), field(t('requestedModel'), run.model),
    field(t('actualModel'), run.actual_model), field(t('elapsed'), `${run.seconds ?? '—'}s`),
    field(t('totalTokens'), run.usage?.total_tokens ?? 0), field(t('modelCalls'), run.calls?.length ?? 0));
  detail.append(overview);
  if (run.skill?.id) detail.append(block(t('skillDetails'), run.skill));
  if (run.skill_routing) detail.append(block(t('skillRoutingDetails'), run.skill_routing));
  if (run.error) detail.append(node('p', 'turn-warning', t(`error.${run.error}`)));
  for (const warning of run.warnings || []) detail.append(node('p', 'turn-warning', t(warning)));
  if (run.materials?.documents?.length) {
    const material = node('section', 'diagnostic-section'); material.append(node('h3', '', t('materialReading')));
    for (const source of run.materials.documents) {
      material.append(field(source.name, t(source.cached ? 'materialCached' : 'materialCoverage',
        {name: '', read: source.processed, total: source.segments})));
    }
    detail.append(material);
  }
  if (run.steps?.length) {
    const steps = node('ol', 'diagnostic-timeline');
    for (const step of run.steps) steps.append(node('li', '', t(stepKey(step), step?.params || {})));
    detail.append(steps);
  }
  const calls = run.calls?.length ? run.calls : [{purpose: 'answer', requested_model: run.model, status: run.status,
    messages: run.messages, response: run.response, reasoning: run.reasoning, usage: run.usage}];
  for (const call of calls) {
    const card = node('details', 'diagnostic-call'); card.open = calls.length === 1;
    card.append(node('summary', '', `${call.number || 1}. ${t(`purpose.${call.purpose || 'answer'}`)} · ${call.requested_model || ''} · ${t(`status.${call.status}`)}`));
    if (call.error) card.append(node('p', 'turn-warning', t(`error.${call.error}`, call.error_params || {})));
    card.append(block(t('generationSettings'), call.options || run.options || {}));
    const messages = node('details', 'diagnostic-block'); messages.append(node('summary', '', t('requestContext')));
    for (const message of call.messages || []) messages.append(block(message.role, message.content));
    card.append(messages);
    if (call.reasoning) card.append(block(t('modelReasoning'), call.reasoning));
    if (call.response) card.append(block(t('modelResponse'), call.response, true));
    card.append(block(t('tokenUsage'), call.usage || {})); detail.append(card);
  }
}
async function refresh() {
  $('#diagnostic-error').hidden = true;
  runs = (await request(`/api/runs${sessionId ? `?session=${sessionId}` : ''}`)).runs;
  renderMetrics(); renderList();
  if (selected) await select(selected);
  else if (runs.length) await select(runs[0].id);
}
applyPreferences(); document.title = t('diagnostics');
$('#diagnostic-language').value = getPreferences().language;
$('#diagnostic-language').addEventListener('change', () => {
  let saved = {}; try { saved = JSON.parse(localStorage.getItem('web-agent-preferences-v1') || localStorage.getItem('interview-agent-preferences-v1') || '{}'); } catch (_) {}
  localStorage.setItem('web-agent-preferences-v1', JSON.stringify({...saved, language: $('#diagnostic-language').value}));
  location.reload();
});
$('#refresh-runs').addEventListener('click', () => refresh().catch(reportError));
$('#run-search').addEventListener('input', renderList);
$('#run-status').addEventListener('change', renderList);
if (sessionId) document.querySelector('.back-link').href = `/?session=${sessionId}`;
await refresh().catch(reportError);
