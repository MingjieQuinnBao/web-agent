import assert from 'node:assert/strict';
import {readFile, readdir} from 'node:fs/promises';
import test from 'node:test';

const root = new URL('../interview_agent/', import.meta.url);
const catalog = JSON.parse(await readFile(new URL('web/static/locales.json', root), 'utf8'));
const originalFetch = globalThis.fetch;
globalThis.fetch = async () => ({json: async () => catalog});
const {translate, applyTranslations, stepKey, sessionTitleKey} = await import('../interview_agent/web/static/js/i18n.js');
globalThis.fetch = originalFetch;
const {ApiError, request, streamMessage} = await import('../interview_agent/web/static/js/api.js');

test('all three languages cover the same copy and interpolation fields', () => {
  const keys = Object.keys(catalog['zh-CN']).sort();
  for (const [language, values] of Object.entries(catalog)) {
    assert.deepEqual(Object.keys(values).sort(), keys);
    for (const key of keys) {
      assert.ok(values[key].trim(), `${language}: ${key}`);
      const placeholders = value => [...value.matchAll(/\{(\w+)\}/g)].map(match => match[1]).sort();
      assert.deepEqual(placeholders(values[key]), placeholders(catalog.en[key]), `${language}: ${key}`);
    }
  }
  for (const value of Object.values(catalog.en)) assert.doesNotMatch(value, /[\u3400-\u9fff]/);
});

test('all static controls, dropdowns, labels and accessibility copy are localized', async () => {
  const html = (await Promise.all(['index.html', 'diagnostics.html'].map(name => readFile(new URL(`web/static/${name}`, root), 'utf8')))).join('\n');
  for (const [, key] of html.matchAll(/data-i18n(?:-placeholder|-aria|-title)?="([^"]+)"/g)) {
    for (const language of Object.keys(catalog)) assert.ok(catalog[language][key], `${language}: ${key}`);
  }
  for (const [, contents] of html.matchAll(/<select id="pref-(?:theme|fontSize|sendMode|streamSpeed)">([\s\S]*?)<\/select>/g)) {
    for (const [, attrs] of contents.matchAll(/<option([^>]*)>/g)) assert.match(attrs, /data-i18n=/);
  }
  for (const [, attrs] of html.matchAll(/<(?:button|textarea|aside|nav|input)([^>]*aria-label="[^"]+"[^>]*)>/g)) {
    assert.match(attrs, /data-i18n-aria=/);
  }
  assert.match(html, /id="import-file"[^>]*hidden/);
  assert.match(html, /id="document-file"[^>]*hidden/);
});

test('switching languages updates text, placeholders, aria labels and tooltips', () => {
  const element = {dataset: {i18n: 'systemTheme', i18nAria: 'close', i18nPlaceholder: 'placeholder', i18nTitle: 'runDetails'},
    attributes: {}, setAttribute(name, value) { this.attributes[name] = value; }};
  const container = {querySelectorAll: () => [element]};
  for (const language of ['en', 'zh-TW', 'zh-CN']) {
    applyTranslations(language, container);
    assert.equal(element.textContent, catalog[language].systemTheme);
    assert.equal(element.attributes['aria-label'], catalog[language].close);
    assert.equal(element.attributes.placeholder, catalog[language].placeholder);
    assert.equal(element.attributes.title, catalog[language].runDetails);
  }
});

test('dynamic templates preserve user content and legacy steps translate', () => {
  const question = '我的项目 {status}';
  assert.ok(translate('en', 'previewResponse', {message: question}).includes(question));
  assert.equal(translate('en', 'error.modelHTTP', {status: 429}), 'The model service returned HTTP 429.');
  assert.equal(translate('en', stepKey('讀取對話紀錄')), 'Reading chat history');
  assert.equal(translate('zh-CN', stepKey('saveComplete')), '保存完成');
  assert.equal(translate('en', stepKey({code: 'retryModel'}), {model:'Flash', attempt:2}), 'Retrying Flash (attempt 2)');
  assert.equal(sessionTitleKey({title: '新對話', turns: []}), 'untitled');
  assert.equal(sessionTitleKey({title: '新對話', title_custom: true}), null);
  assert.equal(sessionTitleKey({title: '新對話', turn_count: 1}), null);
});

test('every backend user error and status has all three translations', async () => {
  async function scan(url) {
    for (const entry of await readdir(url, {withFileTypes: true})) {
      if (entry.name === '__pycache__') continue;
      const child = new URL(entry.name + (entry.isDirectory() ? '/' : ''), url);
      if (entry.isDirectory()) await scan(child);
      else if (entry.name.endsWith('.py')) {
        const source = await readFile(child, 'utf8');
        for (const [, code] of source.matchAll(/(?:UserError|NotFoundError|ModelError|ConflictError)\("([^"]+)"/g)) {
          for (const language of Object.keys(catalog)) assert.ok(catalog[language][`error.${code}`], `${language}: ${code}`);
        }
        for (const [, code] of source.matchAll(/step\("([^"]+)"/g)) assert.ok(catalog.en[`step.${code}`], code);
      }
    }
  }
  await scan(root);
});

test('API errors retain stable codes and can be shown in any selected language', async t => {
  t.mock.method(globalThis, 'fetch', async () => new Response(JSON.stringify({code: 'invalidTitle', params: {}}), {status: 400}));
  await assert.rejects(request('/test'), error => {
    assert.ok(error instanceof ApiError);
    assert.equal(error.status, 400);
    assert.equal(translate('en', `error.${error.code}`), catalog.en['error.invalidTitle']);
    assert.equal(translate('zh-CN', `error.${error.code}`), catalog['zh-CN']['error.invalidTitle']);
    return true;
  });
});

test('NDJSON handles split Unicode and language-neutral status events', async t => {
  const values = [{type: 'status', code: 'readHistory'}, {type: 'delta', text: '你好'}, {type: 'done', session: {id: 'test'}}];
  const bytes = new TextEncoder().encode(values.map(value => JSON.stringify(value)).join('\n'));
  t.mock.method(globalThis, 'fetch', async () => new Response(new ReadableStream({start(controller) {
    for (let index = 0; index < bytes.length; index += 7) controller.enqueue(bytes.slice(index, index + 7));
    controller.close();
  }})));
  const events = [];
  const result = await streamMessage('test', {}, event => events.push(event));
  assert.deepEqual(events, values);
  assert.equal(result.session.id, 'test');
});

test('network failures carry a translatable code', async t => {
  t.mock.method(globalThis, 'fetch', async () => { throw new TypeError('Failed to fetch'); });
  await assert.rejects(request('/test'), error => error.code === 'networkError');
});

