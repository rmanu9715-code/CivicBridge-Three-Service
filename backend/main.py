import os, sqlite3, csv, io
from pathlib import Path
from datetime import datetime, timedelta
from fastapi import FastAPI, HTTPException, Depends, Header
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, EmailStr
from werkzeug.security import generate_password_hash, check_password_hash
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired

BASE = Path(__file__).parent
DB_PATH = Path(os.getenv('DATABASE_PATH', str(BASE / 'civicbridge.db')))
SECRET = os.getenv('SECRET_KEY', 'CHANGE_THIS_SECRET_BEFORE_DEPLOYMENT')
serializer = URLSafeTimedSerializer(SECRET, salt='civicbridge-auth')
app = FastAPI(title='CivicBridge API', version='1.0.0')
origins = [x.strip() for x in os.getenv('CORS_ORIGINS', '*').split(',')]
app.add_middleware(CORSMiddleware, allow_origins=['*'] if '*' in origins else origins, allow_credentials=True, allow_methods=['*'], allow_headers=['*'])

def db():
    con=sqlite3.connect(DB_PATH); con.row_factory=sqlite3.Row; con.execute('PRAGMA foreign_keys=ON'); return con

def init_db():
    with db() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,email TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL,role TEXT NOT NULL DEFAULT 'Student',organisation TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS issues(id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT NOT NULL,category TEXT NOT NULL,location TEXT,urgency TEXT NOT NULL,description TEXT NOT NULL,impact TEXT,user_id INTEGER NOT NULL,status TEXT NOT NULL DEFAULT 'Open',created_at TEXT DEFAULT CURRENT_TIMESTAMP,FOREIGN KEY(user_id) REFERENCES users(id));
        CREATE TABLE IF NOT EXISTS comments(id INTEGER PRIMARY KEY AUTOINCREMENT,issue_id INTEGER NOT NULL,user_id INTEGER NOT NULL,body TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP,FOREIGN KEY(issue_id) REFERENCES issues(id) ON DELETE CASCADE,FOREIGN KEY(user_id) REFERENCES users(id));
        CREATE TABLE IF NOT EXISTS votes(issue_id INTEGER NOT NULL,user_id INTEGER NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(issue_id,user_id),FOREIGN KEY(issue_id) REFERENCES issues(id) ON DELETE CASCADE,FOREIGN KEY(user_id) REFERENCES users(id));''')
init_db()

class Register(BaseModel): name:str; email:EmailStr; password:str; role:str='Student'; organisation:str=''
class Login(BaseModel): email:EmailStr; password:str
class IssueIn(BaseModel): title:str; category:str; location:str=''; urgency:str='Medium'; description:str; impact:str=''
class CommentIn(BaseModel): body:str
class StatusIn(BaseModel): status:str

# AI helper kept as a transparent rule-based fallback; Gemini can be added with GEMINI_API_KEY.
def analyse(text):
    t=text.lower(); rules={'Education':['school','student','teacher','college','library','learning'],'Healthcare':['hospital','health','doctor','clinic','medicine'],'Environment':['pollution','waste','plastic','tree','climate'],'Transport':['bus','road','traffic','transport'],'Public safety':['safety','crime','streetlight','accident'],'Accessibility':['wheelchair','disability','accessible','ramp'],'Water & sanitation':['toilet','drain','sewage','sanitation','drinking water'],'Employment':['job','employment','unemployment','livelihood']}
    scores={k:sum(w in t for w in v) for k,v in rules.items()}; cat=max(scores,key=scores.get) if max(scores.values(),default=0) else 'Other'
    urgency='High' if any(w in t for w in ['urgent','critical','unsafe','danger','emergency']) else 'Medium'
    return {'summary':'This appears to be a community-level challenge. Validate its scale and causes with affected people.','category':cat,'urgency':urgency,'steps':['Speak with people directly affected and document the issue respectfully.','Identify the local authority, university group or industry partner relevant to this challenge.','Define a small, measurable pilot and agree how its impact will be evaluated.'],'source_note':'Rule-based analysis is active.'}

def current_user(authorization: str=Header(default='')):
    if not authorization.startswith('Bearer '): raise HTTPException(401,'Please sign in.')
    try: uid=serializer.loads(authorization[7:],max_age=60*60*24*7)
    except (BadSignature,SignatureExpired): raise HTTPException(401,'Session expired. Please sign in again.')
    with db() as c: u=c.execute('SELECT id,name,email,role,organisation FROM users WHERE id=?',(uid,)).fetchone()
    if not u: raise HTTPException(401,'Account not found.')
    return dict(u)
def admin_user(u=Depends(current_user)):
    if u['role']!='Admin': raise HTTPException(403,'Admin access only.')
    return u
def issue_rows(where='',args=()):
    with db() as c: rows=c.execute(f'''SELECT i.*,u.name reporter,(SELECT COUNT(*) FROM votes v WHERE v.issue_id=i.id) votes FROM issues i JOIN users u ON u.id=i.user_id {where} ORDER BY i.created_at DESC''',args).fetchall()
    return [dict(x) for x in rows]

@app.get('/')
def health(): return {'service':'CivicBridge API','status':'online','docs':'/docs'}
@app.post('/api/register')
def register(x:Register):
    if len(x.password)<8: raise HTTPException(400,'Password must contain at least 8 characters.')
    if x.role not in ['Student','University representative','Industry representative']: raise HTTPException(400,'Invalid account role.')
    try:
        with db() as c: c.execute('INSERT INTO users(name,email,password_hash,role,organisation) VALUES(?,?,?,?,?)',(x.name.strip(),x.email.lower(),generate_password_hash(x.password),x.role,x.organisation.strip()))
    except sqlite3.IntegrityError: raise HTTPException(409,'An account with this email already exists.')
    return {'message':'Account created. Please sign in.'}
@app.post('/api/login')
def login(x:Login):
    with db() as c: u=c.execute('SELECT * FROM users WHERE email=?',(x.email.lower(),)).fetchone()
    if not u or not check_password_hash(u['password_hash'],x.password): raise HTTPException(401,'Incorrect email or password.')
    return {'token':serializer.dumps(u['id']),'user':{'id':u['id'],'name':u['name'],'email':u['email'],'role':u['role'],'organisation':u['organisation']}}
@app.get('/api/me')
def me(u=Depends(current_user)): return u
@app.get('/api/stats')
def stats(u=Depends(current_user)):
    with db() as c: return {'total':c.execute('SELECT COUNT(*) FROM issues').fetchone()[0],'open':c.execute("SELECT COUNT(*) FROM issues WHERE status IN ('Open','In progress')").fetchone()[0],'comments':c.execute('SELECT COUNT(*) FROM comments').fetchone()[0],'users':c.execute('SELECT COUNT(*) FROM users').fetchone()[0]}
@app.get('/api/issues')
def issues(u=Depends(current_user)): return issue_rows()
@app.post('/api/issues')
def create_issue(x:IssueIn,u=Depends(current_user)):
    if len(x.title.strip())<5 or len(x.description.strip())<20: raise HTTPException(400,'Title must be 5+ characters and description 20+ characters.')
    with db() as c: cur=c.execute('INSERT INTO issues(title,category,location,urgency,description,impact,user_id) VALUES(?,?,?,?,?,?,?)',(x.title.strip(),x.category,x.location,x.urgency,x.description.strip(),x.impact,u['id'])); iid=cur.lastrowid
    return {'id':iid,'reference':f'CB-{iid:04d}'}
@app.get('/api/issues/{iid}/comments')
def comments(iid:int,u=Depends(current_user)):
    with db() as c: rows=c.execute('SELECT c.id,c.body,c.created_at,u.name author FROM comments c JOIN users u ON u.id=c.user_id WHERE c.issue_id=? ORDER BY c.created_at',(iid,)).fetchall()
    return [dict(r) for r in rows]
@app.post('/api/issues/{iid}/comments')
def add_comment(iid:int,x:CommentIn,u=Depends(current_user)):
    if len(x.body.strip())<5: raise HTTPException(400,'Please add a little more detail.')
    with db() as c:
        if not c.execute('SELECT id FROM issues WHERE id=?',(iid,)).fetchone(): raise HTTPException(404,'Challenge not found.')
        c.execute('INSERT INTO comments(issue_id,user_id,body) VALUES(?,?,?)',(iid,u['id'],x.body.strip()))
    return {'message':'Contribution posted.'}
@app.post('/api/issues/{iid}/vote')
def vote(iid:int,u=Depends(current_user)):
    with db() as c:
        if not c.execute('SELECT id FROM issues WHERE id=?',(iid,)).fetchone(): raise HTTPException(404,'Challenge not found.')
        c.execute('INSERT OR IGNORE INTO votes(issue_id,user_id) VALUES(?,?)',(iid,u['id']))
    return {'message':'Support recorded.'}
@app.post('/api/analyse')
def ai(x:CommentIn,u=Depends(current_user)):
    if len(x.body.strip())<20: raise HTTPException(400,'Enter at least 20 characters.')
    return analyse(x.body)
@app.get('/api/admin/issues')
def admin_issues(u=Depends(admin_user)): return issue_rows()
@app.patch('/api/admin/issues/{iid}')
def set_status(iid:int,x:StatusIn,u=Depends(admin_user)):
    if x.status not in ['Open','In progress','Resolved','Closed']: raise HTTPException(400,'Invalid status.')
    with db() as c:
        cur=c.execute('UPDATE issues SET status=? WHERE id=?',(x.status,iid))
        if not cur.rowcount: raise HTTPException(404,'Challenge not found.')
    return {'message':'Status updated.'}
@app.delete('/api/admin/issues/{iid}')
def remove_issue(iid:int,u=Depends(admin_user)):
    with db() as c:
        cur=c.execute('DELETE FROM issues WHERE id=?',(iid,))
        if not cur.rowcount: raise HTTPException(404,'Challenge not found.')
    return {'message':'Challenge deleted.'}
@app.get('/api/admin/export.csv')
def export_csv(u=Depends(admin_user)):
    rows=issue_rows(); out=io.StringIO(); fields=['id','title','category','location','urgency','description','impact','reporter','status','votes','created_at']; w=csv.DictWriter(out,fieldnames=fields); w.writeheader(); w.writerows([{k:r.get(k,'') for k in fields} for r in rows]); return {'csv':out.getvalue()}
