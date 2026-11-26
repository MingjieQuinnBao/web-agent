import {t} from './preferences.js';
import {request, guestToken} from './api.js';
let user=null;
export const currentUser=()=>user;
const $=s=>document.querySelector(s);
function closeAccountMenu(){$('#account-menu').hidden=true;$('#account-trigger').setAttribute('aria-expanded','false');}
function errorText(e){const key='error.'+e.code;return t(key)===key?t('account.failed'):t(key);}
export async function initAccount(){
 user=(await request('/api/auth/me')).user;
 document.body.dataset.guest=String(!user);
 function updateIdentityLabel(){const label=user?.username || t('account.guest');$('#account-name').textContent=label;$('#account-trigger').setAttribute('aria-label',label);$('#account-trigger').title=label;}
 updateIdentityLabel();document.addEventListener('preferences-changed',updateIdentityLabel);
 if(!user){$('#diagnostics-link').hidden=true;$('#export').addEventListener('click',async event=>{event.preventDefault();const data=await request($('#export').getAttribute('href'));const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));const link=document.createElement('a');link.href=url;link.download='temporary-conversation.json';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});}
 $('#account-login').hidden=Boolean(user);$('#profile-open').hidden=!user;$('#account-logout').hidden=!user;
 $('#account-trigger').addEventListener('click',()=>{const menu=$('#account-menu');menu.hidden=!menu.hidden;$('#account-trigger').setAttribute('aria-expanded',String(!menu.hidden));});
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('#account-menu').hidden){closeAccountMenu();$('#account-trigger').focus();}});
 document.addEventListener('click',e=>{if(!e.target.closest('.account-area')){$('#account-menu').hidden=true;$('#account-trigger').setAttribute('aria-expanded','false');}});
 $('#account-login').addEventListener('click',()=>{closeAccountMenu();$('#account-dialog').showModal();});
 $('#account-close').addEventListener('click',()=>$('#account-dialog').close());
 async function auth(register){
  if(!$('#account-form').reportValidity())return;
  $('#account-error').textContent='';
  try{await request('/api/auth/'+(register?'register':'login'),{method:'POST',body:{username:$('#account-username').value,password:$('#account-password').value}});location.href='/';}catch(e){$('#account-error').textContent=errorText(e);}
 }
 $('#account-form').addEventListener('submit',e=>{e.preventDefault();auth(false);});$('#account-register').addEventListener('click',()=>auth(true));
 $('#account-logout').addEventListener('click',async()=>{await request('/api/auth/logout',{method:'POST',body:{}});location.href='/';});
 $('#profile-open').addEventListener('click',async()=>{closeAccountMenu();try{const data=await request('/api/profile');for(const key of ['name','language','preferences','goals'])$('#profile-'+key).value=data.profile[key]||'';$('#memory-enabled').checked=data.memory_enabled;$('#profile-error').textContent='';$('#profile-dialog').showModal();}catch(error){console.error(error);}});
 $('#profile-close').addEventListener('click',()=>$('#profile-dialog').close());
 $('#memory-enabled').addEventListener('change',async e=>{const input=e.target;input.disabled=true;$('#profile-error').textContent='';try{await request('/api/profile',{method:'PUT',body:{memory_enabled:input.checked}});}catch(error){input.checked=!input.checked;$('#profile-error').textContent=errorText(error);}finally{input.disabled=false;}});
 let memoryRevision='', summaryBusy=false;
 function summaryState(busy){summaryBusy=busy;for(const id of ['memory-edit','memory-save','memory-delete'])$('#'+id).disabled=busy;$('#memory-loading').hidden=!busy;}
 function showSummary(data){memoryRevision=data.revision;$('#memory-summary').value=data.summary;$('#memory-summary').readOnly=true;$('#memory-save').hidden=true;$('#memory-edit').hidden=false;$('#memory-empty').hidden=Boolean(data.summary);$('#memory-delete').disabled=!data.summary;}
 async function loadSummary(){
  memoryRevision='';$('#memory-summary').value='';$('#memory-error').textContent='';$('#memory-retry').hidden=true;$('#memory-empty').hidden=true;summaryState(true);
  try{const data=await request('/api/profile/summary',{method:'POST',body:{}});summaryState(false);showSummary(data);}catch(error){summaryState(false);for(const id of ['memory-edit','memory-save','memory-delete'])$('#'+id).disabled=true;$('#memory-error').textContent=errorText(error);$('#memory-retry').hidden=false;}
 }
 async function openMemory(){if($('#memory-dialog').open)return;$('#memory-dialog').showModal();await loadSummary();}
 $('#memory-manage').addEventListener('click',openMemory);
 document.addEventListener('open-memory',()=>{if(user)openMemory();});
 $('#memory-close').addEventListener('click',()=>$('#memory-dialog').close());
 $('#memory-retry').addEventListener('click',loadSummary);
 $('#memory-edit').addEventListener('click',()=>{$('#memory-summary').readOnly=false;$('#memory-summary').focus();$('#memory-save').hidden=false;$('#memory-edit').hidden=true;});
 async function saveSummary(text){
  if(summaryBusy)return;summaryState(true);$('#memory-error').textContent='';
  try{const data=await request('/api/profile/summary',{method:'PUT',body:{summary:text,revision:memoryRevision}});summaryState(false);showSummary(data);}catch(error){summaryState(false);$('#memory-error').textContent=errorText(error);$('#memory-retry').hidden=false;}
 }
 $('#memory-form').addEventListener('submit',e=>{e.preventDefault();saveSummary($('#memory-summary').value);});
 $('#memory-delete').addEventListener('click',()=>saveSummary(''));
 $('#profile-form').addEventListener('submit',async e=>{e.preventDefault();const profile=Object.fromEntries(['name','language','preferences','goals'].map(key=>[key,$('#profile-'+key).value]));try{await request('/api/profile',{method:'PUT',body:{profile}});$('#profile-dialog').close();}catch(error){$('#profile-error').textContent=errorText(error);}});
 for(const id of ['account-dialog','profile-dialog','memory-dialog'])$('#'+id).addEventListener('close',()=>{if(!document.querySelector('dialog[open]'))$('#account-trigger').focus();});
 if(!user)window.addEventListener('pagehide',()=>fetch('/api/auth/guest/end',{method:'POST',headers:{'X-Guest-Token':guestToken},keepalive:true}).catch(()=>{}));
}
