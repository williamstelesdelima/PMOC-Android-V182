import manutencao_db as md
import sqlite3, os, csv, json, shutil, calendar, secrets, io, base64
from pathlib import Path
from datetime import date, datetime, timedelta
ROOT=Path(os.environ['PMOC_DATA']); ROOT.mkdir(parents=True,exist_ok=True)
DB=ROOT/'pmoc.sqlite'
C=sqlite3.connect(DB); C.row_factory=sqlite3.Row; C.execute('PRAGMA foreign_keys=ON')
# field labels and foreign keys
S={
'Prestadores':'Razão social|CNPJ|Endereço|Telefone|Logotipo|Nome de fantasia|Bairro|CEP',
'Clientes':'Razão social|CNPJ|Endereço|Telefone|Logotipo|Nome de fantasia|Bairro|CEP',
'Responsáveis técnicos':'Nome|Formação|CREA|Telefone|Assinatura',
'PMOC':'Número|Cliente@Clientes|Prestador@Prestadores|Responsável@Responsáveis técnicos|Data inicial da vigência|ART|Data final da vigência',
'Ambientes':'PMOC@PMOC|Setor|Área m²|Ocupantes fixos|Ocupantes flutuantes|Sala|Classificação do ambiente',
'Tipos':'Tipo',
'Equipamentos':'Ambiente@Ambientes|TAG|Tipo@Tipos|Fabricante|Modelo|Série|Capacidade BTU/h|Observações',
'Ações':'Tipo@Tipos|Procedimento|Intervalo|Unidade do intervalo',
'Programação':'Equipamento@Equipamentos|Ação@Ações|Data prevista',
'Manutenções':'Programação@Programação|Data realizada|Executor|Resultado|Observações',
'Qualidade do ar':'Ambiente@Ambientes|Data da avaliação|Parâmetro|Unidade|Resultado|Limite inferior|Limite superior|Método|Laboratório|Observações',
'Não conformidades':'PMOC@PMOC|Descrição|Ação corretiva|Responsável|Prazo|Situação|Data de conclusão',
'Documentação':'PMOC@PMOC|Tipo de documento|Número|Vigência|Arquivo|Observações'}
S={k:[tuple(x.split('@',1)) if '@' in x else (x,None) for x in v.split('|')] for k,v in S.items()}; T={k:'t'+str(i) for i,k in enumerate(S)}
for k,fields in S.items():
 C.execute('CREATE TABLE IF NOT EXISTS '+T[k]+' (id INTEGER PRIMARY KEY AUTOINCREMENT,'+','.join('f%d '%i+('INTEGER REFERENCES '+T[r]+'(id)' if r else 'TEXT') for i,(n,r) in enumerate(fields))+')')
def normalize_type(value):
 return ' '.join(str(value or '').split()).casefold()
C.create_function('tipo_normalizado',1,normalize_type,deterministic=True)
def migrate():
 mappings={'Equipamentos':[0,1,2,3,4,5,6,9],'Ações':[0,1,2,3],'Qualidade do ar':[0,1,2,3,4,5,6,8,9,10],'Responsáveis técnicos':[0,1,2,3,None],'PMOC':[0,1,2,3,5,6, None],'Ambientes':[0,1,2,3,4,5,None],'Documentação':[0,1,2,4,5,6]}
 if len(C.execute('PRAGMA table_info('+T['Ambientes']+')').fetchall())==6:mappings['Ambientes']=[0,1,2,3,4,None,None]
 pending=[(k,cols) for k,cols in mappings.items() if len(C.execute('PRAGMA table_info('+T[k]+')').fetchall())!=len(cols)+1]
 if len(C.execute('PRAGMA table_info('+T['PMOC']+')').fetchall())==7:pending=[(k,[0,1,2,3,4,5,None] if k=='PMOC' else cols) for k,cols in pending]
 companies=[(T[k],col) for k in ('Prestadores','Clientes') for col in ('f5','f6','f7') if col not in {r[1] for r in C.execute('PRAGMA table_info('+T[k]+')')}]
 duplicates=C.execute('SELECT tipo_normalizado(f0) FROM '+T['Tipos']+' GROUP BY tipo_normalizado(f0) HAVING count(*)>1').fetchall()
 C.commit()
 if pending or duplicates or companies:
  with sqlite3.connect(ROOT/('backup_migracao_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.sqlite')) as dest:C.backup(dest)
 C.execute('PRAGMA foreign_keys=OFF')
 try:
  with C:
   for t,col in companies:C.execute('ALTER TABLE '+t+' ADD COLUMN '+col+' TEXT')
   for k,cols in pending:
    t=T[k]; fields=S[k]
    C.execute('CREATE TABLE '+t+'_new (id INTEGER PRIMARY KEY AUTOINCREMENT,'+','.join('f%d '%i+('INTEGER REFERENCES '+T[r]+'(id)' if r else 'TEXT') for i,(n,r) in enumerate(fields))+')')
    C.execute('INSERT INTO '+t+'_new SELECT id,'+','.join('NULL' if i is None else 'f%d'%i for i in cols)+' FROM '+t)
    C.execute('DROP TABLE '+t);C.execute('ALTER TABLE '+t+'_new RENAME TO '+t)
   for group in duplicates:
    ids=[r[0] for r in C.execute('SELECT id FROM '+T['Tipos']+' WHERE tipo_normalizado(f0)=? ORDER BY id',(group[0],))]
    for old in ids[1:]:
     C.execute('UPDATE '+T['Equipamentos']+' SET f2=? WHERE f2=?',(ids[0],old))
     C.execute('UPDATE '+T['Ações']+' SET f0=? WHERE f0=?',(ids[0],old))
     C.execute('DELETE FROM '+T['Tipos']+' WHERE id=?',(old,))
   C.execute('CREATE UNIQUE INDEX IF NOT EXISTS un_tipo ON '+T['Tipos']+'(tipo_normalizado(f0))')
   if C.execute('PRAGMA foreign_key_check').fetchone():raise ValueError('Banco com referências inválidas')
 finally:C.execute('PRAGMA foreign_keys=ON')
