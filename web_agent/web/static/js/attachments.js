import {t} from './preferences.js';

const icon = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3h8l4 4v14H6zM14 3v5h4M9 12h6M9 16h6"/></svg>';
const closeIcon = '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="m4 4 8 8m0-8-8 8"/></svg>';

export function attachmentCard(document, remove = null) {
  const card = window.document.createElement('div'); card.className = 'attachment-card';
  const open = window.document.createElement('button'); open.type = 'button';
  open.className = 'attachment-open'; open.dataset.documentId = document.id;
  const glyph = window.document.createElement('span'); glyph.className = 'attachment-icon'; glyph.innerHTML = icon;
  if(document.metadata?.kind==='image'){
    card.classList.add('image-attachment');
    const image=window.document.createElement('img');image.src=document.metadata.thumbnail;image.alt=document.name;glyph.replaceChildren(image);
  }
  const copy = window.document.createElement('span'); copy.className = 'attachment-copy';
  const name = window.document.createElement('strong'); name.textContent = document.name; name.title = document.name;
  const format = window.document.createElement('small');
  format.textContent = (document.metadata?.format || document.name.split('.').pop() || 'FILE').replace('.', '').toUpperCase();
  copy.append(name, format); open.append(glyph, copy); card.append(open);
  if (remove) {
    const button = window.document.createElement('button'); button.type = 'button'; button.className = 'attachment-remove';
    button.setAttribute('aria-label', t('removeAttachment', {name: document.name}));
    button.innerHTML = closeIcon; button.addEventListener('click', () => remove(document.id));
    card.append(button);
  }
  return card;
}

export function renderDraftAttachments(documents, remove, busy = false) {
  const container = document.querySelector('#draft-attachments');
  container.replaceChildren(...documents.map(item => attachmentCard(item, remove)));
  for (const button of container.querySelectorAll('button')) button.disabled = busy;
}
