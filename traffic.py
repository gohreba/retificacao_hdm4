"""Retificação de tráfego dos dois layouts piloto; não altera MDBs.
G:J conservam o bloco de referência de abertura, separado da série cronológica.
"""
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from math import isclose, isfinite
import re, posixpath, json
from core import norm, sha, xlsx_read
from budget import Q, R, xml, dump, export_budget

VERSION='1.2.0'
SHEET='taxas de crescimento e vmd'
SHARED_MODES={'shared2024':'Demais obras em 2024 nas duas alternativas; obra avaliada em 2027','shared2027':'Demais obras e obra avaliada em 2027, com efeitos externos nas duas alternativas'}
MODES={
 **SHARED_MODES,
 'grow':'Projetar o total original de abertura até 2027 (hipótese da v1.1)',
 'increment':'Projetar somente o tráfego atraído/desviado original e somar à Base de 2027',
 'absolute':'Usar o total original de abertura sem crescimento adicional',
}
CLASSES=('VL','ON','VC1','VC2')
BLOCKS=range(20,93,8)

def cols(a,b):
 def name(i):
  s=''
  while i: i,r=divmod(i-1,26);s=chr(65+r)+s
  return s
 return [name(i) for i in range(a,b+1)]
ANNUAL=dict(zip(range(2025,2044),cols(11,29)))

def close(a,b): return isclose(float(a),float(b),rel_tol=1e-9,abs_tol=1e-7)
def sheet_path(z,name):
 wb=xml(z.read('xl/workbook.xml')); rel=xml(z.read('xl/_rels/workbook.xml.rels'))
 s=next((s for s in wb.find(Q('sheets')) if norm(s.get('name'))==name),None)
 if s is None: raise ValueError('Aba ausente: '+name)
 t=next(r.get('Target') for r in rel if r.get('Id')==s.get('{'+R+'}id'))
 return t.lstrip('/') if t.startswith('/') else posixpath.normpath(posixpath.join('xl',t))

def prepare_traffic(original,p,code,mode,end=2026):
 if mode not in MODES or end!=2026:raise ValueError('Selecione uma hipótese; piloto validado para conclusão em 2026.')
 if sha(original)!=p['hashes']['workbook']:raise ValueError('Planilha original diverge do diagnóstico.')
 t=xlsx_read(original)[SHEET]; blocks=[]; detail=[]; series=[]
 expected={'SC-110':2,'SC-283':5}[code]
 if len(p['traffic'])!=expected*4:raise ValueError('Quantidade de seções incompatível com o piloto.')
 for i,h in enumerate(BLOCKS):
  sr=103+4*i; sec=t.get('B'+str(h)); active=isinstance(sec,str) and bool(sec.strip()) and code in sec
  if [t.get(c+str(h)) for c in 'CDFKLM']!=[2021,2022,2024,2025,2026,2027] or t.get('AC'+str(h))!=2043 or t.get('G'+str(h))!='2024 variação' or t.get('I'+str(h))!='2024 novo':raise ValueError('Cabeçalho original incompatível, linha '+str(h))
  if t.get('D'+str(sr))!=2022 or any(t.get('D'+str(sr+j))!=2024 for j in (1,2,3)):raise ValueError('Ano original do resumo incompatível.')
  if not active and sec not in (None,0,''):raise ValueError('Seção não reconhecida: '+str(sec))
  rr=[]
  for j,k in enumerate(CLASSES):
   r=h+j+1; c='EFGH'[j]; rate=t['C'+str(5+j)]
   if not isinstance(rate,(int,float)) or not isfinite(rate) or rate<=-1:raise ValueError('Taxa inválida.')
   b=t.get('D'+str(r),0) or 0; n=t.get('G'+str(r),0) or 0; total=t.get('I'+str(r),0) or 0
   if any(not isinstance(v,(int,float)) or not isfinite(v) or v<0 for v in (b,n,total)):raise ValueError('VMD inválido.')
   if active:
    orig=next((x for x in p['traffic'] if x['secao']==sec and x['classe']==k),None)
    if not orig or not all(close(a,b_) for a,b_ in [(b,orig['vmd_base']),(n,orig['normal_original']),(total-n,orig['atraido_original']),(rate,orig['taxa']),(t.get('F'+str(r),0),b*(1+rate)**2)]):raise ValueError('Inconsistência entre resumo, série original e diagnóstico: '+str(sec)+' / '+k)
   elif any((b,n,total)):raise ValueError('Bloco não identificado contém tráfego.')
   growth=(1+rate)**3; base=n*growth if mode in SHARED_MODES else b*(1+rate)**5
   project=total*growth if mode=='grow' or mode in SHARED_MODES else base+(total-n)*growth if mode=='increment' else total
   if project<0:raise ValueError('Hipótese produz volume negativo.')
   row={'secao':sec if active else '', 'classe':k,'linha':r,'ano_base':2022,'taxa':rate,'vmd_base_2022':b,'normal_original_2024':n,'atraido_original_2024':total-n,'total_original_2024':total,'base_2026':n*(1+rate)**2 if mode=='shared2024' else b*(1+rate)**4,'base_2027':base,'projeto_2027':project,'diferenca_projeto_base_2027':project-base}
   rr.append(row)
   if active:
    detail.append(row)
    for y in range(2022,2044):
     bv=n*(1+rate)**(y-2024) if (mode=='shared2024' and y>=2024) or (mode=='shared2027' and y>=2027) else b*(1+rate)**(y-2022); pv=bv if y<=2026 else project*(1+rate)**(y-2027)
     series.append({'secao':sec,'classe':k,'ano':y,'vmd_base':bv,'vmd_projeto':pv,'diferenca':pv-bv})
  blocks.append((h,sr,active,rr))
 if sum(x[2] for x in blocks)!=expected:raise ValueError('Seções ativas não correspondem ao piloto.')
 return blocks,detail,series

