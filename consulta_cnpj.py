import re,json
from urllib.request import urlopen, Request

def normalizar(valor):
 s=re.sub(r'[.\s/\-]','',str(valor)).upper()
 if not re.fullmatch(r'[A-Z0-9]{12}[0-9]{2}',s) or len(set(s))==1:raise ValueError('CNPJ inválido.')
 for weights in ([5,4,3,2,9,8,7,6,5,4,3,2],[6,5,4,3,2,9,8,7,6,5,4,3,2]):
  n=len(weights);rest=sum((ord(c)-48)*w for c,w in zip(s,weights))%11
  if int(s[n])!=(0 if rest<2 else 11-rest):raise ValueError('Dígitos verificadores do CNPJ inválidos.')
 return s

def formatar(s):return f'{s[:2]}.{s[2:5]}.{s[5:8]}/{s[8:12]}-{s[12:]}'
def campos(d):
 def val(k):return str(d.get(k) or '').strip()
 cep=val('cep');cep=cep[:5]+'-'+cep[5:] if re.fullmatch(r'\d{8}',cep) else cep
 endereco=', '.join(filter(None,[val('logradouro'),val('numero'),val('complemento'), ' - '.join(filter(None,[val('municipio'),val('uf')]))]))
 return {0:val('razao_social'),5:val('nome_fantasia'),2:endereco,6:val('bairro'),7:cep,3:val('ddd_telefone_1') or val('ddd_telefone_2')}
def consultar(s):
 s=normalizar(s)
 with urlopen(Request('https://brasilapi.com.br/api/cnpj/v1/'+s,headers={'User-Agent':'PMOC-Professional/1.57','Accept':'application/json'}),timeout=15) as response:d=json.load(response)
 if not isinstance(d,dict) or not d.get('razao_social'):raise ValueError('Consulta sem dados cadastrais.')
 if normalizar(d.get('cnpj',''))!=s:raise ValueError('CNPJ retornado não corresponde ao solicitado.')
 return campos(d),str(d.get('descricao_situacao_cadastral') or 'Não informada')
