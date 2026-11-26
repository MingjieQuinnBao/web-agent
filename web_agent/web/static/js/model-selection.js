// Persist concrete model IDs; legacy "auto" resolves to Flash when available.
export function resolveModelId(saved, available) {
  if (saved && saved !== 'auto' && available.includes(saved)) return saved;
  return available.includes('deepseek-flash') ? 'deepseek-flash' : available[0] || '';
}
