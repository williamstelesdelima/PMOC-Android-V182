from datetime import date, datetime, timedelta

def ensure(c):
 with c:c.execute('CREATE TABLE IF NOT EXISTS pmoc_alerta (pmoc INTEGER PRIMARY KEY REFERENCES t3(id) ON DELETE CASCADE, identidade TEXT NOT NULL, lembrar TEXT NOT NULL)')

def due(c,today=None):
 today=today or date.today(); result=[]
 for r in c.execute('SELECT p.id,p.f6,p.f0,p.f5,cl.f0,p.f1,a.identidade,a.lembrar FROM t3 p JOIN t1 cl ON cl.id=p.f1 LEFT JOIN pmoc_alerta a ON a.pmoc=p.id'):
  try:end=datetime.strptime(r[1],'%d/%m/%Y').date()
  except (ValueError,TypeError):continue
  identity=f'{r[5]}|{r[1]}'
  if end<=today+timedelta(days=30) and not (r[6]==identity and r[7]>today.isoformat()):result.append((r[0],end,r[2],r[3],r[4],identity))
 return sorted(result,key=lambda r:r[1])

def snooze(c,r,day):
 with c:c.execute('INSERT OR REPLACE INTO pmoc_alerta VALUES (?,?,?)',(r[0],r[5],day.isoformat()))