migrate()
from logos import binary, stream, token, migrate_logos, export_companies, import_companies
migrate_logos(C)
with C:
 C.execute("CREATE TABLE IF NOT EXISTS art_pdf (cliente INTEGER REFERENCES t1(id) ON DELETE CASCADE, tecnico INTEGER REFERENCES t2(id) ON DELETE CASCADE, art TEXT NOT NULL, nome TEXT NOT NULL, pdf BLOB NOT NULL, PRIMARY KEY(cliente,tecnico,art))")
with C:
 C.execute("CREATE TABLE IF NOT EXISTS own_maintenance (client INTEGER PRIMARY KEY REFERENCES t1(id) ON DELETE CASCADE, provider INTEGER NOT NULL UNIQUE REFERENCES t0(id) ON DELETE RESTRICT)")
def ensure_whatsapp():
 with C:C.execute('CREATE TABLE IF NOT EXISTS client_whatsapp (client INTEGER PRIMARY KEY REFERENCES t1(id) ON DELETE CASCADE, number TEXT NOT NULL)')
ensure_whatsapp()
import art_validade as av
import pmoc_alerta as pa
av.ensure(C);pa.ensure(C)
def whatsapp_number(value):
 import re
 value=value.strip()
 if not value:return ''
 if not re.fullmatch(r'[+0-9() .-]+',value):raise ValueError('Informe somente o número do WhatsApp com DDD.')
 digits=re.sub(r'[^0-9]','',value)
 if not value.startswith('+') and len(digits) in (10,11):digits='55'+digits
 if not (10<=len(digits)<=15) or digits.startswith('0'):raise ValueError('Número inválido. Use DDD e número ou + código do país.')
 if digits.startswith('55') and len(digits) not in (12,13):raise ValueError('Informe o DDD e número brasileiro completo.')
 return digits
def get_whatsapp(client):
 r=C.execute('SELECT number FROM client_whatsapp WHERE client=?',(client,)).fetchone()
 return r[0] if r else ''
def set_whatsapp(client,number):
 with C:
  if number:C.execute('INSERT OR REPLACE INTO client_whatsapp VALUES (?,?)',(client,number))
  else:C.execute('DELETE FROM client_whatsapp WHERE client=?',(client,))
def open_whatsapp(value,parent=None):
 import webbrowser
 try:
  number=whatsapp_number(value)
  if not number:raise ValueError('Informe o número do WhatsApp do cliente.')
  if not webbrowser.open('https://wa.me/'+number):raise ValueError('Não foi possível abrir o navegador.')
 except Exception as e:mb.showerror('WhatsApp',str(e),parent=parent)
def control_key(client):
 with C:
  C.execute('CREATE TABLE IF NOT EXISTS client_control (client INTEGER PRIMARY KEY REFERENCES t1(id) ON DELETE CASCADE, code TEXT NOT NULL UNIQUE)')
  while True:
   existing=C.execute('SELECT code FROM client_control WHERE client=?',(client,)).fetchone()
   if existing:return existing[0]
   code=''.join(str(secrets.randbelow(10)) for _ in range(16))
   code='-'.join(code[i:i+4] for i in range(0,16,4))
   C.execute('INSERT OR IGNORE INTO client_control VALUES (?,?)',(client,code))
