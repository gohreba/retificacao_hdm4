"""Retificação: leitura sem modificação dos insumos originais."""
from io import BytesIO
from zipfile import ZipFile
from decimal import Decimal
import re, unicodedata, hashlib, xml.etree.ElementTree as ET
from pypdf import PdfReader
N={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
PROJECTS={'SC-110':{'name':'Pomerode – Pé da Serra | VARIAÇÃO VMD','contract':'CT-00156/2021','variant':'varia','endrow':14,'suprow':22,'lengthcell':'H1'},'SC-283':{'name':'Águas de Chapecó – Palmitos | SEM RECAPE','contract':'CT-00039/2021','variant':'sem recape','endrow':18,'suprow':26,'lengthcell':'AP6'}}
def norm(s):
 s=re.sub(r'#U([0-9a-fA-F]{4})',lambda m:chr(int(m[1],16)),str(s)); return ''.join(c for c in unicodedata.normalize('NFD',s.lower()) if not unicodedata.combining(c)).strip()
def sha(b): return hashlib.sha256(b).hexdigest()
def money(s): return Decimal(s.replace('.','').replace(',','.'))
def parse_pdf(data):
 t='\n'.join(p.extract_text(extraction_mode='layout') or '' for p in PdfReader(BytesIO(data)).pages)
 def field(pattern):
  m=re.search(pattern,t,re.M); return m[1].strip() if m else ''
 pat=r'-?\d[\d.]*,\d{2}'
 rows=[]
 for line in t.splitlines():
  m=re.match(r'^\s*(\d+)\s+(.+?)\s{2,}('+pat+r')\s+('+pat+r')\s+('+pat+r')\s+('+pat+r')\s+('+pat+r')\s*$',line)
  if m: rows.append({'codigo':m[1],'grupo':m[2].strip(),'contratado':float(money(m[3])),'acumulado':float(money(m[4]))})
 total=field(r'Total da Obra\s+'+pat+r'\s+('+pat+r')')
 if not rows or not total: raise ValueError('Tabela de medição não reconhecida; não utilizar extração parcial.')
 if sum(Decimal(str(r['acumulado'])) for r in rows)!=money(total): raise ValueError('Soma dos grupos difere do total do relatório.')
 obs=field(r'^\s*Observação\s*:\s*(.*)$')
 def pct(name):
  v=field(r'^\s*%\s*'+name+r'\s*:\s*([\d.,]+)%');return float(money(v)) if v else None
 return {'contract':field(r'^\s*Contrato\s*:\s*(CT-\S+)'),'measurement':field(r'^\s*Medição\s*:\s*(.+)$'),'date':field(r'^\s*Data da Medição\s*:\s*(\S+)'),'length':float(money(field(r'^\s*Dimensão\s*:\s*([\d.,]+)'))),'final':'medicao final' in norm(t),'obra_finalizada':bool(re.fullmatch(r'obra\s+(?:finalizada|concluida)[.!]?',norm(obs))),'observacao':obs,'execucao_fisica_pct':pct('Físico'),'execucao_financeira_pct':pct('Financeiro'),'total':float(money(total)),'rows':rows,'sha256':sha(data)}
def xlsx_read(data):
 with ZipFile(BytesIO(data)) as z:
  ss=[''.join(n.itertext()) for n in ET.fromstring(z.read('xl/sharedStrings.xml')).findall('s:si',N)] if 'xl/sharedStrings.xml' in z.namelist() else []
  wb=ET.fromstring(z.read('xl/workbook.xml')); rel=ET.fromstring(z.read('xl/_rels/workbook.xml.rels')); targets={a.attrib['Id']:a.attrib['Target'] for a in rel}; result={}
  for sheet in wb.findall('s:sheets/s:sheet',N):
   target=targets[sheet.attrib['{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id']]; path=target.lstrip('/') if target.startswith('/') else 'xl/'+target
   d={}
   for c in ET.fromstring(z.read(path)).findall('.//s:sheetData/s:row/s:c',N):
    v=c.findtext('s:v',None,N); kind=c.attrib.get('t')
    if kind=='inlineStr': v=''.join(c.find('s:is',N).itertext())
    elif v is None or kind=='e': continue
    elif kind=='s': v=ss[int(v)]
    elif kind not in ('str','b'):
     try: v=float(v)
     except ValueError: pass
    d[c.attrib['r']]=v
   result[norm(sheet.attrib['name'])]=d
  return result
def cleanpath(s):
 return str(s).replace('\\','/')
def label(s):
 return re.sub(r'#U([0-9a-fA-F]{4})',lambda m:chr(int(m[1],16)),cleanpath(s))
def searchkey(s):
 return re.sub(r'[^a-z0-9]+','',norm(s))
def inventory(data):
 with ZipFile(BytesIO(data)) as z:
  names=[n for n in z.namelist() if not z.getinfo(n).is_dir() and not cleanpath(n).endswith('/')]
 return {'mdb':[n for n in names if norm(n).endswith('.mdb')], 'xlsx':[n for n in names if norm(n).endswith('.xlsx')], 'workspace':[n for n in names if norm(cleanpath(n).split('/')[-1]) in ('objects.dat','objects.idx')], 'names':names}
def identify(data,code):
 p=PROJECTS[code]; inv=inventory(data); key=searchkey(code)
 target='pomerode' if code=='SC-110' else 'aguasdechapeco'
 def stem(n): return searchkey(cleanpath(n).split('/')[-1].rsplit('.',1)[0])
 def relevant(n): return key in stem(n) and target in stem(n)
 mdb=[n for n in inv['mdb'] if relevant(n)]
 variants=[n for n in mdb if searchkey(p['variant']) in stem(n) and (stem(n).startswith('restaura') or 'projeto' in stem(n))]
 networks=[n for n in mdb if stem(n).startswith(key) and searchkey(p['variant']) not in stem(n)]
 books=[n for n in inv['xlsx'] if relevant(n) and 'dadosdeprojetohdm' in stem(n) and not stem(n).endswith('v2')]
 return {'project':variants,'network':networks,'workbook':books}
def is_rundata(name):
 return searchkey(cleanpath(name).split('/')[-1])=='rundatamdb'
def validate_role_name(name,code,role):
 stem=searchkey(cleanpath(name).split('/')[-1].rsplit('.',1)[0])
 other='SC-283' if code=='SC-110' else 'SC-110'
 if searchkey(other) in stem or ('aguasdechapeco' in stem if code=='SC-110' else 'pomerode' in stem):
  raise ValueError(f'Arquivo {role} ({label(name)}) corresponde a outro projeto. Selecione o projeto correto na barra lateral: {PROJECTS[other]["name"]}, ou substitua o arquivo.')
 if role in ('project','network') and is_rundata(name):
  raise ValueError('RunData.mdb é um arquivo de processamento, não uma exportação de Project ou Road Network. Anexe o MDB exportado correto.')
 if role=='project' and ('restaura' in stem or 'projeto' in stem) and searchkey(code) in stem and searchkey(PROJECTS[code]['variant']) not in stem:
  raise ValueError(f'MDB do projeto não indica a variante esperada: {PROJECTS[code]["name"]}. Confira a exportação original.')
def load_project(data,code,selection=None,uploads=None):
 p=PROJECTS[code]; uploads=uploads or {}
 with ZipFile(BytesIO(data)) as z:
  candidates=identify(data,code)
  roles=('project','network','workbook'); selected={}; blobs={}
  for role in roles:
   if role in uploads:
    selected[role],blobs[role]=uploads[role]; continue
   choice=(selection or {}).get(role)
   if choice is None and len(candidates[role])==1: choice=candidates[role][0]
   if choice is None: raise ValueError(f'Arquivo {role} ausente ou ambíguo. Selecione ou carregue manualmente.')
   selected[role]=choice; blobs[role]=z.read(choice)
  for role in roles: validate_role_name(selected[role],code,role)
  if sha(blobs['project'])==sha(blobs['network']): raise ValueError('Projeto e rede devem ser arquivos MDB distintos.')
  for role in ('project','network'):
   if blobs[role][4:19] not in (b'Standard Jet DB', b'Standard ACE DB'): raise ValueError(f'{role}: arquivo não parece ser um banco Access MDB válido.')
   if not norm(selected[role]).endswith('.mdb'): raise ValueError(f'{role}: extensão esperada .mdb.')
  variants=[selected['project']]; networks=[selected['network']]; books=[selected['workbook']]
  workbook=xlsx_read(blobs['workbook'])
  expected=['orcamento','taxas de crescimento e vmd','caracteristicas das rodovias']
  absent=[n for n in expected if n not in workbook]
  if absent: raise ValueError('Planilha Dados de Projeto HDM incompatível: abas ausentes: '+', '.join(absent))
  b=workbook['orcamento'];
  if code=='SC-110' and canonical(b.get('B15',''))=='servicos diversos': raise ValueError('Esta planilha já foi retificada. Utilize a planilha original.')
  t=workbook['taxas de crescimento e vmd']; geom=workbook['caracteristicas das rodovias']
  source=b if code=='SC-110' else geom
  length=source.get(p['lengthcell'])
  if not isinstance(length,(int,float)) or length<=0:
   raise ValueError(f'Layout incompatível com {p["name"]}: extensão original ausente ou inválida na aba {"Orçamento" if code=="SC-110" else "Características das rodovias"}, célula {p["lengthcell"]}. Confira o projeto da barra lateral e a planilha original. Não será adotada outra extensão automaticamente.')
  budget=[{'celula':f'C{r}','grupo':b[f'B{r}'],'original':b[f'C{r}'],'fator':b[f'E{r}']} for r in range(6,p['endrow']+1)]
  sup=p['suprow']; rates={k:t[f'C{r}'] for k,r in zip(['VL','ON','VC1','VC2'],range(5,9))}; traffic=[]
  for r in range(103,200,4):
   sec=t.get(f'B{r}')
   if not isinstance(sec,str) or not sec.startswith('S') or 'SC-' not in sec: continue
   for k,c in zip(rates,'EFGH'):
    traffic.append({'secao':sec,'classe':k,'ano_base_planilha':int(t[f'D{r}']),'vmd_base':t[f'{c}{r}'],'ano_variacao_original':int(t[f'D{r+1}']),'normal_original':t[f'{c}{r+1}'],'atraido_original':t[f'{c}{r+2}'],'taxa':rates[k]})
  return {'project':p['name'],'project_mdb':variants[0],'network_mdb':networks[0],'workbook':books[0],'hashes':{role:sha(blobs[role]) for role in roles},'length':length,'budget':budget,'supervision_original':b[f'C{sup}'],'supervision_factor':b[f'E{sup}'],'supervision_cell':f'C{sup}','traffic':traffic}
def canonical(s):
 k=norm(s).replace('canteiro de obras','canteiro de obra')
 return {'obras de arte correntes':'oac','obras de arte corrente':'oac','obras de arte especial':'oae','obras de arte especiais':'oae'}.get(k,k)
def reconcile(project,measurement):
 orig={canonical(r['grupo']):r for r in project['budget']}; out=[]
 for m in measurement['rows']:
  key=canonical(m['grupo']); r=orig.pop(project.get('group_aliases',{}).get(key,key),None)
  out.append({**m,'celula':r['celula'] if r else 'SEM CORRESPONDÊNCIA','original':r['original'] if r else None,'fator':r['fator'] if r else None})
 return out,list(orig.values())
def schedule(start,end):
 if not 1900<=start<=end<=2100: raise ValueError('Cronograma inválido')
 n=end-start+1; base=Decimal('100')/n; base=base.quantize(Decimal('.000001')); return [{'ano':y,'percentual':float(base if y<end else Decimal(100)-base*(n-1))} for y in range(start,end+1)]
def traffic_preview(rows,end,mode):
 out=[]
 for r in rows:
  a=r['ano_base_planilha']; g=r['taxa']; v=r['vmd_base']; old=r['ano_variacao_original']; normal=r['normal_original']; attract=r['atraido_original']; opening=end+1
  for y in range(a,opening+1):
   veget=v*(1+g)**(y-a); base=veget; proj=veget
   if y==opening:
    if mode=='absolute': proj=normal+attract
    elif mode=='grow': proj=(normal+attract)*(1+g)**(y-old)
    else: raise ValueError('Método não aprovado')
   out.append({'secao':r['secao'],'classe':r['classe'],'ano':y,'base_previa':base,'projeto_previa':proj})
 return out
