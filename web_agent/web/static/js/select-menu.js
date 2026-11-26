// Rounded listbox UI over native selects, preserving their values and change handlers.
import {t} from './preferences.js';
let closeActive = null;
export function initSelectMenus() {
  document.querySelectorAll('select').forEach(select => enhance(select));
}
function enhance(select) {
  if (select.dataset.enhanced) return;
  select.dataset.enhanced = 'true';
  const model = select.id === 'model-choice';
  const wrapper = model ? select.parentElement : document.createElement('div');
  if (!model) { wrapper.className='rounded-select';select.before(wrapper);wrapper.append(select); }
  select.hidden = true;
  const trigger=document.createElement('button');trigger.type='button';trigger.className='select-trigger';trigger.id=select.id+'-trigger';
  const fieldLabel=document.querySelector(`label[for="${select.id}"]`);
  if(fieldLabel)fieldLabel.htmlFor=trigger.id;
  trigger.setAttribute('role','combobox');trigger.setAttribute('aria-haspopup','listbox');trigger.setAttribute('aria-expanded','false');
  const text=document.createElement('span');text.className='select-value';
  const arrow=document.createElementNS('http://www.w3.org/2000/svg','svg');arrow.setAttribute('viewBox','0 0 24 24');arrow.setAttribute('aria-hidden','true');arrow.innerHTML='<path d="m6 9 6 6 6-6"/>';
  trigger.append(text,arrow);wrapper.append(trigger);
  const menu=document.createElement('div');menu.className='rounded-select-menu';menu.id=select.id+'-menu';menu.hidden=true;menu.setAttribute('role','listbox');document.body.append(menu);trigger.setAttribute('aria-controls',menu.id);
  let active=0;
  function close(focus=false){menu.hidden=true;trigger.setAttribute('aria-expanded','false');trigger.removeAttribute('aria-activedescendant');if(closeActive===close)closeActive=null;if(focus)trigger.focus();}
  function highlight(index){
    const items=[...menu.children];if(!items.length)return;
    active=(index+items.length)%items.length;
    items.forEach((item,i)=>item.classList.toggle('highlighted',i===active));
    trigger.setAttribute('aria-activedescendant',items[active].id);
    items[active].scrollIntoView({block:'nearest'});
  }
  function commit(index){
    const option=select.options[index];if(!option||option.disabled)return;
    const changed=select.value!==option.value;select.value=option.value;
    sync();close(true);if(changed)select.dispatchEvent(new Event('change',{bubbles:true}));
  }
  function sync(){
    trigger.disabled=select.disabled;
    const label=select.getAttribute('aria-label')||fieldLabel?.textContent||t('model');
    trigger.setAttribute('aria-label',label);menu.setAttribute('aria-label',label);
    text.textContent=select.selectedOptions[0]?.textContent||label;
    menu.replaceChildren();
    [...select.options].forEach((option,i)=>{
      const row=document.createElement('button');row.type='button';row.tabIndex=-1;row.className='select-option';row.id=select.id+'-option-'+i;row.disabled=option.disabled;
      row.setAttribute('role','option');row.setAttribute('aria-selected',String(option.selected));
      const name=document.createElement('span');name.textContent=option.textContent;row.append(name);
      if(option.selected){const check=document.createElementNS('http://www.w3.org/2000/svg','svg');check.setAttribute('viewBox','0 0 24 24');check.setAttribute('aria-hidden','true');check.innerHTML='<path d="m5 12 4 4 10-10"/>';row.append(check);}
      row.addEventListener('click',()=>commit(i));row.addEventListener('pointermove',()=>{if(!row.disabled)highlight(i);});menu.append(row);
    });
    if(select.disabled)close();
  }
  function open(){
    if(trigger.disabled||!select.options.length)return;
    closeActive?.();sync();menu.hidden=false;closeActive=close;trigger.setAttribute('aria-expanded','true');
    const rect=trigger.getBoundingClientRect();
    menu.style.width=`${Math.min(Math.max(220,rect.width),innerWidth-24)}px`;
    const above=rect.top-16,below=innerHeight-rect.bottom-16;
    const upwards=above>=Math.min(menu.scrollHeight,240)||above>below;
    menu.style.maxHeight=`${Math.max(40,Math.min(300,upwards?above:below))}px`;
    menu.style.left=`${Math.max(12,Math.min(rect.right-menu.offsetWidth,innerWidth-menu.offsetWidth-12))}px`;
    menu.style.top=`${upwards?Math.max(8,rect.top-menu.offsetHeight-8):rect.bottom+8}px`;
    highlight(Math.max(0,select.selectedIndex));
  }
  trigger.addEventListener('click',()=>menu.hidden?open():close());
  trigger.addEventListener('keydown',event=>{
    if(['ArrowDown','ArrowUp','Home','End'].includes(event.key)){
      event.preventDefault();const wasClosed=menu.hidden;if(wasClosed)open();
      if(event.key==='Home')highlight(0);else if(event.key==='End')highlight(menu.children.length-1);else if(!wasClosed)highlight(active+(event.key==='ArrowDown'?1:-1));
    }else if((event.key==='Enter'||event.key===' ')&&!menu.hidden){event.preventDefault();commit(active);}
    else if(event.key==='Escape'&&!menu.hidden){event.preventDefault();event.stopPropagation();close(true);}
    else if(event.key==='Tab')close();
  });
  document.addEventListener('click',event=>{if(!wrapper.contains(event.target)&&!menu.contains(event.target))close();});
  document.addEventListener('scroll',event=>{if(!menu.hidden&&!menu.contains(event.target))close();},true);
  window.addEventListener('resize',()=>close());
  document.addEventListener('preferences-changed',()=>{close();sync();});
  document.querySelector('#settings-close')?.addEventListener('click',()=>close());
  document.querySelector('#settings-overlay')?.addEventListener('click',event=>{if(event.target.id==='settings-overlay')close();});
  document.querySelectorAll('[data-settings-tab]').forEach(tab=>tab.addEventListener('click',()=>close()));
  select.addEventListener('change',sync);select.addEventListener('model-sync',sync);
  new MutationObserver(sync).observe(select,{childList:true,subtree:true,attributes:true,attributeFilter:['disabled','selected']});
  sync();
}
