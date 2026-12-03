from pathlib import Path
import unicodedata
from collections import defaultdict, Counter
from decimal import Decimal, InvalidOperation
from datetime import date
from xml.sax.saxutils import escape
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether, Image
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT, TA_CENTER, TA_JUSTIFY
from reportlab.pdfgen.canvas import Canvas

def ausente(v):
    t=unicodedata.normalize('NFKD',str(v or '').strip().casefold())
    t=''.join(c for c in t if not unicodedata.combining(c))
    return t in ('','—','-','nao definida','nao definido','nao informado','nao informada','n/a','desconhecido')

def capacidade(v):
    s=str(v or '').strip().replace(' ','')
    if not s:return None
    if ',' in s:s=s.replace('.','').replace(',','.')
    elif '.' in s and len(s.split('.')[-1])==3:s=s.replace('.','')
    try:
        n=Decimal(s)
        return n if n.is_finite() and n>0 else None
    except InvalidOperation:return None

def fmt(n):return f'{n:,.2f}'.translate(str.maketrans(',.','.,'))

def fmt_btu(n):
    if n is None:return '—'
    return fmt(n).removesuffix(',00')

def gerar_inventario(path,client,rows,get,key):
    c=get('Clientes',client)
    pm={r[0]:r for r in rows('PMOC') if r[2]==client}
    amb={r[0]:r for r in rows('Ambientes') if r[1] in pm}
    types={r[0]:r[1] for r in rows('Tipos')}
    groups=defaultdict(list)
    for e in rows('Equipamentos'):
        if e[1] in amb:
            a=amb[e[1]];groups[(str(a[2] or 'Não informado').strip(),str(a[6] or 'Não informada').strip())].append(e)
    body=ParagraphStyle('body',fontName='Helvetica',fontSize=11,leading=14,alignment=TA_JUSTIFY)
    bold=ParagraphStyle('bold',parent=body,fontName='Helvetica-Bold',spaceAfter=5,keepWithNext=True)
    title=ParagraphStyle('title',parent=bold,fontSize=14,leading=19,spaceAfter=8,alignment=TA_CENTER)
    small=ParagraphStyle('small',parent=body,fontSize=9,leading=11,alignment=0)
    head=ParagraphStyle('head',parent=small,fontName='Helvetica-Bold',alignment=0)
    numeric=ParagraphStyle('numeric',parent=small,alignment=TA_RIGHT)
    def p(v,style=body):return Paragraph(escape(str(v if v is not None else '')),style)
    width=A4[0]-5*cm-12
    def table(data,widths):
        t=Table(data,colWidths=[width*x for x in widths],repeatRows=1,hAlign='LEFT')
        t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#e4edf5')),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f5f7fa')]),('VALIGN',(0,0),(-1,-1),'TOP'),('LINEABOVE',(0,0),(-1,0),.7,colors.black),('LINEBELOW',(0,0),(-1,0),.7,colors.black),('LINEBELOW',(0,-1),(-1,-1),.7,colors.black),('TOPPADDING',(0,0),(-1,-1),3),('BOTTOMPADDING',(0,0),(-1,-1),3),('LEFTPADDING',(0,0),(-1,-1),4),('RIGHTPADDING',(0,0),(-1,-1),4)]))
        return t
    flow=[p('INVENTÁRIO DE MÁQUINAS E EQUIPAMENTOS DE CLIMATIZAÇÃO',title),p('1 IDENTIFICAÇÃO DO CONTRATANTE',bold)]
    from logos import stream
    logo=stream(c[5])
    if logo:
        im=Image(logo);im._restrictSize(110,55);im.hAlign='CENTER';flow.insert(1,im)
    flow.append(table([[p('Campo',head),p('Informação',head)]]+[[p(k,head),p(v,small)] for k,v in [('Razão social',c[1]),('Nome de fantasia',c[6] or ''),('CNPJ',c[2]),('Endereço',c[3]),('Bairro',c[7] or ''),('CEP',c[8] or ''),('Data de emissão',date.today().strftime('%d/%m/%Y'))]],[.28,.72]))
    all_eq=[e for items in groups.values() for e in items]
    installed=sum((capacidade(e[7]) or Decimal(0) for e in all_eq),Decimal(0))
    flow.extend([Spacer(1,12),p('2 RESUMO TÉCNICO',bold),table([[p(x,head) for x in ['Equipamentos','Setores / salas','Capacidade nominal']],[p(len(all_eq),small),p(f'{len({k[0] for k in groups})} / {len(groups)}',small),p(f'{fmt_btu(installed)} BTU/h | {fmt(installed/12000)} TR | {fmt(installed/Decimal("3412.142"))} kW',small)]],[.23,.25,.52]),Spacer(1,10),p('3 RELAÇÃO DE EQUIPAMENTOS',bold)])
    total=Decimal(0); count=missing=0
    sectors=defaultdict(lambda:[0,Decimal(0),0])
    for idx,((sector,room),items) in enumerate(sorted(groups.items(),key=lambda x:tuple(s.casefold() for s in x[0])),1):
        start=len(flow)
        flow.append(p(f'3.{idx} {sector} – {room}',bold))
        flow.append(p(f'Tabela {idx} – Equipamentos instalados',head))
        data=[[p(x,head) for x in ['PMOC','TAG','Tipo','Fabricante','Modelo','Série','BTU/h','TR']]]
        subtotal=Decimal(0); absent=0
        for e in sorted(items,key=lambda e:str(pm[amb[e[1]][1]][1])):
            n=capacidade(e[7]);subtotal+=n or 0;absent+=n is None
            vals=[pm[amb[e[1]][1]][1],e[2], types.get(e[3],''),e[4],e[5],e[6],fmt_btu(n) if n is not None else '—',fmt(n/12000) if n is not None else '—']
            data.append([p(x,numeric if i>=6 else small) for i,x in enumerate(vals)])
        flow.append(table(data,[.10,.11,.13,.15,.14,.13,.14,.10]))
        for e in items:
            if len(e)>8 and e[8]:flow.append(p(f'Observação – TAG {e[2] or "não informada"}, registro {e[0]}: {e[8]}',small))
        flow.extend([p('Fonte: cadastro de equipamentos do PMOC.',small),p(f'Subtotal da sala: {len(items)} equipamento(s) | {fmt_btu(subtotal)} BTU/h | {fmt(subtotal/12000)} TR | Sem capacidade válida: {absent}',small),Spacer(1,14)])
        if len(items)<=8:flow[start:]=[KeepTogether(flow[start:])]
        total+=subtotal;count+=len(items);missing+=absent; s=sectors[sector];s[0]+=len(items);s[1]+=subtotal;s[2]+=absent
    flow.append(p('4 CONSOLIDAÇÃO POR SETOR',bold))
    flow.append(p(f'Tabela {len(groups)+1} – Capacidade nominal instalada',head))
    data=[[p(x,head) for x in ['Setor','Equip.','BTU/h','TR','Sem capacidade']]]
    for sector,(n,b,m) in sorted(sectors.items()):data.append([p(sector,small)]+[p(x,numeric) for x in [n,fmt_btu(b),fmt(b/12000),m]])
    data.append([p('TOTAL GERAL',head)]+[p(x,numeric) for x in [count,fmt_btu(total),fmt(total/12000),missing]])
    flow.extend([table(data,[.34,.12,.20,.15,.19]),p('Fonte: cadastro de equipamentos do PMOC.',small),Spacer(1,14),p('5 DISTRIBUIÇÃO POR TIPO',bold),table([[p('Tipo',head),p('Quantidade',head),p('BTU/h',head)]]+[[p(t,small),p(len(es),numeric),p(fmt_btu(sum((capacidade(e[7]) or Decimal(0) for e in es),Decimal(0))),numeric)] for t,es in sorted(((t,[e for e in all_eq if (types.get(e[3]) or 'Não informado')==t]) for t in {types.get(e[3]) or 'Não informado' for e in all_eq}))],[.50,.20,.30]),Spacer(1,12),p('6 QUALIDADE CADASTRAL',bold),table([[p('Verificação',head),p('Quantidade',head)]]+[[p(k,small),p(v,numeric)] for k,v in [('Sem TAG',sum(ausente(e[2]) for e in all_eq)),('Sem fabricante',sum(ausente(e[4]) for e in all_eq)),('Sem modelo',sum(ausente(e[5]) for e in all_eq)),('Sem número de série',sum(ausente(e[6]) for e in all_eq)),('Sem capacidade válida',missing),('Registros com TAG repetida',sum(v for v in Counter(str(e[2]).strip().casefold() for e in all_eq if not ausente(e[2])).values() if v>1))]],[.75,.25]),Spacer(1,12),p('7 NOTAS TÉCNICAS',bold),p('A conversão utiliza 1 TR = 12.000 BTU/h. Os totais consideram somente capacidades válidas. A capacidade nominal instalada não equivale à carga térmica calculada do ambiente. Dados ausentes não foram estimados. O inventário reflete o cadastro na data de emissão e não certifica o estado operacional. Recomenda-se conferência física dos equipamentos.')])
    flow.extend([Spacer(1,8),p('8 RESPONSABILIDADE TÉCNICA',bold)])
    for rid in dict.fromkeys(r[4] for r in pm.values()):
        rt=get('Responsáveis técnicos',rid) if rid else None
        if rt:flow.append(p(f'{rt[1]} | {rt[2]} | CREA: {rt[3]} | ART: '+', '.join(dict.fromkeys(str(r[6] or 'Não informada') for r in pm.values() if r[4]==rid)),small))
    flow.extend([p('9 REFERÊNCIAS TÉCNICAS',bold),p('Lei nº 13.589/2018; Portaria GM/MS nº 3.523/1998; ABNT NBR 13971; ABNT NBR 17037; ABNT NBR 7256 e RDC Anvisa nº 50/2002, quando aplicáveis.',small)])
    class Pages(Canvas):
        def __init__(self,*a,**kw):super().__init__(*a,**kw);self.states=[]
        def showPage(self):self.states.append(dict(self.__dict__));self._startPage()
        def save(self):
            for state in self.states:
                self.__dict__.update(state);self.setFont('Helvetica',9);self.setStrokeColor(colors.grey);self.line(3*cm,1.5*cm,A4[0]-2*cm,1.5*cm);self.drawString(3*cm,cm,'Chave de controle: '+key);self.drawRightString(A4[0]-2*cm,cm,f'{self._pageNumber:02d} de {len(self.states):02d}');Canvas.showPage(self)
            Canvas.save(self)
    SimpleDocTemplate(path,pagesize=A4,leftMargin=3*cm,rightMargin=2*cm,topMargin=3*cm,bottomMargin=2*cm).build(flow,canvasmaker=Pages)
    from protecao_pdf import proteger_pdf
    proteger_pdf(path)
