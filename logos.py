import io, base64
from pathlib import Path
from PIL import Image
PREFIX='data:image/png;base64,'
def binary(value):
    if not value:return None
    if isinstance(value,bytes):raw=value
    elif value.startswith(PREFIX):raw=base64.b64decode(value[len(PREFIX):],validate=True)
    else:raw=Path(value).read_bytes()
    with Image.open(io.BytesIO(raw)) as im:
        im.verify()
    return raw

def stream(value):
    if not value:return None
    try:
        with Image.open(io.BytesIO(binary(value))) as im:
            out=io.BytesIO();im.convert('RGBA').save(out,format='PNG');out.seek(0);return out
    except (OSError,ValueError):return None

def token(value):
    return PREFIX+base64.b64encode(value).decode('ascii') if isinstance(value,bytes) else str(value or '')

def migrate_logos(c):
    missing=[]
    with c:
        for table in ('t0','t1'):
            for rid,value in c.execute(f'SELECT id,f4 FROM {table}').fetchall():
                if value and not isinstance(value,bytes):
                    try:c.execute(f'UPDATE {table} SET f4=? WHERE id=?',(binary(value),rid))
                    except (OSError,ValueError):missing.append((table,rid))
    return missing

HEAD=['Cadastro','Razão social','CNPJ','Endereço','Telefone','Nome de fantasia','Bairro','CEP','Logotipo partes']
def export_companies(c,path):
    import csv
    records=[];parts=[]
    for table in ('t0','t1'):
        for r in c.execute(f'SELECT * FROM {table} ORDER BY id'):
            encoded=base64.b64encode(binary(r[5]) or b'').decode('ascii');chunks=[encoded[i:i+30000] for i in range(0,len(encoded),30000)]
            records.append([table,*[str(r[j] or '') for j in (1,2,3,4,6,7,8)],str(len(chunks))]);parts.extend([[table,str(r[2] or ''),str(i),chunk] for i,chunk in enumerate(chunks)])
    if Path(path).suffix.lower()=='.csv':
        with open(path,'w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f,delimiter=';');w.writerow(HEAD+['Base64']);
            for r in records:w.writerow(r+[''.join(p[3] for p in parts if p[:2]==[r[0],r[2]])])
    else:
        from openpyxl import Workbook
        w=Workbook();s=w.active;s.title='Cadastros';s.append(HEAD)
        for r in records:s.append(r)
        t=w.create_sheet('Logotipos');t.append(['Cadastro','CNPJ','Parte','Base64'])
        for p in parts:t.append(p)
        for sheet in w:
            for row in sheet:
                for cell in row:cell.data_type='s'
        w.save(path)

def import_companies(c,path):
    import csv,re
    if Path(path).suffix.lower()=='.csv':
        with open(path,encoding='utf-8-sig',newline='') as f:
            csv.field_size_limit(100_000_000);rr=list(csv.reader(f,delimiter=';'))
        if rr[0]!=HEAD+['Base64']:raise ValueError('Formato de cadastro inválido.')
        data=[(r[:9],r[9]) for r in rr[1:]]
    else:
        from openpyxl import load_workbook
        w=load_workbook(path,read_only=True);rr=list(w['Cadastros'].values);pp=list(w['Logotipos'].values)[1:];w.close()
        if list(rr[0])!=HEAD:raise ValueError('Formato de cadastro inválido.')
        data=[]
        for r in rr[1:]:
            chunks=sorted((int(p[2]),p[3]) for p in pp if p[:2]==r[:1]+r[2:3]);
            if [i for i,_ in chunks]!=list(range(int(r[8]))):raise ValueError('Partes de logotipo incompletas.')
            data.append((r,''.join(v for _,v in chunks)))
    seen=set()
    with c:
        for r,encoded in data:
            table=r[0];key=re.sub(r'\D','',str(r[2] or ''))
            if table not in ('t0','t1') or not key or (table,key) in seen:raise ValueError('Cadastro sem documento ou duplicado.')
            seen.add((table,key));raw=binary(PREFIX+encoded) if encoded else None
            matches=[x[0] for x in c.execute(f'SELECT id,f1 FROM {table}') if re.sub(r'\D','',str(x[1] or ''))==key]
            if len(matches)>1:raise ValueError('Documento duplicado no banco.')
            vals=[str(x or '') for x in r[1:8]];vals.insert(4,raw)
            if matches:c.execute(f'UPDATE {table} SET f0=?,f1=?,f2=?,f3=?,f4=COALESCE(?,f4),f5=?,f6=?,f7=? WHERE id=?',vals+[matches[0]])
            else:c.execute(f'INSERT INTO {table} VALUES (NULL,?,?,?,?,?,?,?,?)',vals)
    return len(data)