C.execute('CREATE UNIQUE INDEX IF NOT EXISTS un_prog ON '+T['Programação']+'(f0,f1,f2)'); C.execute('CREATE UNIQUE INDEX IF NOT EXISTS un_exec ON '+T['Manutenções']+'(f0)')
if not C.execute('SELECT 1 FROM '+T['Tipos']).fetchone():
 C.executemany('INSERT INTO '+T['Tipos']+'(f0) VALUES (?)',[(x,) for x in ['Split Hi-Wall','Split Cassete','Split Piso-Teto','Janela','Self-contained','VRF/VRV','Chiller','Fan Coil','UTA','Torre de resfriamento','Renovação de ar','Exaustão']])
C.commit()
def linked_maintenance(ids):
 return [r[0] for i in ids for r in C.execute('SELECT id FROM '+T['Manutenções']+' WHERE f0=?',(i,))]
def delete_records(k,ids,confirmed_deps):
 backup=ROOT/('backup_exclusao_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.sqlite')
 with sqlite3.connect(backup) as dest:C.backup(dest)
 with C:
  C.execute('BEGIN IMMEDIATE')
  if k=='Programação':
   deps=linked_maintenance(ids)
   if set(deps)!=set(confirmed_deps):raise ValueError('Os vínculos mudaram. Selecione novamente os registros.')
   C.executemany('DELETE FROM '+T['Manutenções']+' WHERE id=?',[(i,) for i in deps])
  C.executemany('DELETE FROM '+T[k]+' WHERE id=?',[(i,) for i in ids])
 try:audit('EXCLUIR',k,{'ids':ids,'manutencoes':confirmed_deps,'backup':str(backup)})
 except OSError as e:mb.showwarning('Exclusão concluída','Registros excluídos, mas falhou a gravação do log: '+str(e))
 return backup
def pmoc_number(value):
 value=str(value or '').strip()
 if not value.isascii() or not value.isdigit() or not 1<=int(value)<=9999:raise ValueError('Número do PMOC deve estar entre 0001 e 9999.')
 return f'{int(value):04d}'
def next_pmoc(client):
 if not client:raise ValueError('Selecione o cliente primeiro.')
 nums=[int(r[0]) for r in C.execute('SELECT f0 FROM '+T['PMOC']+' WHERE f1=?',(client,)) if str(r[0]).isascii() and str(r[0]).isdigit() and int(r[0])<=9999]
 return pmoc_number(max(nums,default=0)+1)
def migrate_pmoc_numbers():
 t=T['PMOC']; records=C.execute('SELECT id,f0,f1 FROM '+t+' ORDER BY id').fetchall(); seen=set(); changes=[]
 for r in records:
  try:n=pmoc_number(r[1])
  except ValueError:continue
  key=(r[2],n)
  if key in seen:continue
  seen.add(key)
  if n!=r[1] and not any(x[2]==r[2] and x[1]==n for x in records):changes.append((n,r[0]))
 if changes:
  with sqlite3.connect(ROOT/('backup_numeracao_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.sqlite')) as dest:C.backup(dest)
 with C:
  C.executemany('UPDATE '+t+' SET f0=? WHERE id=?',changes)
  # Existing conflicting records are preserved; triggers prevent new conflicts.
  for op in ('INSERT','UPDATE'):
   C.execute(f"CREATE TRIGGER IF NOT EXISTS pmoc_num_{op} BEFORE {op} ON {t} WHEN EXISTS (SELECT 1 FROM {t} p WHERE p.f1=NEW.f1 AND p.id!=NEW.id AND (p.f0=NEW.f0 OR (p.f0 NOT GLOB '*[^0-9]*' AND CAST(p.f0 AS INTEGER)=CAST(NEW.f0 AS INTEGER)))) BEGIN SELECT RAISE(ABORT,'Número do PMOC já cadastrado para este cliente'); END")
migrate_pmoc_numbers()
def pdf_basename(name):
 import re
 name=re.sub(r'[<>:"/\\|?*\x00-\x1f]', '_',str(name)).strip(' .')[:150].rstrip(' .') or 'Cliente'
 if name.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}:name='_'+name
 return name+'.pdf'
def batch_pdf_path(folder,name):
 name=Path(pdf_basename(name)).stem
 folder=Path(folder);used={p.name.casefold() for p in folder.iterdir()};target=folder/(name+'.pdf');n=2
 while target.name.casefold() in used:
  target=folder/(f'{name} ({n}).pdf');n+=1
 return target
