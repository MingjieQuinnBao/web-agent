import {t} from './preferences.js';
// Native dialog supplies focus trapping and Escape; the page owns its appearance.
export function confirmDelete(titleKey = 'deleteDialogTitle') {
  const heading = document.querySelector('#delete-dialog-title');heading.dataset.i18n=titleKey;heading.textContent=t(titleKey);
  const dialog = document.querySelector('#delete-dialog');
  if (dialog.open) return Promise.resolve(false);
  dialog.returnValue = '';
  return new Promise(resolve => {
    function backdrop(event) {
      if(event.target !== dialog)return;
      const rect=dialog.getBoundingClientRect();
      if(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom)dialog.close('cancel');
    }
    dialog.addEventListener('click',backdrop);
    dialog.addEventListener('close',()=>{
      dialog.removeEventListener('click',backdrop);
      resolve(dialog.returnValue === 'delete');
    },{once:true});
    dialog.showModal();
  });
}
