import sqlite3, shutil, subprocess, sys, os
from pathlib import Path
from datetime import datetime
from contextlib import closing

def stamp(): return datetime.now().strftime('%Y%m%d_%H%M%S_%f')
def log(root,msg):
 with (root/'historico_manutencao.txt').open('a',encoding='utf-8') as f: f.write(f'{datetime.now().isoformat(timespec="seconds")} | {msg}\n')
def check(c,quick=False):
 return [r[0] for r in c.execute('PRAGMA '+('quick_check' if quick else 'integrity_check'))]
def backup(c,root,kind='manual'):
 folder=root/'backups_manutencao'; folder.mkdir(exist_ok=True)
 p=folder/(kind+'_'+stamp()+'.sqlite')
 try:
  with closing(sqlite3.connect(p)) as dest: c.backup(dest)
 except Exception:
  p.unlink(missing_ok=True); raise
 log(root,'Backup: '+str(p)); return p
def daily(c,root):
 folder=root/'backups_manutencao'; folder.mkdir(exist_ok=True)
 if not list(folder.glob('diario_'+datetime.now().strftime('%Y%m%d')+'*.sqlite')):
  backup(c,root,'diario')
 for p in sorted(folder.glob('diario_*.sqlite'),reverse=True)[30:]: p.unlink()
def duplicates(c,tables):
 out=[]
 for name,t in tables.items():
  cols=[r[1] for r in c.execute(f'PRAGMA table_info({t})') if r[1]!='id']
  if not cols: continue
  fields=','.join(cols)
  n=c.execute(f'SELECT count(*) FROM (SELECT 1 FROM {t} GROUP BY {fields} HAVING count(*)>1)').fetchone()[0]
  if n: out.append(f'{name}: {n} grupo(s) de registros idênticos')
 return out or ['Nenhum grupo de registros integralmente idênticos.']
def maintain(c,root,action):
 if c.in_transaction: raise RuntimeError('Finalize a transação antes da manutenção.')
 p=backup(c,root,'antes_manutencao')
 before=check(c)
 if action in ('REINDEX','Completa'): c.execute('REINDEX'); c.commit()
 if check(c)!=['ok']: raise RuntimeError('Corrupção persistente. Preserve o original e tente recuperação separada. Backup: '+str(p))
 if action in ('VACUUM','Completa'): c.execute('VACUUM')
 if action in ('Otimizar','Completa'): c.execute('ANALYZE'); c.execute('PRAGMA optimize'); c.commit()
 after=check(c); fk=list(c.execute('PRAGMA foreign_key_check'))
 return f'Antes: {before}\nDepois: {after}\nRelacionamentos inválidos: {len(fk)}\nBackup: {p}'
def recover(db,root):
 local=root/'sqlite-tools'/'sqlite3.exe'
 exe=str(local) if local.is_file() else shutil.which('sqlite3') or shutil.which('sqlite3.exe')
 if not exe: raise RuntimeError('Instale o utilitário oficial sqlite3.exe com suporte a .recover e adicione-o ao PATH.')
 folder=root/('recuperacao_'+stamp()); folder.mkdir()
 # Copiar somente com o aplicativo sem transações e sem outros processos gravando.
 src=folder/'original.sqlite'; shutil.copy2(db,src)
 for suffix in ('-wal','-journal'):
  p=Path(str(db)+suffix)
  if p.exists(): shutil.copy2(p,Path(str(src)+suffix))
 out=folder/'recuperado.sqlite'; sql=folder/'recuperado.sql'
 with sql.open('wb') as f: subprocess.run([exe,'-cmd','PRAGMA trusted_schema=OFF',str(src),'.recover'],stdout=f,stderr=subprocess.PIPE,check=True)
 with sql.open('rb') as f: subprocess.run([exe,str(out)],stdin=f,stderr=subprocess.PIPE,check=True)
 with closing(sqlite3.connect(out)) as c:
  c.create_function('tipo_normalizado',1,lambda v:' '.join(str(v or '').split()).casefold(),deterministic=True)
  result=check(c); fk=list(c.execute('PRAGMA foreign_key_check'))
 return f'Arquivo separado: {out}\nIntegridade: {result}\nRelacionamentos inválidos: {len(fk)}\nConfira os registros antes de restaurar. O original não foi substituído.'
