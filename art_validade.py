from datetime import date, timedelta, datetime

def ensure(c):
 with c:
  c.execute('CREATE TABLE IF NOT EXISTS art_validade (pmoc INTEGER PRIMARY KEY REFERENCES t3(id) ON DELETE CASCADE, validade TEXT NOT NULL, lembrar TEXT, identidade TEXT NOT NULL)')

def identity(row):
 return '|'.join(str(row[i] or '') for i in (2,4,6))

def get(c,pmoc):
 r=c.execute('SELECT validade FROM art_validade WHERE pmoc=?',(pmoc,)).fetchone()
 return date.fromisoformat(r[0]).strftime('%d/%m/%Y') if r else ''

def put(c,pmoc,value):
 row=c.execute('SELECT * FROM t3 WHERE id=?',(pmoc,)).fetchone()
 if not value:
  c.execute('DELETE FROM art_validade WHERE pmoc=?',(pmoc,));return
 d=datetime.strptime(value,'%d/%m/%Y').date()
 if d.strftime('%d/%m/%Y')!=value:raise ValueError('Use DD/MM/AAAA')
 c.execute('INSERT INTO art_validade VALUES (?,?,NULL,?) ON CONFLICT(pmoc) DO UPDATE SET lembrar=CASE WHEN validade=excluded.validade AND identidade=excluded.identidade THEN lembrar ELSE NULL END, validade=excluded.validade, identidade=excluded.identidade',(pmoc,d.isoformat(),identity(row)))

def due(c,today=None):
 today=today or date.today()
 return c.execute('SELECT a.pmoc,a.validade,p.f0,p.f5,cl.f0 FROM art_validade a JOIN t3 p ON p.id=a.pmoc JOIN t1 cl ON cl.id=p.f1 WHERE a.validade<=? AND (a.lembrar IS NULL OR a.lembrar<=?) AND a.identidade=CAST(p.f1 AS TEXT)||\'|\'||COALESCE(CAST(p.f3 AS TEXT),\'\')||\'|\'||COALESCE(p.f5,\'\') ORDER BY a.validade',( (today+timedelta(days=30)).isoformat(),today.isoformat())).fetchall()

def snooze(c,pmoc,days,today=None):
 with c:c.execute('UPDATE art_validade SET lembrar=? WHERE pmoc=?',((today or date.today()) .__add__(timedelta(days=days)).isoformat() if days else None,pmoc))
