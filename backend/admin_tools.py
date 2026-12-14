import os, sqlite3, sys
from pathlib import Path
path=Path(os.getenv('DATABASE_PATH',Path(__file__).parent/'civicbridge.db'))
if len(sys.argv)!=2: raise SystemExit('Usage: python admin_tools.py user@example.com')
with sqlite3.connect(path) as con:
    cur=con.execute("UPDATE users SET role='Admin' WHERE email=?",(sys.argv[1].strip().lower(),))
    if cur.rowcount==0: raise SystemExit('No account found. Register this email first.')
print('Admin role assigned. Restart backend if needed.')
