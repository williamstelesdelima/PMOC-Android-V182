from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, Image, KeepTogether
from reportlab.platypus.tableofcontents import TableOfContents
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.units import cm
from reportlab.pdfgen.canvas import Canvas
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from xml.sax.saxutils import escape
from pathlib import Path
from datetime import date
from collections import defaultdict
import unicodedata, io, base64
from inventario import capacidade, fmt_btu, ausente, fmt
from PIL import Image as PILImage

STATUS_COLORS = {"realizada": "#1565C0", "a_vencer": "#A67C00", "vencida": "#D32F2F"}
STATUS_LABELS = {"realizada": "Manutenção realizada", "a_vencer": "Manutenção programada a vencer", "vencida": "Manutenção pendente vencida"}

def maintenance_status(day, done, reference):
    return "realizada" if done else "vencida" if day < reference else "a_vencer"

def maintenance_summary(schedule, maintenance, dt, reference):
    completed = {m[1] for m in maintenance if m[2] and m[4] in ('Executada','Executada com ressalvas') and dt(m[2]) <= reference}
    planned = {r[0]: dt(r[3]) for records in schedule.values() for r in records}
    counts = {k: 0 for k in STATUS_LABELS}
    for key, day in planned.items():
        counts[maintenance_status(day, key in completed, reference)] += 1
    due = {k for k, day in planned.items() if day <= reference}
    return counts, len(due), len(due & completed)

def normalize_text(value):
    return unicodedata.normalize("NFC", str(value if value is not None and value != "" else "—"))

def scheduled_action_groups(actions, schedule, get):
    """List only scheduled procedures, once per type and periodicity."""
    selected = {r[2] for records in schedule.values() for r in records}
    groups = defaultdict(dict)
    for aid in selected:
        a = actions.get(aid)
        if a is None:
            continue
        key = (a[1], int(a[3]), a[4])
        text = ' '.join(unicodedata.normalize('NFC', str(a[2])).split())
        groups[key].setdefault(text.casefold(), text)
    return sorted(groups.items(), key=lambda item: (str(get('Tipos', item[0][0])[1]).casefold(), str(item[0][0]), item[0][2], item[0][1]))