def load_budget_package(package,original,p,m,code):
 """Verifica a proveniência de um ZIP da v1.1 (ou v1.2 aba 06)."""
 with ZipFile(BytesIO(package)) as z:
  files=[n for n in z.namelist() if n.lower().endswith('.xlsx')]
  if len(files)!=1:raise ValueError('Pacote precisa conter exatamente uma planilha XLSX.')
  a=json.loads(z.read('auditoria_orcamento.json')); b=z.read(files[0])
  if a.get('versao') not in ('1.1.0','1.2.0','1.7.6') or a.get('projeto')!=p['project'] or a.get('contrato')!=m['contract'] or a.get('sha_original')!=sha(original) or a.get('sha_medicao')!=m['sha256'] or a.get('sha_exportado')!=sha(b):raise ValueError('Pacote não corresponde ao projeto, planilha original ou medição ativos (hash/versão).')
  approval=a['confirmacoes']; result=a['resultado'];
  if (approval.get('conciliacao') is not None)!=(a.get('versao')=='1.7.6'):raise ValueError('Versão incompatível com a configuração de conciliação.')
  sup=None if result['supervisao_provisoria'] else result['supervisao_entrada']
  rebuilt,check=export_budget(original,p,m,code,sup,approval)
  if a.get('versao')=='1.7.6' and (check.get('conciliacao')!=a.get('conciliacao') or check['grupos']!=a.get('grupos') or check['status']!=a.get('status')):raise ValueError('Auditoria da conciliação divergente.')
  if check['resultado']!=result:raise ValueError('Valores de auditoria divergentes do orçamento recalculado.')
  # Compare all sheet XMLs against the validated budget output; allows metadata differences only.
  with ZipFile(BytesIO(b)) as bz,ZipFile(BytesIO(rebuilt)) as rz:
   sheets=[n for n in rz.namelist() if re.fullmatch(r'xl/worksheets/sheet\d+\.xml',n)]
   if any(bz.read(n)!=rz.read(n) for n in sheets):raise ValueError('Conteúdo das abas não corresponde à exportação original da aba 06. Use o ZIP original sem salvar no Excel.')
  csv_data=z.read('grupos_retificados.csv')
  if a.get('versao')=='1.7.6':
   from budget_ui import csv_bytes
   if csv_data!=csv_bytes(check['grupos']):raise ValueError('CSV de grupos não corresponde à conciliação auditada.')
  return b,a,csv_data

