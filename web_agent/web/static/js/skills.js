import {t} from './preferences.js';
import {createIcon} from './icons.js';

const titles = {'interview-coach': 'skillInterview', 'emotional-companion': 'skillEmotional',
  'research-assistant': 'skillResearch'};
const symbols = {'interview-coach': 'interview', 'emotional-companion': 'heart', 'research-assistant': 'research'};
let knownSkills = [];
export const skillTitle = id => titles[id] ? t(titles[id]) : knownSkills.find(s=>s.id===id)?.title || id || t('skillGeneral');
export function renderSkills(skills, selected, onSelect, busy = false) {
  knownSkills = skills;
  const chip = document.querySelector('#active-skill');
  chip.hidden = selected === 'auto';
  document.querySelector('#active-skill-name').textContent = selected === 'auto' ? '' : skillTitle(selected);
  document.querySelector('#clear-skill').hidden = selected === 'auto';
  document.querySelector('#clear-skill').disabled = busy;
}
export function closeTools() {
  document.querySelector('#tools-menu').hidden = true;
  document.querySelector('#tools-toggle').setAttribute('aria-expanded', 'false');
}