def rows(k): return C.execute('SELECT * FROM '+T[k]+' ORDER BY id').fetchall()
def get(k,i): return C.execute('SELECT * FROM '+T[k]+' WHERE id=?',(i,)).fetchone()
def ambient_caption(r):
 pm=get('PMOC',r[1]);return ' | '.join([str(pm[1] or '') if pm else '',str(r[2] or ''),str(r[6] or '')])
def label(k,i):
 r=get(k,i)
 if not r:return ''
 if k=='Ambientes':return str(i)+' | '+ambient_caption(r)
 return str(i)+' | '+' / '.join(label(ref,r[j+1]).split(' | ',1)[-1] if ref else str(r[j+1] or '') for j,(n,ref) in enumerate(S[k][:2]))
def client_provider_fields(client_id):
 r=get('Clientes',client_id)
 if not r:raise ValueError('Selecione um cliente válido.')
 return [r[j] if j==5 else str(r[j] or '') for j in range(1,9)]
def own_provider(client):
 r=C.execute('SELECT provider FROM own_maintenance WHERE client=?',(client,)).fetchone()
 return r[0] if r else None

def set_own_maintenance(client,enabled):
 with C:
  provider=own_provider(client)
  if not enabled:
   C.execute('DELETE FROM own_maintenance WHERE client=?',(client,))
   return
  values=client_provider_fields(client)
  if provider:
   C.execute('UPDATE t0 SET f0=?,f1=?,f2=?,f3=?,f4=?,f5=?,f6=?,f7=? WHERE id=?',values+[provider])
  else:
   provider=C.execute('INSERT INTO t0 (f0,f1,f2,f3,f4,f5,f6,f7) VALUES (?,?,?,?,?,?,?,?)',values).lastrowid
   C.execute('INSERT INTO own_maintenance VALUES (?,?)',(client,provider))
  C.execute('UPDATE t3 SET f2=? WHERE f1=?',(provider,client))
 return provider

def audit(op,k,data):
 with (ROOT/'eventos.txt').open('a',encoding='utf8') as f:f.write(f'{datetime.now():%d/%m/%Y %H:%M:%S} | {op} | {k} | {data}\n')
def dt(s):
 s=str(s or '').strip()
 if not s:raise ValueError('Informe a data no formato DD/MM/AAAA.')
 try:d=datetime.strptime(s,'%d/%m/%Y').date()
 except ValueError:raise ValueError('Data inválida: '+s+' (use DD/MM/AAAA).') from None
 if d.strftime('%d/%m/%Y')!=s:raise ValueError('Use DD/MM/AAAA')
 return d
def maintenance_date(s):
 # Formato curto para anos de 2000 a 2099; armazenamento com quatro dígitos.
 s=s.strip()
 if len(s)!=8 or s[2]!='/' or s[5]!='/' or not (s[:2]+s[3:5]+s[6:]).isdigit():
  raise ValueError('Use DD/MM/AA para a data realizada.')
 return dt(s[:6]+'20'+s[6:]).strftime('%d/%m/%Y')
def nextdate(d,n,u):
 if u=='Dias': return d+timedelta(days=n)
 m=d.month-1+n; y=d.year+m//12; m=m%12+1; return date(y,m,min(d.day,calendar.monthrange(y,m)[1]))
def planning_bounds(pm,start,end):
 lo=dt(pm[5]) if str(pm[5] or '').strip() else start
 hi=dt(pm[7]) if str(pm[7] or '').strip() else end
 if lo>hi:raise ValueError('Vigência incompatível com o período informado no PMOC '+str(pm[1]))
 return lo,hi
def automatic_plan(start,end):
 if end<start or (end-start).days>3660:raise ValueError('Período inválido (máximo de 10 anos).')
 days=[start+timedelta(days=i) for i in range((end-start).days+1) if (start+timedelta(days=i)).weekday()<5]
 if not days:raise ValueError('Não há dias úteis no período.')
 load={d:0 for d in days}; existing={}; records=[]; skipped=0; impossible=0; invalid=set(); missing=0
 for r in rows('Programação'):
  d=dt(r[3]);existing.setdefault((r[1],r[2]),set()).add(d)
  if d in load:load[d]+=1
 actions={}
 for ac in rows('Ações'):actions.setdefault(ac[1],[]).append(ac)
 jobs=[]
 for eq in rows('Equipamentos'):
  pm=get('PMOC',get('Ambientes',eq[1])[1])
  try:lo,hi=planning_bounds(pm,start,end)
  except (ValueError,TypeError,AssertionError):invalid.add(pm[0]);continue
  a,b=max(start,lo),min(end,hi)
  if a>b:continue
  if not actions.get(eq[3]):missing+=1
  for ac in actions.get(eq[3],[]):
   validate('Ações',list(ac)[1:]);d=a
   while d<=b:
    nxt=nextdate(d,int(ac[3]),ac[4]);last=min(b,nxt-timedelta(days=1))
    jobs.append((d,last,eq[0],ac[0]));d=nxt
 for a,b,e,ac in sorted(jobs,key=lambda j:(j[1],j[0],j[2],j[3])):
  if any(a<=d<=b for d in existing.get((e,ac),())):skipped+=1;continue
  options=[d for d in days if a<=d<=b]
  if not options:impossible+=1;continue
  d=min(options,key=lambda d:(load[d],d));load[d]+=1;records.append((e,ac,d.strftime('%d/%m/%Y')))
 return records,skipped,impossible,len(invalid),missing

