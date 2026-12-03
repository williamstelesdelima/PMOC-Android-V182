import os, sqlite3, shutil, importlib
from pathlib import Path
from datetime import date, datetime, timedelta
from kivy.app import App
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.textinput import TextInput
from kivy.uix.spinner import Spinner
from kivy.uix.scrollview import ScrollView
from kivy.uix.popup import Popup
from kivy.uix.filechooser import FileChooserListView
from kivy.metrics import dp

class PMOC(App):
 def build(self):
  self.title='PMOC Android — piloto'; self.rootdir=Path(self.user_data_dir); self.rootdir.mkdir(exist_ok=True,parents=True); os.environ['PMOC_DATA']=str(self.rootdir); self.db=None
  self.base=BoxLayout(orientation='vertical',padding=dp(8),spacing=dp(5)); self.home(); return self.base
 def button(self,box,text,fn):
  b=Button(text=text,size_hint_y=None,height=dp(48)); b.bind(on_release=lambda *_:self.run(fn)); box.add_widget(b); return b
 def run(self,fn):
  try:fn()
  except Exception as e:self.msg(str(e))
 def msg(self,text):
  b=BoxLayout(orientation='vertical'); t=TextInput(text=str(text),readonly=True); b.add_widget(t); p=Popup(title='PMOC',content=b,size_hint=(.92,.8)); self.button(b,'Fechar',p.dismiss); p.open()
 def screen(self,title):
  self.base.clear_widgets(); self.base.add_widget(Label(text=title,size_hint_y=None,height=dp(40))); self.button(self.base,'Menu principal',self.home); sc=ScrollView(); self.body=BoxLayout(orientation='vertical',size_hint_y=None,spacing=dp(4)); self.body.bind(minimum_height=self.body.setter('height')); sc.add_widget(self.body); self.base.add_widget(sc); return self.body
 def home(self):
  b=self.screen('PMOC Professional 2026 | Android piloto')
  if self.db is None:
   try:
    p=self.rootdir/'pmoc.sqlite'
    if p.exists():
     with sqlite3.connect(p) as c:
      c.create_function('tipo_normalizado',1,lambda v:' '.join(str(v or '').split()).casefold(),deterministic=True)
      if c.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('Banco corrompido')
    self.db=importlib.import_module('core')
   except Exception as e:self.button(b,'Banco indisponível: '+str(e),lambda:None)
  self.button(b,'Banco de dados / backup',self.database)
  if not self.db:return
  for k in self.db.S:self.button(b,k,lambda k=k:self.records(k))
  self.button(b,'Gerar programação automática',self.plan); self.button(b,'Relatórios PDF / Excel',self.reports); self.button(b,'Avisos de vencimento',self.alerts)
 def records(self,k):
  b=self.screen(k); self.button(b,'Novo registro',lambda:self.edit(k,None));
  for r in self.db.rows(k):
   title=' | '.join(self.db.display(k,r)[:3]); self.button(b,title[:180],lambda i=r[0]:self.edit(k,i))
 def field(self,b,label,value='',options=None):
  b.add_widget(Label(text=label,size_hint_y=None,height=dp(28))); w=Spinner(text=str(value),values=options,size_hint_y=None,height=dp(48)) if options is not None else TextInput(text=str(value or ''),multiline=True,size_hint_y=None,height=dp(70)); b.add_widget(w); return w
 def edit(self,k,i):
  d=self.db; r=d.get(k,i) if i else None; b=self.screen(k+' — registro'); fields=[]
  for j,(n,ref) in enumerate(d.S[k]):
   val=r[j+1] if r else ''; opts=None
   if ref:opts=['']+[d.label(ref,x[0]) for x in d.rows(ref)]; val=d.label(ref,val) if val else ''
   elif isinstance(val,bytes):val=d.token(val)
   elif k=='Ações' and j==3:opts=['Dias','Meses']
   elif k=='Manutenções' and j==3:opts=['Executada','Executada com ressalvas','Não executada']
   w=self.field(b,n,val,opts); fields.append((w,ref))
  validity=self.field(b,'Validade ART (DD/MM/AAAA)',d.av.get(d.C,i) if i else '') if k=='PMOC' else None
  attachment=[]
  if k=='PMOC':self.button(b,'Selecionar ART PDF',lambda:self.choose(lambda p:attachment.__setitem__(slice(None),[Path(p).name,Path(p).read_bytes()])))
  def save():
   vals=[int(w.text.split(' | ',1)[0]) if ref and w.text else None if ref else w.text.strip() for w,ref in fields]; d.save(k,vals,i,validade_art=validity.text if validity else None,art_attachment=tuple(attachment) if attachment else None); self.records(k)
  self.button(b,'Salvar',save)
  if i:self.button(b,'Excluir registro',lambda:self.confirm('Excluir definitivamente?',lambda:(d.delete_records(k,[i],d.linked_maintenance([i]) if k=='Programação' else []),self.records(k))))
 def confirm(self,text,fn):
  b=BoxLayout(orientation='vertical'); b.add_widget(Label(text=text)); p=Popup(title='Confirmar',content=b,size_hint=(.9,.5)); self.button(b,'Confirmar',lambda:(p.dismiss(),fn())); self.button(b,'Cancelar',p.dismiss); p.open()
 def choose(self,fn):
  b=BoxLayout(orientation='vertical'); f=FileChooserListView(path=str(self.rootdir)); b.add_widget(f); p=Popup(title='Selecionar arquivo (pasta do aplicativo)',content=b,size_hint=(.95,.95)); self.button(b,'Selecionar',lambda:(fn(f.selection[0]),p.dismiss()) if f.selection else None); self.button(b,'Cancelar',p.dismiss); p.open()
 def plan(self):
  b=self.screen('Programação automática'); a=self.field(b,'Início',date.today().strftime('%d/%m/%Y')); z=self.field(b,'Fim',date.today().replace(month=12,day=31).strftime('%d/%m/%Y'))
  def go():
   d=self.db; records,*stats=d.automatic_plan(d.dt(a.text),d.dt(z.text)); self.confirm(f'Criar {len(records)} agendamentos?',lambda:commit(records))
  def commit(records):
   with self.db.C:self.db.C.executemany('INSERT INTO t8(f0,f1,f2) VALUES (?,?,?)',records)
   self.msg(f'{len(records)} registros criados')
  self.button(b,'Gerar',go)
 def reports(self):
  b=self.screen('Relatórios'); d=self.db; pm=self.field(b,'PMOC','',['']+[d.label('PMOC',r[0]) for r in d.rows('PMOC')]); kind=self.field(b,'Tipo','Completo',['Completo','Inventário','Cronograma','Histórico','Pendências','Ordem de serviço','Ficha de equipamentos']); ext=self.field(b,'Formato','PDF',['PDF','XLSX']);
  def go():
   i=int(pm.text.split(' | ')[0]); p=self.rootdir/('relatorio_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'.'+ext.text.lower()); d.export(str(p),d.report_data(i,kind.text),d.get('Clientes',d.get('PMOC',i)[2])[5]); self.msg('Arquivo salvo: '+str(p))
  self.button(b,'Gerar relatório simplificado',go)
 def alerts(self):
  d=self.db; b=self.screen('Vencimentos em até 30 dias');
  for r in d.av.due(d.C):self.button(b,f'ART {r[3]} | {r[4]} | {r[1]}',lambda r=r:(d.av.snooze(d.C,r[0],7),self.alerts()))
  for r in d.pa.due(d.C):self.button(b,f'PMOC {r[2]} | {r[4]} | {r[1]}',lambda r=r:(d.pa.snooze(d.C,r,date.today()+timedelta(days=7)),self.alerts()))
 def database(self):
  b=self.screen('Manutenção do banco'); d=self.db
  if d:
   self.button(b,'Verificar integridade',lambda:self.msg(d.md.check(d.C))); self.button(b,'Backup',lambda:self.msg(d.md.backup(d.C,self.rootdir))); self.button(b,'Reindexar / otimizar',lambda:self.msg(d.md.maintain(d.C,self.rootdir,'Completa')))
  self.button(b,'Restaurar backup SQLite',lambda:self.choose(lambda p:self.confirm('Substituir banco ativo? Original será preservado.',lambda:self.restore(p))))
 def restore(self,p):
  src=Path(p); target=self.rootdir/'pmoc.sqlite'; tmp=self.rootdir/'restore.tmp';
  if src.resolve()==target.resolve():raise ValueError('Selecione outro arquivo')
  with sqlite3.connect(src) as c:
   c.create_function('tipo_normalizado',1,lambda v:' '.join(str(v or '').split()).casefold(),deterministic=True)
   if c.execute('PRAGMA integrity_check').fetchone()[0]!='ok' or c.execute('PRAGMA foreign_key_check').fetchone():raise ValueError('Backup inválido')
   if not all(c.execute('SELECT 1 FROM sqlite_master WHERE type="table" AND name=?',(f't{i}',)).fetchone() for i in range(13)):raise ValueError('Não é um banco PMOC')
   with sqlite3.connect(tmp) as out:c.backup(out)
  if self.db:self.db.C.close(); self.db=None
  stamp=datetime.now().strftime('%Y%m%d_%H%M%S_%f'); folder=self.rootdir/('original_'+stamp); folder.mkdir()
  for suffix in ('','-wal','-shm','-journal'):
   f=Path(str(target)+suffix)
   if f.exists():shutil.copy2(f,folder/f.name)
  for suffix in ('-wal','-shm','-journal'):Path(str(target)+suffix).unlink(missing_ok=True)
  os.replace(tmp,target); self.msg('Restaurado. Feche e reabra o aplicativo.'); self.stop()
if __name__=='__main__':PMOC().run()
