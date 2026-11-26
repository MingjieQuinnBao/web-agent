"""Local accounts and per-identity application storage."""
from contextlib import closing
from dataclasses import replace
import hashlib, hmac, json, secrets, sqlite3, threading, time
from pathlib import Path
from tempfile import TemporaryDirectory
from http.cookies import SimpleCookie
from ..domain import UserError

def memory_locked(method):
    def locked(self, *args, **kwargs):
        with self.summary_lock:
            return method(self, *args, **kwargs)
    return locked

class MemoryStore:
    def __init__(self, path):
        self.path = path
        self.summary_lock = threading.RLock()
        with self.db() as db, db:
            db.executescript("CREATE TABLE IF NOT EXISTS profile(id INTEGER PRIMARY KEY, value TEXT); CREATE TABLE IF NOT EXISTS memories(id TEXT PRIMARY KEY, text TEXT, scope TEXT, confirmed INTEGER, source TEXT); CREATE TABLE IF NOT EXISTS memory_settings(id INTEGER PRIMARY KEY, enabled INTEGER NOT NULL);")
            db.execute("INSERT OR IGNORE INTO memory_settings VALUES(1,1)")
            db.execute("CREATE TABLE IF NOT EXISTS memory_summary(id INTEGER PRIMARY KEY, fingerprint TEXT, text TEXT)")
            # Preserve existing entries while removing skill-specific visibility.
            db.execute("UPDATE memories SET scope='general', confirmed=1 WHERE scope!='general' OR confirmed=0")
    def db(self):
        return closing(sqlite3.connect(self.path))
    def enabled(self):
        with self.db() as db:
            return bool(db.execute("SELECT enabled FROM memory_settings WHERE id=1").fetchone()[0])
    def get(self):
        with self.db() as db:
            row = db.execute("SELECT value FROM profile WHERE id=1").fetchone()
            items = [dict(zip(('id','text','confirmed','source'), r))
                     for r in db.execute("SELECT id,text,confirmed,source FROM memories")]
            enabled = bool(db.execute("SELECT enabled FROM memory_settings WHERE id=1").fetchone()[0])
        return {"profile": json.loads(row[0]) if row else {}, "memories": items, "memory_enabled": enabled}
    @memory_locked
    def save(self, body):
        profile = body.get('profile')
        items = body.get('memories')
        enabled = body.get('memory_enabled')
        if ('profile' in body and (not isinstance(profile,dict) or set(profile)-{'name','language','preferences','goals'} or any(not isinstance(v,str) or len(v)>2000 for v in profile.values()))
            or 'memories' in body and (not isinstance(items,list) or len(items)>200)
            or 'memory_enabled' in body and not isinstance(enabled,bool)):
            raise UserError('invalidRequest')
        for item in items or []:
            if not isinstance(item,dict) or not isinstance(item.get('text'),str) or not item['text'].strip() or len(item['text'])>2000:
                raise UserError('invalidRequest')
        with self.db() as db, db:
            if profile is not None:
                db.execute("INSERT OR REPLACE INTO profile VALUES(1,?)", (json.dumps(profile,ensure_ascii=False),))
            if enabled is not None:
                db.execute("UPDATE memory_settings SET enabled=? WHERE id=1", (int(enabled),))
            if items is not None:
                old = {r[0]:r[1] for r in db.execute("SELECT id,source FROM memories")}
                db.execute("DELETE FROM memories")
                for item in items:
                    db.execute("INSERT INTO memories VALUES(?,?,?,?,?)", (item.get('id') if item.get('id') in old else secrets.token_hex(16), item['text'].strip(), 'general', 1, old.get(item.get('id'),'user_confirmed')))
        return self.get()
    @memory_locked
    def remember(self, items, source):
        """Persist extracted facts immediately; existing IDs allow factual corrections."""
        if not isinstance(items,list): return []
        changed = []
        with self.db() as db, db:
            if not db.execute("SELECT enabled FROM memory_settings WHERE id=1").fetchone()[0]: return []
            for item in items[:3]:
                text = item if isinstance(item,str) else item.get('text') if isinstance(item,dict) else None
                if not isinstance(text,str) or not 0<len(text.strip())<=1000: continue
                text = text.strip()
                identity = item.get('id') if isinstance(item,dict) else None
                old = db.execute("SELECT text FROM memories WHERE id=?", (identity,)).fetchone() if isinstance(identity,str) else None
                if old:
                    if old[0] == text: continue
                    db.execute("UPDATE memories SET text=?,confirmed=1,source=? WHERE id=?", (text,source,identity))
                else:
                    if db.execute("SELECT 1 FROM memories WHERE text=?", (text,)).fetchone(): continue
                    if db.execute("SELECT COUNT(*) FROM memories").fetchone()[0]>=200: continue
                    identity = secrets.token_hex(16)
                    db.execute("INSERT INTO memories VALUES(?,?,?,?,?)", (identity,text,'general',1,source))
                changed.append({'id':identity,'text':text})
        return changed
    @staticmethod
    def fingerprint(items):
        return hashlib.sha256(json.dumps(items,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    def cached_summary(self, fingerprint):
        with self.db() as db:
            row = db.execute("SELECT text FROM memory_summary WHERE id=1 AND fingerprint=?",(fingerprint,)).fetchone()
        return row[0] if row else None
    def cache_summary(self, fingerprint, text):
        with self.db() as db, db:
            # Never cache a summary over a snapshot that was changed meanwhile.
            items = [dict(zip(('id','text','confirmed','source'),r)) for r in db.execute("SELECT id,text,confirmed,source FROM memories")]
            if self.fingerprint(items) != fingerprint: return False
            db.execute("INSERT OR REPLACE INTO memory_summary VALUES(1,?,?)",(fingerprint,text))
        return True
    def context(self, scope=""):
        data = self.get()
        context = {"profile": data['profile'], "memories": [item for item in data['memories'] if item['confirmed']]}
        if not data['memory_enabled']:
            context = {"profile": {}, "memories": []}
        while context['memories'] and len(json.dumps(context,ensure_ascii=False))>12000:
            context['memories'].pop()
        return json.dumps(context,ensure_ascii=False)

class Accounts:
    def __init__(self, base):
        self.base=base; self.lock=threading.RLock(); self.tokens={}; self.apps={}; self.guests={}
        self.path=base.settings.data_dir/'accounts.sqlite3'
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS accounts(id TEXT PRIMARY KEY, username TEXT UNIQUE, salt TEXT, password TEXT)")
    def authenticate(self, body, register=False):
        username=body.get('username',''); password=body.get('password','')
        if not isinstance(username,str) or not 1<=len(username.strip())<=60 or not isinstance(password,str) or not 8<=len(password)<=200:
            raise UserError('invalidCredentials')
        username=username.strip().casefold()
        with self.lock, closing(sqlite3.connect(self.path)) as db, db:
            row=db.execute("SELECT id,salt,password FROM accounts WHERE username=?",(username,)).fetchone()
            if register:
                if row: raise UserError('accountExists')
                salt=secrets.token_hex(16); uid=secrets.token_hex(16)
                digest=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),300000).hex()
                db.execute("INSERT INTO accounts VALUES(?,?,?,?)",(uid,username,salt,digest))
            else:
                salt=row[1] if row else '00'*16
                digest=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),300000).hex()
                if not row or not hmac.compare_digest(digest,row[2]): raise UserError('invalidCredentials')
                uid=row[0]
            token=secrets.token_hex(32); self.tokens[token]={'id':uid,'username':username}
        return token,self.tokens[token]
    def identity(self, headers):
        cookie=SimpleCookie()
        try: cookie.load(headers.get('Cookie',''))
        except Exception: return None,None
        token=cookie.get('assistant_auth')
        key=token.value if token else ''
        return key,self.tokens.get(key)
    def application(self, headers):
        from ..bootstrap import create_application
        token,user=self.identity(headers)
        with self.lock:
            if user:
                key=user['id']
                if key not in self.apps:
                    settings=replace(self.base.settings,data_dir=self.base.settings.data_dir/'users'/key)
                    app=create_application(settings, model=self.base.chat.model if not self.base.settings.api_key else None, personal_skills=True)
                    app.chat.memory=MemoryStore(settings.data_dir/'memory.sqlite3')
                    self.apps[key]=app
                return self.apps[key],user
            key=headers.get('X-Guest-Token','')
            if len(key)!=32 or any(c not in '0123456789abcdef' for c in key):
                raise UserError('guestExpired')
            for expired in [k for k,v in self.guests.items() if time.monotonic()-v[2]>3600]:
                expired_guest=self.guests.pop(expired,None)
                if expired_guest:expired_guest[1].chat.tasks.cancel_all()
            if key not in self.guests:
                folder=TemporaryDirectory(prefix='assistant-guest-')
                app=create_application(replace(self.base.settings,data_dir=Path(folder.name)), model=self.base.chat.model if not self.base.settings.api_key else None)
                app.chat.tasks.lease=folder
                self.guests[key]=(folder,app,time.monotonic())
            return self.guests[key][1],None