def status(r):
 if C.execute('SELECT 1 FROM '+T['Manutenções']+" WHERE f0=? AND f3 IN ('Executada','Executada com ressalvas')",(r[0],)).fetchone():return 'Realizada'
 return 'Vencida' if dt(r[3])<date.today() else 'Pendente'
def display(k,r):
 a=[label(ref,r[i+1]) if ref else str(r[i+1] or '') for i,(n,ref) in enumerate(S[k])]
 if k in ('Clientes','Prestadores'):a[4]='Armazenado' if isinstance(r[5],bytes) else 'Arquivo externo' if r[5] else ''
 if k=='Responsáveis técnicos':a[4]='Cadastrada' if r[5] else ''
 if k=='Manutenções':a.pop(2)
 if k=='Programação':a.append(status(r))
 if k=='Qualidade do ar':
  try:
   v=float(r[5]); lo=float(r[6]) if r[6] else None; hi=float(r[7]) if r[7] else None
   a.append('Sem critério' if lo is None and hi is None else 'Não conforme' if (lo is not None and v<lo) or (hi is not None and v>hi) else 'Conforme ao critério informado')
  except (ValueError,TypeError):a.append('Não avaliado')
 return a
def headers(k):return [n for n,r in S[k] if not (k=='Manutenções' and n=='Executor')]+(['Situação'] if k=='Programação' else ['Classificação'] if k=='Qualidade do ar' else [])
def validate(k,v):
 for i,(n,ref) in enumerate(S[k]):
  if ref and not v[i]:raise ValueError('Selecione '+n)
  if v[i] and (n.startswith('Data') or n in ['Emissão','Vigência','Prazo']):dt(v[i])
 if k=='PMOC' and (not v[4] or not v[6] or dt(v[6])<dt(v[4])):raise ValueError('Informe as duas datas da vigência em ordem cronológica')
 if not v[0]:raise ValueError('Preencha o primeiro campo')
 if k=='Ações' and (int(v[2])<=0 or v[3] not in ['Dias','Meses']):raise ValueError('Intervalo positivo em Dias ou Meses')
 if k=='Programação':
  if not v[2]:raise ValueError('Informe a data prevista')
  if get('Equipamentos',v[0])[3]!=get('Ações',v[1])[1]:raise ValueError('Tipo de ação incompatível')
 if k=='Manutenções' and (not v[1] or v[3] not in ['Executada','Executada com ressalvas','Não executada']):raise ValueError('Informe data e resultado válido')
 if k=='Equipamentos' and float(v[6] or 0)<0:raise ValueError('Capacidade inválida')
 if k=='Qualidade do ar':
  for i in (4,5,6):
   if v[i]:float(v[i])
  if v[5] and v[6] and float(v[5])>float(v[6]):raise ValueError('Limites invertidos')
