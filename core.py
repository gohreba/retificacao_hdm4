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
 return {'contract':field(r'^\s*Contrato\s*:\s*(CT-\S+)'),'measurement':field(r'^\s*Medição\s*:\s*(.+)$'),'date':field(r'^\s*Data da Medição\s*:\s*(\S+)'),'length':float(money(field(r'^\s*Dimensão\s*:\s*([\d.,]+)'))),'final':'medicao final' in norm(t),'total':float(money(total)),'rows':rows,'sha256':sha(data)}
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
def load_project(data,code):
 p=PROJECTS[code]
 with ZipFile(BytesIO(data)) as z:
  names=z.namelist(); exports=[n for n in names if '/exports/' in norm(n) and norm(n).endswith('.mdb') and norm(code) in norm(n)]
  variants=[n for n in exports if p['variant'] in norm(n) and 'restaura' in norm(n)]
  networks=[n for n in exports if norm(n.split('/')[-1]).startswith(norm(code))]
  books=[n for n in names if n.lower().endswith('.xlsx') and 'dados de projeto hdm' in norm(n) and norm(code) in norm(n) and ' - v2' not in norm(n)]
  if any(len(a)!=1 for a in (variants,networks,books)): raise ValueError(f'Arquivos não identificados de forma única: projeto={variants}, rede={networks}, planilha={books}')
  workbook=xlsx_read(z.read(books[0])); b=workbook['orcamento']; t=workbook['taxas de crescimento e vmd']; geom=workbook['caracteristicas das rodovias']
  length=(b if code=='SC-110' else geom)[p['lengthcell']]
  budget=[{'celula':f'C{r}','grupo':b[f'B{r}'],'original':b[f'C{r}'],'fator':b[f'E{r}']} for r in range(6,p['endrow']+1)]
  sup=p['suprow']; rates={k:t[f'C{r}'] for k,r in zip(['VL','ON','VC1','VC2'],range(5,9))}; traffic=[]
  for r in range(103,200,4):
   sec=t.get(f'B{r}')
   if not isinstance(sec,str) or not sec.startswith('S') or 'SC-' not in sec: continue
   for k,c in zip(rates,'EFGH'):
    traffic.append({'secao':sec,'classe':k,'ano_base_planilha':int(t[f'D{r}']),'vmd_base':t[f'{c}{r}'],'ano_variacao_original':int(t[f'D{r+1}']),'normal_original':t[f'{c}{r+1}'],'atraido_original':t[f'{c}{r+2}'],'taxa':rates[k]})
  return {'project':p['name'],'project_mdb':variants[0],'network_mdb':networks[0],'workbook':books[0],'hashes':{n:sha(z.read(n)) for n in [variants[0],networks[0],books[0]]},'length':length,'budget':budget,'supervision_original':b[f'C{sup}'],'supervision_factor':b[f'E{sup}'],'supervision_cell':f'C{sup}','traffic':traffic}
def canonical(s): return norm(s).replace('canteiro de obras','canteiro de obra')
def reconcile(project,measurement):
 orig={canonical(r['grupo']):r for r in project['budget']}; out=[]
 for m in measurement['rows']:
  r=orig.pop(canonical(m['grupo']),None)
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
    if mode=='absolute': base=normal; proj=normal+attract
    elif mode=='grow': base=normal*(1+g)**(y-old); proj=(normal+attract)*(1+g)**(y-old)
    else: raise ValueError('Método não aprovado')
   out.append({'secao':r['secao'],'classe':r['classe'],'ano':y,'base_previa':base,'projeto_previa':proj})
 return out
