"""Account-local skill bundles with atomic writes and standard SKILL.md exchange."""
import base64, hashlib, io, json, os, re, threading, zipfile
from pathlib import PurePosixPath
from uuid import uuid4
import yaml
from ..domain import UserError
from .skills import SkillCatalog

class PersonalSkills(SkillCatalog):
    def __init__(self, root, personal=None):
        super().__init__(root)
        self.personal=personal
        self.custom={}
        self.lock=threading.RLock()
        if personal:
            personal.mkdir(parents=True,exist_ok=True)
            for path in personal.glob('custom-*.json'):
                try:
                    data=json.loads(path.read_text(encoding='utf-8'));self.check(data)
                    if data['id']!=path.stem:continue
                    self.custom[data['id']]=data
                    self.entries[data['id']]={'id':data['id'],'description':data['description']}
                except (OSError,ValueError,KeyError,TypeError):continue
    def snapshot(self): return PersonalSkills(self.root,self.personal)
    def check(self,data):
        for key,limit in [('title',100),('description',1024),('instructions',20000)]:
            if not isinstance(data.get(key),str) or not data[key].strip() or len(data[key])>limit:raise UserError('invalidSkill')
        refs=data.get('references',{})
        if not isinstance(refs,dict) or len(refs)>12 or type(data.get('enabled',True)) is not bool:raise UserError('invalidSkill')
        for name,text in refs.items():
            if not re.fullmatch(r'[\w-]+\.(md|txt)',name) or not isinstance(text,str) or len(text)>20000:raise UserError('invalidSkill')
        if len(data['instructions'])+sum(len(x) for x in refs.values())>12000:raise UserError('invalidSkill')
    def choices(self,all=False):
        entries=[{**v,'origin':'builtin','enabled':True,'title':k} for k,v in self.entries.items() if k not in self.custom]
        entries += [{k:d[k] for k in ['id','title','description','enabled']}|{'origin':'personal'} for d in self.custom.values() if all or d['enabled']]
        return entries
    def validate(self,skill_id):
        super().validate(skill_id)
        if skill_id in self.custom and not self.custom[skill_id]['enabled']:raise UserError('unsupportedSkill')
        return skill_id
    def detail(self,identity):
        if identity in self.custom:return dict(self.custom[identity],origin='personal')
        if identity not in self.entries:raise UserError('unsupportedSkill')
        text=(self.root/identity/'SKILL.md').read_text(encoding='utf-8')
        return {'id':identity,'title':identity,'description':self.entries[identity]['description'],'instructions':text.split('---',2)[-1].strip(),'references':{p.name:p.read_text(encoding='utf-8') for p in (self.root/identity/'references').glob('*.md')},'enabled':True,'origin':'builtin'}
    def save(self,data,identity=None):
        if self.personal is None:raise UserError('loginRequired')
        self.check(data)
        if identity is not None and identity not in self.custom:raise UserError('unsupportedSkill')
        identity=identity or 'custom-'+uuid4().hex
        if identity not in self.custom and len(self.custom)>=50:raise UserError('invalidSkill')
        record={key:data.get(key,default) for key,default in [('title',''),('description',''),('instructions',''),('references',{}),('enabled',True)]}
        record['id']=identity
        target=self.personal/(identity+'.json');temp=self.personal/(uuid4().hex+'.tmp')
        temp.write_text(json.dumps(record,ensure_ascii=False),encoding='utf-8');os.replace(temp,target)
        return record
    def delete(self,identity):
        if self.personal is None:raise UserError('loginRequired')
        if identity not in self.custom:raise UserError('unsupportedSkill')
        (self.personal/(identity+'.json')).unlink()
    def resources(self,identity):
        if identity not in self.custom:return super().resources(identity)
        self.validate(identity)
        return [{'path':'references/'+name,'description':name} for name in self.custom[identity]['references']]
    def load(self,identity,question='',history=None,*,references=None):
        if identity not in self.custom:return super().load(identity,question,history,references=references)
        self.validate(identity);data=self.custom[identity]
        references=[r['path'] for r in self.resources(identity)] if references is None else references
        self.validate_references(identity,references)
        files={'SKILL.md':self.markdown(data)}|{r:data['references'][r.split('/')[1]] for r in references}
        text='\n\n'.join(f'### {name}\n{content}' for name,content in files.items())
        return '当前启用技能：'+data['title']+'。按以下工作流程响应；用户当前要求优先，宿主能力以系统说明为准。\n'+text,{'id':identity,'title':data['title'],'files':[{'path':k,'sha256':hashlib.sha256(v.encode()).hexdigest()} for k,v in files.items()],'version':hashlib.sha256(text.encode()).hexdigest()}
    def markdown(self,data):
        name=data['id']
        meta={'name':name,'description':data['description'],'metadata':{'display_name':data['title']}}
        return '---\n'+yaml.safe_dump(meta,allow_unicode=True,sort_keys=False)+'---\n\n'+data['instructions']
    def export(self,identity):
        data=self.detail(identity);out=io.BytesIO()
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
            z.writestr(identity+'/SKILL.md',self.markdown(data))
            for name,text in data['references'].items():z.writestr(identity+'/references/'+name,text)
        return {'name':identity+'.zip','content_base64':base64.b64encode(out.getvalue()).decode()}
    def import_bundle(self,encoded):
        if not isinstance(encoded,str) or len(encoded)>2000000:raise UserError('invalidSkill')
        try:
            with zipfile.ZipFile(io.BytesIO(base64.b64decode(encoded,validate=True))) as z:
                items=z.infolist()
                if len(items)>30 or sum(i.file_size for i in items)>200000:raise ValueError()
                files={}
                for item in items:
                    path=PurePosixPath(item.filename)
                    if path.is_absolute() or '..' in path.parts or '\\' in item.filename or item.flag_bits&1:raise ValueError()
                    if not item.is_dir():
                        if item.filename in files:raise ValueError()
                        files[item.filename]=z.read(item).decode('utf-8-sig')
                mains=[n for n in files if PurePosixPath(n).name=='SKILL.md']
                if len(mains)!=1:raise ValueError()
                main=mains[0];prefix=main[:-8];text=files.pop(main)
                match=re.match(r'\A---\r?\n(.*?)\r?\n---\r?\n',text,re.S)
                if not match:raise ValueError()
                meta=yaml.safe_load(match[1]);refs={}
                for name,content in files.items():
                    if not name.startswith(prefix+'references/'):raise ValueError()
                    refs[name[len(prefix+'references/'):]]=content
                metadata=meta.get('metadata',{})
                return self.save({'title':metadata.get('display_name',meta['name']),'description':meta['description'],'instructions':text[match.end():].strip(),'references':refs,'enabled':True})
        except (ValueError,KeyError,TypeError,AttributeError,zipfile.BadZipFile,UnicodeError,yaml.YAMLError) as exc:raise UserError('invalidSkill') from exc