def save(k,v,i=None,validade_art=None,art_attachment=None):
 if k=='Tipos':
  v[0]=' '.join(v[0].split())
  if C.execute('SELECT 1 FROM '+T[k]+' WHERE tipo_normalizado(f0)=? AND id!=?',(normalize_type(v[0]),i or 0)).fetchone():raise ValueError('Este tipo de equipamento já está cadastrado.')
 if k=='PMOC':
  v[2]=own_provider(v[1]) or v[2]
  with C:
   C.execute('BEGIN IMMEDIATE')
   if not v[0]:v[0]=next_pmoc(v[1])
   v[0]=pmoc_number(v[0]);validate(k,v)
   if i:C.execute('UPDATE '+T[k]+' SET '+','.join(f'f{j}=?' for j in range(len(v)))+' WHERE id=?',v+[i])
   else:i=C.execute('INSERT INTO '+T[k]+' VALUES (NULL,'+','.join('?' for _ in v)+')',v).lastrowid
   if art_attachment is not None:
    key=(v[1],v[3],v[5].strip())
    if not all(key):raise ValueError("Informe cliente, responsável e ART.")
    C.execute("INSERT OR REPLACE INTO art_pdf VALUES (?,?,?,?,?)",(*key,*art_attachment))
   if validade_art is not None:av.put(C,i,validade_art)
  audit('GRAVAR',k,i);return i
 validate(k,v)
 if k=='Responsáveis técnicos' and v[4] and not v[4].startswith('data:image/png;base64,'):
  from PIL import Image as PILImage
  with PILImage.open(v[4]) as im:
   im=im.convert('RGBA');im.thumbnail((1600,800));buf=io.BytesIO();im.save(buf,format='PNG')
  v[4]='data:image/png;base64,'+base64.b64encode(buf.getvalue()).decode('ascii')
 if k in ('Clientes','Prestadores') and v[4]:
  old=get(k,i) if i else None
  v[4]=old[5] if old and v[4]==token(old[5]) else binary(v[4])

 with C:
  if i:C.execute('UPDATE '+T[k]+' SET '+','.join(f'f{j}=?' for j in range(len(v)))+' WHERE id=?',v+[i])
  else:i=C.execute('INSERT INTO '+T[k]+' VALUES (NULL,'+','.join('?' for _ in v)+')',v).lastrowid
 audit('GRAVAR',k,i);return i

def fill_pmoc_blanks(client, values):
 # Values correspond to provider, technician, start, ART, end.
 if not get('Clientes',client):raise ValueError('Selecione um cliente válido.')
 values=list(values);values[0]=own_provider(client) or values[0]
 if not get('Prestadores',values[0]) or not get('Responsáveis técnicos',values[1]):raise ValueError('Selecione prestador e responsável técnico.')
 if not str(values[3]).strip():raise ValueError('Informe a ART.')
 if dt(values[4])<dt(values[2]):raise ValueError('Vigência final anterior à inicial.')
 def blank(v):return v is None or not str(v).strip()
 changes=[];total=0
 with C:
  C.execute('BEGIN IMMEDIATE')
  for r in C.execute('SELECT * FROM '+T['PMOC']+' WHERE f1=?',(client,)).fetchall():
   updates={j:v for j,v in zip(range(2,7),values) if blank(r[j+1])}
   if not updates:continue
   start=updates.get(4,r[5]);end=updates.get(6,r[7])
   if dt(end)<dt(start):raise ValueError('Vigência incompatível no PMOC '+str(r[1])+'. Nenhum registro alterado.')
   changes.append((r[0],updates));total+=len(updates)
  for rid,updates in changes:
   C.execute('UPDATE '+T['PMOC']+' SET '+','.join(f'f{j}=?' for j in updates)+' WHERE id=? AND f1=?',list(updates.values())+[rid,client])
 if changes:audit('PREENCHER CAMPOS VAZIOS','PMOC',f'Cliente {client}: {len(changes)} PMOCs, {total} campos')
 return len(changes),total

def belongs(k,r,p):
 if k=='PMOC':return r[0]==p
 for j,(n,ref) in enumerate(S[k]):
  if ref in ['PMOC','Ambientes','Equipamentos','Programação'] and r[j+1]:return belongs(ref,get(ref,r[j+1]),p)
 return False

def report_data(p,kind):
 pm=get('PMOC',p); sections=[]
 def add(k,rr):sections.append((k,headers(k),[display(k,r) for r in rr]))
 for k,i in [('Clientes',pm[2]),('Prestadores',pm[3]),('Responsáveis técnicos',pm[4])]:add(k,[get(k,i)])
 add('PMOC',[pm]); eq=[r for r in rows('Equipamentos') if belongs('Equipamentos',r,p)]; total=sum(float(r[7] or 0) for r in eq);sections.append(('Capacidade instalada',['BTU/h','TR','kW'],[[f'{total:.2f}',f'{total/12000:.2f}',f'{total/3412.142:.2f}']]))
 kinds={'Completo':['Ambientes','Equipamentos','Ações','Programação','Manutenções','Documentação'],'Inventário':['Ambientes','Equipamentos'],'Cronograma':['Programação'],'Histórico':['Manutenções'],'Pendências':['Programação'],'Ordem de serviço':['Programação'],'Ficha de equipamentos':['Equipamentos','Programação','Manutenções']}
 for k in kinds[kind]:
  rr=[r for r in rows(k) if (r[1] in {e[3] for e in eq} if k=='Ações' else belongs(k,r,p))]
  if kind=='Pendências':rr=[r for r in rr if status(r)!='Realizada']
  if k=='Programação':rr.sort(key=lambda r:dt(r[3]))
  add(k,rr)
 sections.append(('Validação técnica',['Referências e assinatura'],[['Lei 13.589/2018; Portaria GM/MS 3.523/1998; ABNT NBR 17037 e normas aplicáveis. RE 09/2003 revogada pela RDC 886/2024.'],['Responsável técnico: _____________________ Data: __________'],]))
 return sections