def gerar(path, client, year, rows, get, dt, control_key, art_loader=None):
    reference = date.today()
    pm=[r for r in rows('PMOC') if r[2]==client and (not r[5] or dt(r[5]).year<=year) and (not r[7] or dt(r[7]).year>=year)]
    if not pm: raise ValueError('Nenhum PMOC vigente no ano selecionado.')
    ids={r[0]:r for r in pm}; c=get('Clientes',client)
    amb={r[0]:r for r in rows('Ambientes') if r[1] in ids}
    eq=[r for r in rows('Equipamentos') if r[1] in amb]
    eq.sort(key=lambda r:(int(ids[amb[r[1]][1]][1]),str(r[2])))
    actions={r[0]:r for r in rows('Ações') if r[1] in {e[3] for e in eq}}
    maintenance=list(rows('Manutenções')); schedule=defaultdict(list)
    for r in rows('Programação'):
        if r[1] in {e[0] for e in eq} and dt(r[3]).year==year: schedule[r[1]].append(r)
    st=getSampleStyleSheet(); st['BodyText'].fontSize=12; st['BodyText'].leading=18; st['BodyText'].alignment=4; st['BodyText'].firstLineIndent=28; st['Heading1'].fontSize=12; st['Heading1'].leading=16; st['Heading1'].textColor=colors.black
    small=ParagraphStyle('small',fontName='Helvetica',fontSize=10,leading=13,textColor=colors.HexColor('#24303c'))
    procedure_style=ParagraphStyle('procedure',parent=small,alignment=TA_JUSTIFY)
    header_style=ParagraphStyle('table_header',parent=small,fontName='Helvetica-Bold',textColor=colors.HexColor('#172334'))
    interval_style=ParagraphStyle('interval',parent=header_style,spaceBefore=5,keepWithNext=True)
    flow=[]; width=A4[0]-5*cm-12
    st['BodyText'].leading=18; st['BodyText'].spaceAfter=6; st['BodyText'].fontName='Helvetica'
    st['Heading2'].fontName='Helvetica-Bold'; st['Heading2'].fontSize=12; st['Heading2'].leading=15; st['Heading2'].textColor=colors.black
    def p(s,style='BodyText'): return Paragraph(escape(normalize_text(s)),st[style] if isinstance(style,str) else style)
    def title(s, level=0):
        item=p(s,ParagraphStyle('secao',parent=st['Heading1'],fontName='Helvetica-Bold',spaceBefore=12,spaceAfter=10,keepWithNext=True)); item.toc_level=level; flow.append(item)
    def body(s): flow.append(p(s))
    def page(): flow.append(PageBreak())
    def table(h,data,w=None,months=False,date_colors=False):
        t=Table([[p(x,header_style) for x in h]]+[[p(x,ParagraphStyle("date",parent=small,textColor=colors.HexColor(STATUS_COLORS["realizada" if r[-1] in ("Executada","Executada com ressalvas") else "vencida" if r[-1] == "Pendente (vencida)" else "a_vencer"])) if date_colors and i==4 else procedure_style if h[i]=='Procedimento' else small) for i,x in enumerate(r)] for r in data],colWidths=w,repeatRows=1,hAlign='LEFT')
        cmds=[('BACKGROUND',(0,0),(-1,0),colors.HexColor('#e9edf1')),('VALIGN',(0,0),(-1,-1),'TOP'),('LINEBELOW',(0,0),(-1,-1),.35,colors.HexColor('#aab4bf')),('TOPPADDING',(0,0),(-1,-1),5),('BOTTOMPADDING',(0,0),(-1,-1),5)]
        if months:
            cmds.extend([('LEFTPADDING',(2,0),(13,-1),2),('RIGHTPADDING',(2,0),(13,-1),2)])
            for a,b,col in [(2,5,'#fff0c7'),(6,9,'#dcebd4'),(10,13,'#dce8f3')]:cmds.append(('BACKGROUND',(a,0),(b,0),colors.HexColor(col)))
        t.setStyle(TableStyle(cmds));flow.append(t)
    flow.append(p('PLANO DE MANUTENÇÃO, OPERAÇÃO E CONTROLE – PMOC', ParagraphStyle('cover_title',fontName='Helvetica-Bold',fontSize=18,leading=23,alignment=1)))
    flow.append(Spacer(1,35))
    from logos import stream
    logo=stream(c[5])
    if logo:
        im=Image(logo);im._restrictSize(240,145);im.hAlign='CENTER';flow.append(im)
    flow.append(Spacer(1,22))
    cover=ParagraphStyle('cover',fontName='Helvetica-Bold',fontSize=16,leading=21,alignment=1)
    cover_sub=ParagraphStyle('cover_sub',fontName='Helvetica',fontSize=12,leading=16,alignment=1)
    flow.extend([p(c[1],cover),*([Spacer(1,8),p('Nome de fantasia: '+str(c[6]),cover_sub)] if len(c)>6 and c[6] else []),Spacer(1,12),p('CNPJ: '+str(c[2] or '—'),cover_sub),Spacer(1,18),p('Ano de gestão: '+str(year),cover_sub)])
    arts=list(dict.fromkeys(str(r[6]).strip() for r in pm if r[6] and str(r[6]).strip()))
    art_text='; '.join(arts) or 'Não informada'
    if arts and any(not r[6] or not str(r[6]).strip() for r in pm): art_text+='; há PMOC sem ART informada'
    payload=f'ART: {art_text}\nCliente: {c[1]}\nChave de controle: {control_key}'
    qr=QrCodeWidget(payload,barWidth=4.5*cm,barHeight=4.5*cm,barLevel='M',barBorder=4)
    drawing=Drawing(4.5*cm,4.5*cm);drawing.add(qr);drawing.hAlign='CENTER'
    flow.extend([Spacer(1,18),drawing,p('QR Code – identificação do PMOC',cover_sub)]);page()
    flow.append(p('SUMÁRIO', ParagraphStyle('sumario', parent=st['Heading1'], alignment=1)))
    flow.append(Spacer(1,10))
    toc=TableOfContents(); toc.dotsMinLevel=0
    toc.levelStyles=[ParagraphStyle('toc0',fontName='Helvetica-Bold',fontSize=10,leading=12,spaceBefore=2,leftIndent=0,rightIndent=20), ParagraphStyle('toc1',fontName='Helvetica',fontSize=10,leading=12,spaceBefore=1,leftIndent=14,rightIndent=20)]
    flow.append(toc); page()
    title('1 INTRODUÇÃO')
    intro_style=ParagraphStyle('introducao',fontName='Helvetica',fontSize=12,leading=18,alignment=4,firstLineIndent=28,spaceAfter=7)
    for texto in [
        'O presente Plano de Manutenção, Operação e Controle (PMOC) constitui um instrumento de gestão técnica e administrativa destinado ao planejamento, à execução, ao acompanhamento e ao controle das atividades de manutenção dos sistemas de climatização artificial, visando à preservação da qualidade do ar interior, à segurança operacional das instalações e à prevenção de riscos à saúde dos ocupantes.',
        'Sua elaboração fundamenta-se na Lei Federal nº 13.589, de 4 de janeiro de 2018, e na Portaria GM/MS nº 3.523, de 28 de agosto de 1998, observadas as disposições legais, sanitárias e técnicas aplicáveis aos ambientes climatizados artificialmente de uso público e coletivo, incluindo os regulamentos específicos destinados aos ambientes de uso restrito.',
        'Os procedimentos de manutenção, operação e controle deverão observar os requisitos aplicáveis da ABNT NBR 13971, da série ABNT NBR 16401 e da ABNT NBR 17037, em suas edições vigentes, considerando as características construtivas e operacionais dos equipamentos, as especificações dos fabricantes e os requisitos dos respectivos projetos de instalação.',
        'O PMOC contempla a identificação dos ambientes climatizados, o inventário dos equipamentos, a definição das atividades de manutenção e suas periodicidades, o cronograma de execução, os registros das intervenções realizadas e os procedimentos a serem adotados em situações de falhas ou emergências.',
        'As atividades deverão ser executadas por profissionais devidamente capacitados, observadas as atribuições legais de responsabilidade técnica e as disposições das Normas Regulamentadoras de Segurança e Saúde no Trabalho aplicáveis.',
        'Os registros das atividades executadas deverão permanecer atualizados e disponíveis à fiscalização competente, assegurando-se a divulgação dos procedimentos e resultados pertinentes aos ocupantes dos ambientes climatizados.',
        'O presente plano deverá ser revisado sempre que ocorrerem alterações nas instalações, nos equipamentos, nas condições operacionais ou nos requisitos legais e normativos aplicáveis. Sua elaboração não dispensa a efetiva execução das atividades programadas nem as avaliações da qualidade do ar interior exigíveis.',
    ]: flow.append(p(texto,intro_style))
    identity_style=ParagraphStyle('identity',fontName='Helvetica',fontSize=10,leading=13)
    def identity(fields):
        data=[[Paragraph('<b>'+escape(label)+'</b>',identity_style),Paragraph(escape(str(value if value is not None else '')),identity_style)] for label,value in fields]
        t=Table(data,colWidths=[width*.36,width*.64],hAlign='LEFT')
        t.setStyle(TableStyle([('BACKGROUND',(0,0),(0,-1),colors.HexColor('#e9edf1')),('GRID',(0,0),(-1,-1),.35,colors.HexColor('#aab4bf')),('VALIGN',(0,0),(-1,-1),'TOP'),('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),4)]))
        flow.append(t)
    def value(row,i): return row[i] if row is not None and len(row)>i else ''
    def company(row):
        return [(label,value(row,i)) for i,label in [(1,'Razão social'),(6,'Nome de fantasia'),(2,'CNPJ'),(3,'Endereço'),(7,'Bairro'),(8,'CEP'),(4,'Telefone')]]
    def formatted_date(v): return dt(v).strftime('%d/%m/%Y') if v else ''
    title('1.1 IDENTIFICAÇÃO DO CONTRATANTE',1)
    identity(company(c))
    title('1.2 IDENTIFICAÇÃO DO CONTRATADO',1)
    for provider in dict.fromkeys(r[3] for r in pm):
        pr=get('Prestadores',provider) if provider else None
        identity(company(pr)); flow.append(Spacer(1,8))
    title('1.3 IDENTIFICAÇÃO DO RESPONSÁVEL TÉCNICO',1)
    for key in dict.fromkeys((r[4],r[6]) for r in pm):
        rt=get('Responsáveis técnicos',key[0]) if key[0] else None
        identity([(label,value(rt,i)) for i,label in [(1,'Nome completo'),(2,'Titulação profissional'),(3,'Registro no CREA'),(4,'Telefone')]]+[('Número da ART',key[1])]); flow.append(Spacer(1,8))
    title('1.4 VIGÊNCIA DO PMOC',1)
    for start,end in dict.fromkeys((r[5],r[7]) for r in pm):
        identity([('Data inicial',formatted_date(start)),('Data final',formatted_date(end)),('Ano de gestão',year)]); flow.append(Spacer(1,8))
    title('2 PROCEDIMENTOS EM SITUAÇÕES DE FALHA')
    body('Em atendimento ao art. 6º, alínea “a”, e ao item 6 do Anexo I da Portaria GM/MS nº 3.523/1998, as ocorrências deverão ser tratadas conforme os riscos, as instruções do fabricante e os requisitos aplicáveis da ABNT NBR 13971, NR-01, NR-10 e NR-12, quando pertinentes.')
    title('2.1 FALHA POTENCIAL',1)
    body('Condição identificável de degradação que pode evoluir para perda da função requerida. Ruídos, vibrações, redução de desempenho, alarmes ou alterações de temperatura devem ser comunicados à manutenção. A continuidade temporária somente será admitida após avaliação técnica documentada, sem comprometimento da segurança ou da qualidade do ar, com prazo definido para correção e monitoramento.')
    title('2.2 FALHA FUNCIONAL',1)
    body('Incapacidade total ou parcial de cumprir a função requerida. Interromper a operação quando houver risco ou perda das condições exigidas, sinalizar o equipamento e comunicar a manutenção. Em ambientes críticos, acionar o plano de contingência para assegurar condições ambientais compatíveis com a atividade.')
    title('2.3 INTERVENÇÃO E RETORNO À OPERAÇÃO',1)
    body('A intervenção deverá ser executada por pessoal autorizado e capacitado, mediante avaliação dos riscos e controle das fontes de energia, incluindo desenergização e impedimento de reenergização conforme a NR-10, quando aplicável. Não contornar dispositivos de proteção. Após a correção, verificar os parâmetros operacionais, a integridade das proteções e as condições sanitárias pertinentes antes da liberação por responsável autorizado.')
    title('2.4 REGISTRO DA OCORRÊNCIA',1)
    body('Registrar a identificação do equipamento, data e hora, sintomas, diagnóstico, medidas de controle, reparos, responsável pela intervenção, resultados dos testes e liberação. Avaliar a necessidade de revisar as rotinas do PMOC para prevenir reincidências.')
    title('3 PROCEDIMENTOS EM SITUAÇÕES DE EMERGÊNCIA')
    title('3.1 INCÊNDIO E PRINCÍPIO DE INCÊNDIO',1)
    body('Acionar o alarme e o plano de emergência, comunicar a brigada e orientar a evacuação pelas rotas de fuga. Acionar o Corpo de Bombeiros (193), conforme a gravidade. Desligar o sistema somente se seguro e conforme o plano de emergência, sem comprometer sistemas de controle de fumaça. O combate inicial é restrito a pessoal treinado, com agente extintor adequado e rota de fuga disponível. Não utilizar água em instalações elétricas energizadas.')
    title('3.2 SUPERAQUECIMENTO DE COMPONENTES ELÉTRICOS',1)
    body('Na presença de odor de queimado, aquecimento anormal ou sinais de arco elétrico, interromper a operação se seguro, isolar a área e comunicar a manutenção. A intervenção elétrica deve ser realizada por trabalhador autorizado, conforme a NR-10, com controle das energias perigosas. Investigar conexões, proteções, sobrecargas e isolamento antes da liberação. Não rearmar repetidamente dispositivos de proteção.')
    title('3.3 VAZAMENTO DE FLUIDO REFRIGERANTE',1)
    body('Afastar os ocupantes, restringir o acesso e acionar a equipe de emergência e manutenção. Identificar o fluido pela documentação do equipamento e ficha de segurança. Avaliar riscos de asfixia, toxicidade e inflamabilidade. Evitar fontes de ignição quando aplicável e não operar interruptores em atmosfera suspeita de inflamabilidade. A ventilação e a intervenção devem seguir o plano de emergência e ser conduzidas em condições seguras. Reparar o vazamento e verificar a estanqueidade antes da liberação.')
    title('3.4 FALHA DE DRENAGEM DE CONDENSADO',1)
    body('Interromper o equipamento afetado quando houver transbordamento ou risco elétrico, sinalizar a área molhada e proteger os ocupantes. Verificar bandejas, tubulações, sifões e bombas de condensado. Corrigir obstruções, vazamentos e condições de umidade, higienizar os componentes e testar a drenagem antes do retorno.')
    title('3.5 CONTAMINAÇÃO MICROBIOLÓGICA',1)
    body('Na suspeita de contaminação, comunicar o responsável técnico e avaliar a necessidade de isolamento do ambiente e suspensão do sistema afetado, evitando disseminação. Investigar fontes de umidade, filtros, serpentinas, bandejas e dutos. Executar limpeza e descontaminação conforme procedimentos técnicos aplicáveis. Verificar a eficácia das medidas, inclusive mediante avaliação da qualidade do ar quando indicada. Em serviços de saúde, envolver o controle de infecções.')
    title('3.6 INTERRUPÇÃO DA CLIMATIZAÇÃO DE AMBIENTES CRÍTICOS',1)
    body('Comunicar imediatamente os responsáveis pelo ambiente e acionar o plano de contingência. Monitorar temperatura, umidade, renovação de ar e diferenciais de pressão quando exigidos. Utilizar sistemas de reserva previstos no plano ou transferir atividades, pacientes ou materiais conforme decisão da equipe responsável. Não retomar atividades críticas até o restabelecimento e verificação das condições ambientais requeridas.')
    title('3.7 COMUNICAÇÃO E LIBERAÇÃO TÉCNICA',1)
    body('Comunicar a administração, manutenção, responsável técnico e demais equipes pertinentes. Registrar equipamento, local, data e hora, ocorrência, medidas adotadas, responsáveis e resultados dos testes. Manter o equipamento interditado enquanto persistir risco. Autorizar o retorno somente após correção da causa, verificação das proteções, testes operacionais e avaliação sanitária quando aplicável, com liberação documentada por profissional competente. Informar os ocupantes afetados e revisar o PMOC quando necessário.')
    title('4 CONTROLE DA QUALIDADE DO AR')
    for texto in [
        'O controle da qualidade do ar interior deverá integrar a gestão do PMOC, conforme o art. 3º da Lei Federal nº 13.589/2018 e a Portaria GM/MS nº 3.523/1998. Para ambientes não residenciais climatizados artificialmente, adotar os critérios aplicáveis da ABNT NBR 17037:2023, em sua versão vigente, e os regulamentos específicos para ambientes de uso restrito.',
        'As medidas preventivas deverão abranger a renovação e a filtragem do ar, a higienização dos componentes, o controle da umidade e da condensação e a identificação de fontes internas e externas de contaminação. A manutenção deverá considerar a ABNT NBR 13971 e os requisitos do projeto, a ABNT NBR 16401-3 e, quando aplicáveis, as ABNT NBR 14679 e 15848.',
        'O plano de amostragem deverá considerar a área climatizada, a ocupação, o uso dos ambientes e as características dos sistemas, observando os critérios de representatividade, quantidade de amostras, métodos e frequência definidos na norma aplicável. Avaliar os parâmetros físicos, químicos e biológicos pertinentes, incluindo temperatura, umidade, velocidade do ar, dióxido de carbono, material particulado e fungos.',
        'As medições deverão utilizar instrumentos com calibração rastreável, observados os requisitos de acreditação aplicáveis. A competência dos laboratórios deverá ser demonstrada conforme os requisitos aplicáveis da ABNT NBR ISO/IEC 17025, considerando o escopo dos ensaios e a independência das atividades de manutenção.',
        'Resultados não conformes deverão motivar investigação das fontes, medidas corretivas e reavaliação da eficácia. Os relatórios deverão identificar os pontos, métodos, resultados, referências e responsáveis, permanecendo disponíveis à fiscalização e para divulgação pertinente aos ocupantes. O PMOC não substitui a avaliação da qualidade do ar interior.',
    ]: flow.append(p(texto,intro_style))
    title('5 DIVULGAÇÃO DOS DADOS')
    for texto in ['O estabelecimento deverá assegurar a divulgação dos procedimentos e dos resultados das atividades de manutenção, operação e controle dos sistemas de climatização aos ocupantes dos ambientes climatizados, em atendimento ao disposto no art. 6º, alínea “d”, da Portaria GM/MS nº 3.523, de 28 de agosto de 1998.', 'A divulgação das informações deverá ocorrer de maneira clara, objetiva e acessível, por meio físico ou eletrônico, contemplando os registros das atividades de manutenção realizadas, suas respectivas periodicidades, as condições operacionais dos equipamentos e as medidas corretivas adotadas, quando aplicáveis.', 'Os resultados das avaliações da qualidade do ar interior deverão ser disponibilizados aos ocupantes, considerando os parâmetros avaliados, os valores referenciais aplicáveis, as conclusões técnicas e as medidas de controle adotadas, observando-se os critérios estabelecidos na ABNT NBR 17037, em sua edição vigente.', 'Na identificação de condições que possam comprometer a qualidade do ar interior ou representar riscos à saúde e à segurança dos ocupantes, deverão ser adotadas medidas corretivas, acompanhadas da comunicação aos responsáveis pelo estabelecimento e aos usuários potencialmente afetados.', 'Os documentos integrantes do Plano de Manutenção, Operação e Controle, incluindo os registros de manutenção, relatórios técnicos, cronogramas e resultados das avaliações da qualidade do ar interior, deverão permanecer organizados, atualizados e disponíveis para apresentação aos órgãos de fiscalização competentes.', 'A divulgação e o controle documental deverão assegurar a rastreabilidade das informações, contribuindo para a transparência das ações executadas, a prevenção de riscos à saúde dos ocupantes e o atendimento aos requisitos legais e técnicos aplicáveis aos sistemas de climatização artificial.']: flow.append(p(texto,intro_style))
    def freq(a):
        n=int(a[3]); unit=str(a[4]).lower()
        if unit == 'meses':
            return {1:'Mensal',2:'Bimestral',3:'Trimestral',4:'Quadrimestral',5:'Quinquemestral',6:'Semestral',12:'Anual',24:'Bienal',36:'Trienal'}.get(n, f'A cada {n} meses')
        return {1:'Diária',7:'Semanal',14:'Quinzenal (14 dias)',15:'Quinzenal'}.get(n, f'A cada {n} dias')
    title('6 AÇÕES AGENDADAS E PERIODICIDADES')
    grouped = scheduled_action_groups(actions, schedule, get)
    if not grouped: body('Não há ações agendadas para o cliente e ano selecionados.')
    else:
        by_type = defaultdict(list)
        for (type_id, interval, unit), procedures in grouped:
            periodicity = freq((None, type_id, None, interval, unit))
            for procedure in sorted(procedures.values(), key=str.casefold):
                import re
                parts=re.split(r";\s*(?=\(?\d+-\d+-\d+)",procedure)
                for part in parts:by_type[type_id].append([periodicity, part])
        for type_id, records in by_type.items():
            flow.append(p('Tipo de aparelho: '+str(get('Tipos',type_id)[1]), 'Heading2'))
            table(['Periodicidade','Procedimento'],records,[100,width-100])
            flow.append(Spacer(1,12))
    title('7 REGISTRO DAS AÇÕES REALIZADAS DO PMOC');body('Registros de ações realizadas e pendentes no ano selecionado, organizados por número do PMOC e data.')
    counts, due, due_done = maintenance_summary(schedule, maintenance, dt, reference)
    total=sum(counts.values())
    def pct(n,d): return (f'{100*n/d:.2f}'.replace('.',',')+'%') if d else 'Não aplicável'
    title('7.1 INDICADORES DE MANUTENÇÃO',1)
    body(f'Data de referência: {reference:%d/%m/%Y}. Cada ação programada no ano é contada uma única vez. Execuções com ressalvas são contabilizadas como realizadas.')
    table(['Indicador','Quantidade','Percentual'], [['Total programado',total,pct(total,total)]]+[[STATUS_LABELS[k],v,pct(v,total)] for k,v in counts.items()]+[['Exigíveis até a data de referência',due,'—'],['Exigíveis realizadas',due_done,pct(due_done,due)]],[width*.60,width*.18,width*.22])
    if total:
        from reportlab.graphics.shapes import Rect, String
        chart=Drawing(width,62); x=0
        for k,v in counts.items():
            if v:chart.add(Rect(x,38,width*v/total,15,fillColor=colors.HexColor(STATUS_COLORS[k]),strokeColor=None));x+=width*v/total
        for i,(k,v) in enumerate(counts.items()):chart.add(String(0,26-i*11,f'{STATUS_LABELS[k]}: {pct(v,total)}',fontSize=9,fillColor=colors.HexColor(STATUS_COLORS[k])))
        flow.append(chart)
    body('Percentual realizado: ações realizadas / total programado. Cumprimento das exigíveis: ações com data prevista até a referência e realizadas até essa data / total exigível. Não mede pontualidade.')
    months='JAN FEV MAR ABR MAI JUN JUL AGO SET OUT NOV DEZ'.split(); widths=[35,91]+[26]*12+[width-438]
    def base(e):
        a=amb[e[1]];return [ids[a[1]][1],str(a[6] or a[2])+' / '+str(e[2] or '')]
    equipment={e[0]:e for e in eq}
    programs={r[0]:r for r in rows('Programação') if r[1] in equipment}
    data=[]
    done_results=('Executada','Executada com ressalvas')
    for r in programs.values():
        e=equipment[r[1]]; a=amb[e[1]]
        prefix=[ids[a[1]][1],a[6],a[2],e[2]]
        records=[m for m in maintenance if m[1]==r[0] and m[2] and m[4] in done_results and dt(m[2])<=reference]
        entries=[(dt(m[2]),m[4]) for m in records if dt(m[2]).year==year]
        if not records and dt(r[3]).year==year:
            entries.append((dt(r[3]),'Pendente (vencida)' if dt(r[3])<reference else 'Pendente'))
        for day, situation in entries:
            row=prefix+[day.strftime('%d/%m/%y'),situation]
            data.append((day,row,e[0], (int(actions[r[2]][3]), actions[r[2]][4]) if r[2] in actions else (0, "")))
    def equipment_blocks(records):
        grouped=defaultdict(list)
        for day,row,eid,interval in records:
            grouped[eid].append((day,row,interval))
        for e in eq:
            if e[0] not in grouped: continue
            a=amb[e[1]]
            fields=[('Nº PMOC',ids[a[1]][1]),('Sala',a[6]),('Setor',a[2]),('TAG',e[2])]
            def field(label,value):
                return Paragraph('<b>'+escape(label)+':</b> '+escape(str(value if value is not None else '')),small)
            header=Table([[field(*f) for f in fields]],colWidths=[width*.16,width*.30,width*.30,width*.24],hAlign='LEFT')
            header.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),colors.HexColor('#e9edf1')),('VALIGN',(0,0),(-1,-1),'TOP'),('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6)]))
            header.keepWithNext=True
            start=len(flow)
            flow.append(header)
            intervals=sorted({interval for _,_,interval in grouped[e[0]]},key=lambda x:(x[1],x[0]))
            for interval in intervals:
                n,unit=interval
                unit_label = ('mês' if n == 1 else 'meses') if unit.lower() == 'meses' else ('dia' if n == 1 else 'dias')
                flow.append(p(f'Intervalo: {n} {unit_label} – {freq((None,None,None,n,unit))}' if n else 'Intervalo não informado',interval_style))
                for state,label in STATUS_LABELS.items():
                    col=colors.HexColor(STATUS_COLORS[state])
                    dates=sorted({day for day,row,key in grouped[e[0]] if key==interval and maintenance_status(day, row[-1] in done_results, reference)==state})
                    style=ParagraphStyle('action_dates',parent=small,fontSize=10,leading=14,textColor=col,spaceBefore=4,spaceAfter=4)
                    flow.append(Paragraph('<b>'+label+':</b> '+(' &nbsp; • &nbsp; '.join(day.strftime('%d/%m/%y') for day in dates) if dates else '—'),style))
            flow.append(Spacer(1,10))
            if len(flow)-start<=20:flow[start:]=[KeepTogether(flow[start:])]
    def legend():
        flow.append(p('Legenda:',header_style))
        t=Table([['',p(label,small)] for label in STATUS_LABELS.values()],colWidths=[12,width-12],rowHeights=[16]*3,hAlign='LEFT')
        t.setStyle(TableStyle([('BACKGROUND',(0,i),(0,i),colors.HexColor('#FBC02D' if state=='a_vencer' else STATUS_COLORS[state])) for i,state in enumerate(STATUS_LABELS)]+[('VALIGN',(0,0),(-1,-1),'MIDDLE'),('TOPPADDING',(0,0),(-1,-1),0),('BOTTOMPADDING',(0,0),(-1,-1),0)]))
        flow.extend([t,Spacer(1,8)])
    legend()
    equipment_blocks(data)
    if not data: body('Não há ações realizadas ou pendentes no ano selecionado.')
    title('8 CRONOGRAMA DE MANUTENÇÃO')
    body(f'Ano de gestão: {year}. As colunas correspondem ao mês previsto na programação. Em azul, o dia efetivo da realização; em amarelo, o dia previsto ainda não vencido; em vermelho, o dia previsto vencido e não executado. Data de referência: {reference:%d/%m/%Y}. Quando a execução ocorrer em outro mês, será indicada a data completa. Células vazias indicam ausência de programação.')
    legend()
    calendar_style=ParagraphStyle('calendar',parent=small,fontSize=8,leading=10,alignment=1)
    completed=defaultdict(list)
    for m in maintenance:
        if m[2] and m[4] in done_results and dt(m[2])<=reference: completed[m[1]].append(dt(m[2]))
    for e in eq:
        records=schedule.get(e[0],[])
        if not records: continue
        a=amb[e[1]]
        heading=Paragraph('<b>Nº PMOC:</b> '+escape(str(ids[a[1]][1]))+' | <b>Tipo:</b> '+escape(str(get('Tipos',e[3])[1]))+'<br/><b>Sala:</b> '+escape(str(a[6] or ''))+' | <b>Setor:</b> '+escape(str(a[2] or ''))+' | <b>TAG:</b> '+escape(str(e[2] or '')),small)
        heading.keepWithNext=True
        groups=defaultdict(lambda:defaultdict(set))
        for r in records:
            action=actions.get(r[2]); key=(int(action[3]),action[4]) if action else (0,'')
            planned=dt(r[3]); actual=completed.get(r[0],[])
            for d in actual or [planned]:
                groups[key][planned.month].add((d,bool(actual)))
        matrix=[[p('Periodicidade',header_style)]+[p(m,ParagraphStyle('month_header',parent=calendar_style,fontName='Helvetica-Bold')) for m in months]]
        for (n,unit), cells in sorted(groups.items(),key=lambda x:(x[0][1],x[0][0])):
            row=[p(freq((None,None,None,n,unit)) if n else 'Não informada',small)]
            for month in range(1,13):
                values=[]
                for d,done in sorted(cells.get(month,set())):
                    label=d.strftime('%d') if (d.month==month and d.year==year) else d.strftime('%d/%m/%y')
                    if len(label)>2: label=label.replace('/', '/<br/>',1)
                    values.append('<font color="'+STATUS_COLORS[maintenance_status(d, done, reference)]+'">'+label+'</font>')
                row.append(Paragraph('<br/>'.join(values),calendar_style))
            matrix.append(row)
        t=Table(matrix,colWidths=[84]+[(width-84)/12]*12,repeatRows=1,hAlign='LEFT')
        t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#e9edf1')),('GRID',(0,0),(-1,-1),.35,colors.HexColor('#aab4bf')),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(1,0),(-1,-1),1),('RIGHTPADDING',(1,0),(-1,-1),1)]))
        flow.extend([KeepTogether([heading,t]),Spacer(1,12)])
    if not schedule: body('Não há programações cadastradas para o ano selecionado.')
    title('9 RELAÇÃO DE EQUIPAMENTOS INSTALADOS NO AMBIENTE')
    installed=sum((capacidade(e[7]) or 0 for e in eq))
    body(f'Capacidade nominal instalada: {fmt_btu(installed)} BTU/h | {fmt(installed/12000)} TR. Não equivale à carga térmica calculada.')
    for e in eq:
        start=len(flow);a=amb[e[1]]
        table(['PMOC / TAG','Tipo','Fabricante','Modelo','BTU/h'],[[str(ids[a[1]][1])+' / '+str(e[2] or '—'),get('Tipos',e[3])[1],e[4],e[5],fmt_btu(capacidade(e[7]))]],[width*.20,width*.20,width*.22,width*.22,width*.16])
        flow.append(p(f'Setor: {a[2]} | Sala: {a[6]} | Área: {a[3] or "—"} m² | Ocupantes fixos: {a[4] or "—"} | Flutuantes: {a[5] or "—"} | Série: {e[6] or "—"} | Classificação: {a[7] if len(a)>7 and a[7] else "Não avaliada"}',small))
        flow[start:]=[KeepTogether(flow[start:])]
    body(f'Pendências cadastrais: {sum(ausente(e[2]) for e in eq)} sem TAG; {sum(ausente(e[4]) for e in eq)} sem fabricante; {sum(ausente(e[5]) for e in eq)} sem modelo; {sum(ausente(e[6]) for e in eq)} sem série. A classificação dos ambientes depende de avaliação técnica.')
    title('10 CONSIDERAÇÕES FINAIS')
    body('A execução das atividades previstas neste plano deverá ser acompanhada pelos responsáveis designados, com atualização dos registros e avaliação das condições de operação dos sistemas. As pendências deverão ser tratadas conforme os riscos identificados e os prazos definidos pelo responsável técnico.')
    for rid in dict.fromkeys(r[4] for r in pm):
        rt=get('Responsáveis técnicos',rid) if rid else None
        if not rt:continue
        signature=[]
        if len(rt)>5 and rt[5]:
            im=Image(io.BytesIO(base64.b64decode(rt[5].split(',',1)[1])));im._restrictSize(180,75);im.hAlign='CENTER';signature.append(im)
        else:signature.append(Spacer(1,35))
        centered=ParagraphStyle('signature',parent=small,alignment=1)
        signature.extend([p('________________________________________',centered),p(rt[1],centered),p(rt[2],centered),p('CREA: '+str(rt[3] or ''),centered)])
        flow.extend([Spacer(1,18),KeepTogether(signature)])
    title('REFERÊNCIAS')
    flow[-1].style.alignment=1
    for ref in [
        'BRASIL. Lei nº 13.589, de 4 de janeiro de 2018.',
        'BRASIL. Ministério da Saúde. Portaria GM/MS nº 3.523, de 28 de agosto de 1998.',
        'BRASIL. Ministério do Trabalho e Emprego. NR-01 — Disposições gerais e gerenciamento de riscos ocupacionais.',
        'BRASIL. Ministério do Trabalho e Emprego. NR-10 — Segurança em instalações e serviços em eletricidade.',
        'BRASIL. Ministério do Trabalho e Emprego. NR-12 — Segurança no trabalho em máquinas e equipamentos, quando aplicável.',
        'BRASIL. Ministério do Trabalho e Emprego. NR-23 — Proteção contra incêndios.',
        'ABNT. NBR 5410 — Instalações elétricas de baixa tensão.',
        'ABNT. NBR 7256 — Tratamento de ar em estabelecimentos assistenciais de saúde, quando aplicável.',
        'BRASIL. Anvisa. RDC nº 50/2002 — Regulamento técnico para planejamento, programação, elaboração e avaliação de projetos físicos de estabelecimentos assistenciais de saúde, quando aplicável.',
        'BRASIL. Ministério do Trabalho e Emprego. NR-32 — Segurança e Saúde no Trabalho em Serviços de Saúde, quando aplicável.',
        'ABNT. NBR 14276 — Brigada de incêndio e emergência, quando aplicável.',
        'ABNT. NBR 16069 — Segurança em sistemas frigoríficos.',
        'ABNT. Série NBR ISO 5149 — Sistemas de refrigeração e bombas de calor: segurança e requisitos ambientais, quando aplicável.',
        'ABNT. NBR 13971 — Manutenção programada de sistemas de refrigeração, climatização, ventilação e aquecimento.',
        'ABNT. NBR 17037 — Qualidade do ar interior em ambientes não residenciais climatizados artificialmente.',
        'ABNT. Série NBR 16401 — Instalações de condicionamento de ar.',
        'ABNT. NBR 14679 e NBR 15848 — Higienização e atividades que afetam a qualidade do ar interior, quando aplicáveis.',
        'ABNT. NBR ISO/IEC 17025 — Competência de laboratórios de ensaio e calibração.',
        'ABNT. NBR 10719, NBR 6024, NBR 6027 e NBR 6023 — Referências de apresentação documental.',
    ]: flow.append(p(ref, ParagraphStyle('ref',fontName='Helvetica',fontSize=10,leading=13,spaceAfter=4,alignment=0)))
    flow.append(p('Referências complementares: plano de emergência do estabelecimento, instruções técnicas do Corpo de Bombeiros competente, manuais dos fabricantes e fichas de dados de segurança dos fluidos refrigerantes.', ParagraphStyle('ref_complementar',fontName='Helvetica',fontSize=10,leading=13,spaceAfter=4)))
    body('Verificar as edições vigentes e a aplicabilidade das referências antes da aprovação técnica do plano.')
    if art_loader:
        import fitz
        for index,(numero,nome,data) in enumerate(art_loader(pm),1):
            with fitz.open(stream=data,filetype='pdf') as art:
                for j,pg in enumerate(art):
                    page()
                    if j==0:title(f'ANEXO {index} – ANOTAÇÃO DE RESPONSABILIDADE TÉCNICA (ART) {numero}')
                    else:flow.append(p(f'ART {numero} – continuação ({j+1}/{len(art)})',small))
                    pix=pg.get_pixmap(dpi=220,alpha=False)
                    # Fit the complete original page proportionally inside the report frame.
                    heading=flow[-1]
                    frame_height=A4[1]-5*cm-12
                    _, heading_height=heading.wrap(width,frame_height)
                    available_height=frame_height-heading_height-heading.getSpaceBefore()-heading.getSpaceAfter()-2
                    scale=min(width/pix.width,available_height/pix.height)
                    im=Image(io.BytesIO(pix.tobytes('png')),width=pix.width*scale,height=pix.height*scale)
                    im.hAlign='CENTER';flow.append(im)
    class Pages(Canvas):
        def __init__(self,*a,**kw):super().__init__(*a,**kw);self.states=[]
        def showPage(self):self.states.append(dict(self.__dict__));self._startPage()
        def save(self):
            for s in self.states:
                self.__dict__.update(s);self.setFont('Helvetica',9);self.setFillColor(colors.HexColor('#475569'));self.setStrokeColor(colors.HexColor('#aab4bf'));self.setLineWidth(.5);self.line(3*cm,1.5*cm,A4[0]-2*cm,1.5*cm);self.drawString(3*cm,1*cm,f'Chave de controle: {control_key}');self.drawRightString(A4[0]-2*cm,1*cm,f'{self._pageNumber:02d} de {len(self.states):02d}');Canvas.showPage(self)
            Canvas.save(self)
    class Documento(SimpleDocTemplate):
        def afterFlowable(self, item):
            level=getattr(item,'toc_level',None)
            if level is not None:
                self.notify('TOCEntry',(level,item.getPlainText(),self.page))
    Documento(path,pagesize=A4,leftMargin=3*cm,rightMargin=2*cm,topMargin=3*cm,bottomMargin=2*cm).multiBuild(flow,canvasmaker=Pages)
    from protecao_pdf import proteger_pdf
    proteger_pdf(path)
