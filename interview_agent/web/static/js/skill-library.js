import {request} from './api.js';
import {t} from './preferences.js';
import {skillTitle} from './skills.js';
import {createIcon} from './icons.js';
import {confirmDelete} from './confirm-dialog.js';
const $=s=>document.querySelector(s);
const make=(tag,cls,text)=>{const el=document.createElement(tag);el.className=cls||'';if(text!==undefined)el.textContent=text;return el;};
export function initSkillLibrary({select,refresh,busy,current}) {
 let entries=[],editable=false,editing=null,references={},working=false;
 const error=(target,e)=>{$(target).textContent=t('error.'+e.code)===('error.'+e.code)?t('account.failed'):t('error.'+e.code);};
 async function action(task,target='#skills-error'){
  if(working)return;working=true;$(target).textContent='';
  try{await task();}catch(e){error(target,e);}finally{working=false;$('#skill-editor-form button[type="submit"]').disabled=false;}
 }
 async function load(){const data=await request('/api/skills');entries=data.skills;editable=data.editable;$('#skills-login-hint').hidden=editable;$('#skill-new').hidden=!editable;$('#skill-import').hidden=!editable;render();}
 function button(label,fn){const b=make('button','',t(label));b.type='button';b.addEventListener('click',()=>action(fn));return b;}
 function render(){
  const list=$('#skill-library');list.replaceChildren();
  for(const origin of ['builtin','personal']){
   const group=make('section','skill-library-group');group.append(make('h3','',t(origin==='builtin'?'builtinSkill':'mySkills')));
   const rows=entries.filter(s=>s.origin===origin);
   if(!rows.length)group.append(make('p','skill-library-empty',t('skillEmpty')));
   for(const s of rows){
    const card=make('article','skill-library-card');const head=make('header');
    head.append(createIcon({'interview-coach':'interview','emotional-companion':'heart','research-assistant':'research'}[s.id]||'general'),make('h4','',s.origin==='personal'?s.title:skillTitle(s.id)));
    const badge=make('span','builtin-skill-badge',t(s.enabled?'skillEnabled':'skillDisabled'));head.append(badge);card.append(head);
    card.append(make('p','',s.description));const controls=make('div','skill-card-actions');
    const use=button(current()===s.id?'skillSelected':'skillUse',async()=>{if(busy())return;await select(s.id);$('#skills-dialog').close();});use.disabled=!s.enabled||busy();controls.append(use);
    controls.append(button('skillView',async()=>{const d=await request('/api/skills/'+s.id);showEditor(d,true);}));
    if(editable){
     controls.append(button(s.origin==='builtin'?'skillCopy':'skillEdit',async()=>showEditor(await request('/api/skills/'+s.id),false,s.origin==='builtin')));
     if(s.origin==='personal'){
      controls.append(button(s.enabled?'skillDisable':'skillEnable',async()=>{const d=await request('/api/skills/'+s.id);await request('/api/skills/'+s.id,{method:'PUT',body:{...d,enabled:!s.enabled}});await refresh();await load();}));
      controls.append(button('delete',async()=>{if(!await confirmDelete('deleteSkillTitle'))return;await request('/api/skills/'+s.id,{method:'DELETE'});await refresh();await load();}));
     }
    }
    controls.append(button('skillExport',async()=>{const data=await request('/api/skills/'+s.id+'/export');const bytes=Uint8Array.from(atob(data.content_base64),c=>c.charCodeAt(0));const url=URL.createObjectURL(new Blob([bytes],{type:'application/zip'}));const a=make('a');a.href=url;a.download=data.name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}));card.append(controls);group.append(card);
   }list.append(group);
  }
 }
 function showEditor(data={},readOnly=false,copy=false){
  $('#skill-editor-form').dataset.readonly=String(readOnly);
  editing=copy?null:data.id||null;references={...(data.references||{})};$('#skill-editor-heading').textContent=t(readOnly?'skillView':editing?'skillEdit':'skillNew');delete $('#skill-editor-heading').dataset.i18n;
  for(const [key,id] of [['title','skill-title'],['description','skill-description'],['instructions','skill-instructions']]){$('#'+id).value=key==='title'&&data.origin==='builtin'?skillTitle(data.id):data[key]||'';$('#'+id).readOnly=readOnly;}
  $('#skill-editor-error').textContent='';$('#skill-editor-form button[type="submit"]').hidden=readOnly;$('#skill-reference-add').hidden=readOnly;$('#skill-editor').dataset.enabled=String(data.enabled!==false);renderReferences(readOnly);$('#skill-editor').showModal();
 }
 function renderReferences(readOnly=false){
  $('#skill-references').replaceChildren();for(const [name,text] of Object.entries(references)){
   const row=make('details','skill-reference');row.append(make('summary','',name));const content=make('textarea');content.value=text;content.maxLength=20000;content.readOnly=readOnly;content.setAttribute('aria-label',name);content.addEventListener('input',()=>references[name]=content.value);row.append(content);
   if(!readOnly){const remove=make('button','',t('account.remove'));remove.type='button';remove.addEventListener('click',()=>{delete references[name];renderReferences();});row.append(remove);}$('#skill-references').append(row);
  }
 }
 $('#skills-open').addEventListener('click',()=>{if(!$('#skills-dialog').open)$('#skills-dialog').showModal();action(load);});
 $('#skills-close').addEventListener('click',()=>$('#skills-dialog').close());
 $('#skills-dialog').addEventListener('close',()=>$('#skills-open').focus());
 $('#skill-editor-close').addEventListener('click',()=>$('#skill-editor').close());
 $('#skill-new').addEventListener('click',()=>showEditor());
 $('#skill-editor-form').addEventListener('submit',event=>{event.preventDefault();if($('#skill-editor-form').dataset.readonly==='true')return;action(async()=>{if(!$('#skill-editor-form').reportValidity())return;$('#skill-editor-form button[type="submit"]').disabled=true;
  const data={title:$('#skill-title').value,description:$('#skill-description').value,instructions:$('#skill-instructions').value,references,enabled:$('#skill-editor').dataset.enabled==='true'};
  await request('/api/skills'+(editing?'/'+editing:''),{method:editing?'PUT':'POST',body:data});$('#skill-editor').close();await refresh();await load();
 },'#skill-editor-error');});
 $('#skill-reference-add').addEventListener('click',()=>$('#skill-reference-file').click());
 $('#skill-reference-file').addEventListener('change',event=>action(async()=>{for(const file of event.target.files){if(file.size>60000)throw {code:'invalidSkill'};references[file.name]=await file.text();}renderReferences();event.target.value='';},'#skill-editor-error'));
 $('#skill-import').addEventListener('click',()=>$('#skill-import-file').click());
 $('#skill-import-file').addEventListener('change',event=>action(async()=>{const file=event.target.files[0];event.target.value='';if(!file)return;if(file.size>1500000)throw {code:'invalidSkill'};const bytes=new Uint8Array(await file.arrayBuffer());let binary='';for(const byte of bytes)binary+=String.fromCharCode(byte);await request('/api/skills/import',{method:'POST',body:{content_base64:btoa(binary)}});await refresh();await load();}));
 document.addEventListener('preferences-changed',()=>{if($('#skills-dialog').open)render();});
}