def export_traffic(original,budget_copy,budget_audit,p,code,mode,approval):
 if not approval or not all(approval.get(k) for k in ('metodo','premissas','exportacao')):raise ValueError('Confirmações de tráfego obrigatórias.')
 if budget_audit.get('sha_original')!=sha(original) or budget_audit.get('sha_exportado')!=sha(budget_copy) or budget_audit.get('projeto')!=p['project']:raise ValueError('Orçamento não corresponde ao original.')
 blocks,detail,series=prepare_traffic(original,p,code,mode)
 edits=[]
 with ZipFile(BytesIO(original)) as oz, ZipFile(BytesIO(budget_copy)) as bz:
  path=sheet_path(bz,SHEET)
  if bz.read(path)!=oz.read(sheet_path(oz,SHEET)):raise ValueError('A aba de tráfego do orçamento já foi modificada.')
  root=xml(bz.read(path)); sd=root.find(Q('sheetData')); cells={c.get('r'):c for c in sd.iter(Q('c'))}; rows={int(r.get('r')):r for r in sd}
  def colidx(a):
   i=0
   for ch in re.match(r'[A-Z]+',a).group():i=i*26+ord(ch)-64
   return i
  def setcell(a,v,f=None,style_from=None):
   c=cells.get(a); r=int(re.search(r'\d+',a).group())
   if c is None:
    if r not in rows:raise ValueError('Linha inesperada: '+str(r))
    c=xml(('<c xmlns="'+Q('c').split('}')[0][1:]+'" r="'+a+'"/>').encode()); row=rows[r]
    at=next((i for i,x in enumerate(row) if x.tag==Q('c') and colidx(x.get('r'))>colidx(a)),len(row));row.insert(at,c);cells[a]=c
   if style_from and cells.get(style_from) is not None and cells[style_from].get('s') is not None:c.set('s',cells[style_from].get('s'))
   oldf=c.find(Q('f'));oldv=c.findtext(Q('v'))
   if oldf is not None or oldv is not None or v is not None:edits.append({'celula':a,'formula_original':oldf.text if oldf is not None else None,'cache_original':oldv,'formula_nova':f,'valor_novo':v})
   for child in list(c):
    if child.tag in (Q('f'),Q('v'),Q('is')):c.remove(child)
   c.attrib.pop('t',None)
   if v is None:return
   if isinstance(v,str):
    c.set('t','inlineStr'); from lxml import etree as E; E.SubElement(E.SubElement(c,Q('is')),Q('t')).text=v;return
   from lxml import etree as E
   if f is not None:E.SubElement(c,Q('f')).text=f
   E.SubElement(c,Q('v')).text=format(float(v),'.16g')
  for h,sr,active,rr in blocks:
   # Replace complete shared header groups, preserving year values and base-year reference.
   for c,y in zip('CDEF',range(2021,2025)):
    if c=='C':setcell(c+str(h),y,None if h==20 else 'C20')
    else:setcell(c+str(h),y,f'{chr(ord(c)-1)}{h}+1')
   for c,v in [('G','2027 Base (ref.)'),('H','%'),('I','2027 Projeto (ref.)'),('J','%')]:setcell(c+str(h),v)
   for y,c in ANNUAL.items():setcell(c+str(h),y,f'F{h}+{y-2024}')
   setcell('B'+str(h-1),'Rota Atual — G:J: referência 2027; série anual em C:F e K:AC' if mode not in SHARED_MODES else 'Rota Atual — demais obras '+('2024' if mode=='shared2024' else '2027')+'; obra avaliada 2027; G:J referência')
   totalrow=h+5; annualrow=h+6
   btot=sum(x['base_2027'] for x in rr);ptot=sum(x['projeto_2027'] for x in rr)
   for j,x in enumerate(rr):
    r=x['linha']; rate=x['taxa']; gr=f'$C${5+j}'; b=x['vmd_base_2022']; pv=x['projeto_2027']; bv=x['base_2027']; total=x['total_original_2024']; delta=x['atraido_original_2024']
    if mode=='shared2024':setcell(f'F{r}',x['normal_original_2024'],None)
    setcell(f'G{r}',bv,f'{x["normal_original_2024"]:.16g}*(1+{gr})^3' if mode in SHARED_MODES else f'L{r}*(1+{gr})')
    if mode=='grow' or mode in SHARED_MODES: f=f'{total:.16g}*(1+{gr})^3'
    elif mode=='increment':f=f'G{r}+({delta:.16g})*(1+{gr})^3'
    else:f=f'{total:.16g}'
    setcell(f'I{r}',pv,f)
    setcell(f'H{r}',bv/btot if btot else 0,f'IFERROR(G{r}/$G${totalrow},0)')
    setcell(f'J{r}',pv/ptot if ptot else 0,f'IFERROR(I{r}/$I${totalrow},0)')
    for y,c in ANNUAL.items():
     val=(x['normal_original_2024']*(1+rate)**(y-2024) if mode=='shared2024' else b*(1+rate)**(y-2022)) if y<=2026 else pv*(1+rate)**(y-2027)
     prev='F' if y==2025 else 'K' if y==2026 else 'I' if y==2027 else ANNUAL[y-1]
     f=f'{prev}{r}' if y==2027 else f'{prev}{r}*(1+{gr})'
     setcell(c+str(r),val,f)
   for c,tot in ([('F',sum(x['normal_original_2024'] for x in rr))] if mode=='shared2024' else [])+[('G',btot),('I',ptot)]+[(c,sum((x['normal_original_2024']*(1+x['taxa'])**(y-2024) if mode=='shared2024' else x['vmd_base_2022']*(1+x['taxa'])**(y-2022)) if y<=2026 else x['projeto_2027']*(1+x['taxa'])**(y-2027) for x in rr)) for y,c in ANNUAL.items()]:
    setcell(c+str(totalrow),tot,f'SUM({c}{h+1}:{c}{h+4})')
   # Existing annual accumulation rows only, keeping 2024–2043 and avoiding double count of reference 2027.
   if active or cells.get('I'+str(annualrow)) is not None and cells['I'+str(annualrow)].find(Q('f')) is not None:
    vals={2024:sum(x['normal_original_2024'] if mode=='shared2024' else x['vmd_base_2022']*(1+x['taxa'])**2 for x in rr)}
    setcell('F'+str(annualrow),vals[2024]*365,f'F{totalrow}*365',style_from='K'+str(annualrow))
    setcell('I'+str(annualrow),None)
    for y,c in ANNUAL.items():
     vals[y]=sum((x['normal_original_2024']*(1+x['taxa'])**(y-2024) if mode=='shared2024' else x['vmd_base_2022']*(1+x['taxa'])**(y-2022)) if y<=2026 else x['projeto_2027']*(1+x['taxa'])**(y-2027) for x in rr)
     setcell(c+str(annualrow),vals[y]*365,f'{c}{totalrow}*365')
    ad=cells.get('AD'+str(annualrow))
    if ad is not None and ad.find(Q('f')) is not None:setcell('AD'+str(annualrow),sum(vals.values())*365,f'F{annualrow}+SUM(K{annualrow}:AC{annualrow})')
   # Rebuild summary arrays as scalar references, preserving exact four vehicle classes.
   for j in range(4):setcell('D'+str(sr+j),2022 if j==0 else 2027)
   setcell('C'+str(sr+1),'Normal (Base)');setcell('C'+str(sr+2),'Diferença Projeto − Base')
   sumvals=[sum(x['vmd_base_2022'] for x in rr),btot,ptot-btot,ptot]
   for j,(c,x) in enumerate(zip('EFGH',rr)):
    r=x['linha']; setcell(c+str(sr),x['vmd_base_2022'],f'D{r}');setcell(c+str(sr+1),x['base_2027'],f'G{r}');setcell(c+str(sr+3),x['projeto_2027'],f'I{r}');setcell(c+str(sr+2),x['diferenca_projeto_base_2027'],f'{c}{sr+3}-{c}{sr+1}')
   for j,val in enumerate(sumvals):
    r=sr+j;setcell('I'+str(r),val,f'SUM(E{r}:H{r})')
    if j!=2:
     truck=sum((x['vmd_base_2022'] if j==0 else x['base_2027'] if j==1 else x['projeto_2027']) for x in rr[2:]);setcell('J'+str(r),truck/val if val else 0,f'IFERROR(SUM(G{r}:H{r})/I{r},0)')
  setcell('B144','DIFERENÇA PROJETO − BASE EM 2027 (APÓS OBRA)')
  for j,c in enumerate('EFGHI'):
   val=sum(sum(x['diferenca_projeto_base_2027'] for x in rr) if j==4 else rr[j]['diferenca_projeto_base_2027'] for _,_,_,rr in blocks)
   setcell(c+'144',val,'SUM('+','.join(c+str(sr+2) for _,sr,_,_ in blocks)+')')
  # Pomerode's original aggregate of annual traffic must be refreshed too.
  if code=='SC-110':
   vals=[float(cells['AD'+str(h+6)].findtext(Q('v'))) for h,_,_,_ in blocks if cells.get('AD'+str(h+6)) is not None and cells['AD'+str(h+6)].findtext(Q('v')) is not None]
   setcell('AD60',sum(vals),'SUM(AD26:AD58)')
  # Ensure any remaining shared-formula members have an anchor after replacements.
  anchors={f.get('si') for f in root.iter(Q('f')) if f.get('t')=='shared' and f.text}
  if any(f.get('si') not in anchors for f in root.iter(Q('f')) if f.get('t')=='shared'):raise ValueError('Fórmula compartilhada órfã; exportação bloqueada.')
  wb=xml(bz.read('xl/workbook.xml')); cp=wb.find(Q('calcPr'));cp.set('fullCalcOnLoad','1');cp.set('forceFullCalc','1');cp.set('calcMode','auto')
  out=BytesIO()
  with ZipFile(out,'w',ZIP_DEFLATED) as w:
   for item in bz.infolist():w.writestr(item,dump(root) if item.filename==path else dump(wb) if item.filename=='xl/workbook.xml' else bz.read(item.filename))
 result=out.getvalue(); new=xlsx_read(result)[SHEET]
 for h,sr,active,rr in blocks:
  for j,x in enumerate(rr):
   r=x['linha'];c='EFGH'[j]
   for a,v in [(f'D{r}',x['vmd_base_2022']),(f'K{r}',x['normal_original_2024']*(1+x['taxa']) if mode=='shared2024' else x['vmd_base_2022']*(1+x['taxa'])**3),(f'L{r}',x['base_2026']),(f'G{r}',x['base_2027']),(f'I{r}',x['projeto_2027']),(f'M{r}',x['projeto_2027']),(c+str(sr+2),x['diferenca_projeto_base_2027'])]:
    if not close(new.get(a,0),v):raise ValueError('Falha de conferência de tráfego: '+a)
 with ZipFile(BytesIO(budget_copy)) as bz,ZipFile(BytesIO(result)) as rz:
  if any(bz.read(n)!=rz.read(n) for n in bz.namelist() if n not in (path,'xl/workbook.xml')):raise ValueError('Parte protegida alterada.')
 audit={'versao':'1.5.0' if mode in SHARED_MODES else VERSION,'status':'TRAFEGO_PRELIMINAR_PARA_CONFERENCIA','projeto':p['project'],'contrato':budget_audit['contrato'],'sha_original':sha(original),'sha_orcamento':sha(budget_copy),'sha_exportado':sha(result),'metodo':mode,'descricao_metodo':MODES[mode],'ano_base':2022,'conclusao':2026,'efeitos':2027,'horizonte':2043,'confirmacoes':approval,'detalhes':detail,'alteracoes':edits,'orcamento':budget_audit,'limites':'A série anual da aba representa Projeto; Base e Projeto completos no CSV. G:J são referência de 2027, não anos adicionais. A diferença Projeto–Base não necessariamente equivale ao tráfego atraído original. Não altera MDB, cronograma ou Quadro Lógico. Validar hipótese com fiscal e recálculo no Excel.'}
 return result,audit,detail,series