def export(path,sections,logo=''):
 ext=Path(path).suffix.lower()
 if ext=='.xlsx':
  from openpyxl import Workbook
  from openpyxl.styles import Font, PatternFill, Alignment
  from openpyxl.utils import get_column_letter
  w=Workbook();w.remove(w.active)
  for name,h,rr in sections:
   s=w.create_sheet(name[:31]);s.append(h)
   for r in rr:s.append([str(x) for x in r]);
   for row in s:
    for c in row:
     c.data_type='s';c.alignment=Alignment(wrap_text=True,vertical='top')
   for c in s[1]:c.font=Font(bold=True,color='FFFFFF');c.fill=PatternFill('solid',fgColor='173B55')
   for i in range(len(h)):s.column_dimensions[get_column_letter(i+1)].width=28
   s.freeze_panes='A2';s.auto_filter.ref=s.dimensions
  w.save(path)
 elif ext=='.docx':
  from docx import Document
  from docx.shared import Inches
  d=Document();d.add_heading('PMOC Professional 2026',0)
  if stream(logo):d.add_picture(stream(logo),width=Inches(1.3))
  for name,h,rr in sections:
   d.add_heading(name,1)
   for r in rr:
    for a,b in zip(h,r):d.add_paragraph(f'{a}: {b}')
    d.add_paragraph('—')
  d.save(path)
 elif ext=='.pdf':
  from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Image,KeepTogether
  from reportlab.lib.styles import getSampleStyleSheet
  from reportlab.lib.pagesizes import A4
  from reportlab.pdfgen.canvas import Canvas
  from xml.sax.saxutils import escape
  class Pages(Canvas):
   def __init__(self,*a,**kw):super().__init__(*a,**kw);self.states=[]
   def showPage(self):self.states.append(dict(self.__dict__));self._startPage()
   def save(self):
    for s in self.states:
     self.__dict__.update(s);self.setFont('Helvetica',9);self.drawRightString(550,25,f'{self._pageNumber:02d} de {len(self.states):02d}');Canvas.showPage(self)
    Canvas.save(self)
  st=getSampleStyleSheet(); flow=[Paragraph('PMOC Professional 2026',st['Title'])]
  if stream(logo):
   im=Image(stream(logo));im._restrictSize(120,60);flow.append(im)
  for name,h,rr in sections:
   flow.append(Paragraph(escape(name),st['Heading2']))
   for r in rr:
    for a,b in zip(h,r):flow.append(Paragraph('<b>'+escape(a)+':</b> '+escape(str(b)).replace('\n','<br/>'),st['BodyText']))
    flow.append(Spacer(1,9))
  SimpleDocTemplate(path,pagesize=A4).build(flow,canvasmaker=Pages)
  from protecao_pdf import proteger_pdf
  proteger_pdf(path)
 else:raise ValueError('Formato inválido')
IMPORT_HEADERS=['PMOC','Setor','Sala','Área m²','Ocupantes fixos','Ocupantes flutuantes','TAG','Tipo','Fabricante','Modelo','Série','Capacidade BTU/h','Observações']
def excel_template(path,client):
 from openpyxl import Workbook
 from openpyxl.styles import Font, PatternFill
 from openpyxl.utils import get_column_letter
 from openpyxl.worksheet.datavalidation import DataValidation
 wb=Workbook();ws=wb.active;ws.title='Cadastro';ws.append(IMPORT_HEADERS);ws.freeze_panes='D2';ws.auto_filter.ref='A1:M1'
 for j,h in enumerate(IMPORT_HEADERS,1):
  ws.column_dimensions[get_column_letter(j)].width=max(17,len(h)+3);c=ws.cell(1,j);c.font=Font(bold=True,color='FFFFFF');c.fill=PatternFill('solid',fgColor='173149')
 for j in (1,7,11):ws.column_dimensions[get_column_letter(j)].number_format='@'
 info=wb.create_sheet('Referências');info.append(['Cliente',get('Clientes',client)[1]]);info.append(['PMOCs disponíveis','Tipos cadastrados'])
 pm=[r[1] for r in rows('PMOC') if r[2]==client];types=[r[1] for r in rows('Tipos')]
 for i in range(max(len(pm),len(types))):info.append([pm[i] if i<len(pm) else None,types[i] if i<len(types) else None])
 info.column_dimensions['A'].width=40;info.column_dimensions['B'].width=40
 for col,source,count in [('A','A',len(pm)),('H','B',len(types))]:
  if count:
   dv=DataValidation(type='list',formula1=f"'Referências'!${source}$3:${source}${count+2}",allow_blank=(col=='A'));dv.showErrorMessage=False;ws.add_data_validation(dv);dv.add(f'{col}2:{col}10000')
 wb.save(path)
