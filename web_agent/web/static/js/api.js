export const guestToken = crypto.randomUUID().replaceAll('-', '');
// JSON and NDJSON transports, independent of DOM and application state.
export class ApiError extends Error {
  constructor(code, params = {}, status = 0) {
    super(code);
    this.code = code;
    this.params = params;
    this.status = status;
  }
}

async function fetchResponse(path, options) {
  try { return await fetch(path, {...options, headers: {...options.headers, 'X-Guest-Token': guestToken}}); }
  catch (_) { throw new ApiError('networkError'); }
}

async function parseResponse(response) {
  let value;
  try { value = await response.json(); }
  catch (_) { throw new ApiError('invalidJSON', {}, response.status); }
  if (!response.ok) throw new ApiError(value.code || 'invalidRequest', value.params, response.status);
  return value;
}

export async function request(path, {method = 'GET', body} = {}) {
  const response = await fetchResponse(path, {method, credentials: 'same-origin',
    headers: body === undefined ? {} : {'Content-Type': 'application/json'},
    body: body === undefined ? undefined : JSON.stringify(body)});
  return parseResponse(response);
}

export async function streamMessage(sessionId, body, onEvent, endpoint = 'messages') {
  const response = await fetchResponse(`/api/sessions/${sessionId}/${endpoint}`, {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
  });
  if (!response.ok) await parseResponse(response);
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '', result = null;
  function consume(line) {
    if (!line.trim()) return;
    const event = JSON.parse(line);
    if (event.type === 'error') throw new ApiError(event.code || 'internalError', event.params);
    if (event.type === 'done') result = event;
    onEvent(event);
  }
  try {
    for (;;) {
      const {value, done} = await reader.read();
      buffer += decoder.decode(value, {stream: !done});
      const lines = buffer.split('\n');
      buffer = lines.pop();
      lines.forEach(consume);
      if (done) break;
    }
    consume(buffer);
    if (!result) throw new ApiError('interruptedStream');
    return result;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError('interruptedStream');
  } finally {
    await reader.cancel();
    reader.releaseLock();
  }
}

export function encodeFile(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result.split(',')[1]);
    reader.onerror = () => reject(new ApiError('readFileFailed'));
    reader.readAsDataURL(file);
  });
}
