// Shared symbols for static navigation and dynamically rendered skill menus.
const symbols = new Set(['general', 'interview', 'heart', 'research', 'user']);
export function createIcon(name, className = 'tool-icon') {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  svg.setAttribute('focusable', 'false');
  svg.classList.add(className);
  const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
  use.setAttribute('href', `/static/icons.svg#${symbols.has(name) ? name : 'general'}`);
  svg.append(use);
  return svg;
}