def excel_import(path,client,commit=False,source=None):
 from openpyxl import load_workbook
 import math
 wb=load_workbook(path,read_only=True,data_only=True)
 try:
  ws=wb['Cadastro'];data=list(ws.values)
 finally:wb.close()
 if not data or list(data[0][:13])!=IMPORT_HEADERS:raise ValueError('Use o modelo Excel gerado pelo sistema.')
 pm={};types={normalize_type(r[1]):r[0] for r in rows('Tipos')}
 for r in rows('PMOC'):
  if r[2]==client:pm.setdefault(pmoc_number(r[1]),[]).append(r[0])
 def clean(v):return '' if v is None else str(v).strip()
 def norm(v):return normalize_type(v)
 def numeric(v,integer=False):
  if not v:return ''
  n=float(v.replace(',','.'))
  if not math.isfinite(n) or n<0 or (integer and not n.is_integer()):raise ValueError('Valor numérico inválido: '+v)
  return str(int(n)) if integer else str(n)
 def insert(k,v):return C.execute('INSERT INTO '+T[k]+' VALUES (NULL,'+','.join('?' for _ in v)+')',v).lastrowid
 counts=[0,0,0];C.execute('BEGIN IMMEDIATE')
 try:
  reserved=set(pm)
  for raw in data[1:]:
   if raw and clean(raw[0]):
    try:reserved.add(pmoc_number(clean(raw[0])))
    except ValueError:pass
  for line,raw in enumerate(data[1:],2):
   v=[clean(x) for x in raw[:13]];v+=['']*(13-len(v))
   if not any(v):continue
   try:
    number,sector,room,area,fixed,flow,tag,typ,brand,model,serial,capacity,notes=v
    if not number:
     number=pmoc_number(max((int(n) for n in reserved),default=0)+1)
     reserved.add(number)
    ids=pm.get(pmoc_number(number),[])
    if not ids:
     base=get('PMOC',source) if source else None
     if source and (not base or base[2]!=client):raise ValueError('PMOC de referência inválido para este cliente.')
     values=[pmoc_number(number),client,None,None,'','','']
     if base:
      values=list(base)[1:];values[0]=pmoc_number(number)
     ids=[insert('PMOC',values)];pm[values[0]]=ids
    if len(ids)!=1:raise ValueError('PMOC ambíguo para o cliente selecionado.')
    if not sector:raise ValueError('Informe o setor.')
    area,fixed,flow=numeric(area),numeric(fixed,True),numeric(flow,True)
    matches=[r for r in rows('Ambientes') if r[1]==ids[0] and norm(r[2])==norm(sector) and norm(r[6])==norm(room)]
    if len(matches)>1:raise ValueError('Ambiente duplicado no banco; corrija antes de importar.')
    if matches:aid=matches[0][0]
    else:aid=insert('Ambientes',[ids[0],sector,area,fixed,flow,room,None]);counts[0]+=1
    if not any(v[6:]):continue
    if not typ:raise ValueError('Informe o tipo do equipamento.')
    tid=types.get(norm(typ))
    if not tid:tid=insert('Tipos',[typ]);types[norm(typ)]=tid
    capacity=capacity.strip().lower()
    if capacity in ('-','—'):capacity=''
    elif capacity.endswith('k'):capacity=str(float(capacity[:-1].strip().replace(',','.'))*1000)
    capacity=numeric(capacity)
    client_pm={x for group in pm.values() for x in group};client_env={r[0] for r in rows('Ambientes') if r[1] in client_pm}
    existing=[r for r in rows('Equipamentos') if tag and r[1] in client_env and norm(r[2])==norm(tag)]
    if existing:counts[2]+=1;continue
    values=[aid,tag,tid,brand,model,serial,capacity,notes];validate('Equipamentos',values);insert('Equipamentos',values);counts[1]+=1
   except Exception as e:raise ValueError(f'Linha {line}: {e}') from e
  if commit:C.commit()
  else:C.rollback()
 except Exception:C.rollback();raise
 return counts

