"""Retificação estritamente limitada ao orçamento dos dois layouts piloto.
Não altera os arquivos originais. Mantém estilos, fórmulas compartilhadas e outras abas.
"""
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from decimal import Decimal, ROUND_HALF_UP
from copy import deepcopy
from lxml import etree as E
import re, json, csv, posixpath
from core import norm, sha, reconcile, xlsx_read, canonical
from budget_mapping import MappingRequired, mapped_rows
S='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
Q=lambda n:f'{{{S}}}{n}'
def D(v):return Decimal(str(v))
def cents(v):return D(v).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
def xml(b):return E.fromstring(b,E.XMLParser(resolve_entities=False,no_network=True))
def dump(r):return E.tostring(r,encoding='UTF-8',xml_declaration=True,standalone=True)
def get_workbook(data,p,uploads):
 b=uploads['workbook'][1] if 'workbook' in uploads else ZipFile(BytesIO(data)).read(p['workbook'])
 if sha(b)!=p['hashes']['workbook']:raise ValueError('Planilha diferente da identificada no diagnóstico.')
 return b

def prepare_budget(p,m,code,supervision=None,conciliation=None):
 if conciliation is None and len({canonical(r['grupo']) for r in p['budget']})!=len(p['budget']):raise MappingRequired('Nomes originais duplicados: identifique os destinos por célula.')
 rows,missing=(mapped_rows(p,m,conciliation),[]) if conciliation is not None else reconcile(p,m)
 if missing:raise MappingRequired('Grupo original sem medição: mapeamento manual necessário.')
 if len({r['codigo'] for r in rows})!=len(rows):raise ValueError('Códigos duplicados.')
 if len({r['celula'] for r in rows if r['original'] is not None})!=sum(r['original'] is not None for r in rows):raise ValueError('Destinos duplicados.')
 extras=[r for r in rows if r['original'] is None]
 if extras and not(code=='SC-110' and len(extras)==1 and extras[0]['codigo']=='8' and norm(extras[0]['grupo'])=='servicos diversos'):raise MappingRequired('Grupo novo fora do layout validado.')
 if sum(cents(r['acumulado']) for r in rows)!=cents(m['total']):raise ValueError('Valores não conciliam com SICOP.')
 new=[]
 for r in rows:
  factor=D(r['fator'] if r['fator'] is not None else 1)
  new.append({**r,'destino':'C15' if r['original'] is None else r['celula'],'fator_aplicado':float(factor),'financeiro':float(cents(r['acumulado'])*factor)})
 # Round length to remove Excel binary representation noise; preserve original formula/cell in workbook.
 length=D(round(p['length'],9)); sup=cents(p['supervision_original'] if supervision is None else supervision)
 if sup<0:raise ValueError('Supervisão negativa.')
 sf=D(p['supervision_factor']); obra=sum(D(r['financeiro']) for r in new); supfin=sup*sf
 result={'extensao_original_km':float(length),'extensao_sicop_km':m['length'],'obra_medida':float(cents(m['total'])),'obra_financeiro':float(obra),'obra_financeiro_km':float(obra/length),'obra_economico':float(obra*D('.8')),'obra_economico_km':float(obra*D('.8')/length),'supervisao_entrada':float(sup),'supervisao_fator':float(sf),'supervisao_financeiro':float(supfin),'global_financeiro':float(obra+supfin),'global_financeiro_km':float((obra+supfin)/length),'global_economico':float((obra+supfin)*D('.8')),'global_economico_km':float((obra+supfin)*D('.8')/length),'supervisao_provisoria':supervision is None}
 return new,result

def export_budget(original,p,m,code,supervision=None,approval=None):
 if not approval or not all(approval.get(k) for k in ['escopo','referencia_monetaria','mapeamento','exportacao']):raise ValueError('Confirmações obrigatórias não preenchidas.')
 if supervision is not None and not str(approval.get('fonte_supervisao','')).strip():raise ValueError('Informe a fonte da supervisão.')
 if sha(original)!=p['hashes']['workbook']:raise ValueError('Hash da planilha não confere.')
 rows,result=prepare_budget(p,m,code,supervision,approval.get('conciliacao'))
 with ZipFile(BytesIO(original)) as z:
  wb=xml(z.read('xl/workbook.xml')); rel=xml(z.read('xl/_rels/workbook.xml.rels')); ct=xml(z.read('[Content_Types].xml'))
  sheet=next(s for s in wb.find(Q('sheets')) if norm(s.get('name'))=='orcamento')
  target=next(r.get('Target') for r in rel if r.get('Id')==sheet.get(f'{{{R}}}id'))
  path=target.lstrip('/') if target.startswith('/') else posixpath.normpath(posixpath.join('xl',target))
  root=xml(z.read(path)); sd=root.find(Q('sheetData'))
  def cells():return {c.get('r'):c for row in sd for c in row if c.tag==Q('c')}
  def row(n):return next(r for r in sd if r.get('r')==str(n))
  def cell(a):return cells()[a]
  def setnum(a,v,formula=False):
   c=cell(a); f=c.find(Q('f'))
   if (f is not None)!=formula:raise ValueError(f'Layout incompatível: {a} (fórmula/valor).')
   if c.get('t') not in (None,'n'):raise ValueError(f'Tipo incompatível em {a}.')
   node=c.find(Q('v'))
   if node is None:node=E.SubElement(c,Q('v'))
   node.text=str(v)
  def setformula(a,f):
   c=cell(a); n=c.find(Q('f'))
   if n is None: n=E.Element(Q('f'));c.insert(0,n)
   n.attrib.clear();n.text=f
  extra=any(r['original'] is None for r in rows)
  if extra:
   # The exact pilot layout has a blank row 16 before supervision (row 17).
   r14,r15,r16=row(14),row(15),row(16)
   if any(c.find(Q('v')) is not None or c.find(Q('f')) is not None or c.find(Q('is')) is not None for c in r16):raise ValueError('Linha 16 não está vazia; não é seguro inserir novo grupo.')
   for c in 'CDFG':
    if cell(c+'15').findtext(Q('f'))!=f'SUM({c}6:{c}14)':raise ValueError('Fórmula original de total diferente do layout piloto.')
   # Avoid changing a workbook with unexpected references to the old total.
   for sn in z.namelist():
    if re.fullmatch(r'xl/worksheets/sheet\d+\.xml',sn) and sn!=path:
     if any('orçamento' in (f.text or '').lower() or 'orcamento' in (f.text or '').lower() for f in xml(z.read(sn)).iter(Q('f'))):raise ValueError('Outra aba referencia Orçamento; revisão manual necessária.')
   refs=[c.get('r') for c in cells().values() if c.find(Q('f')) is not None and re.search(r'\$?[A-Z]+\$?15\b',c.findtext(Q('f')) or '')]
   if set(refs)!={'C26','D26'}:raise ValueError('Referências à linha de total diferentes do layout piloto.')
   def moved(src,n):
    dst=deepcopy(src);dst.set('r',str(n))
    for c in dst:
     if c.tag==Q('c'):c.set('r',re.sub(r'\d+$',str(n),c.get('r')))
    return dst
   group=moved(r14,15); total=moved(r15,16)
   sd.replace(r15,group);sd.replace(r16,total)
   c=cell('B15');c.set('t','inlineStr');c.clear(keep_tail=True);c.set('r','B15');c.set('s',r14.find(f'{Q("c")}[@r="B14"]').get('s'));c.set('t','inlineStr');E.SubElement(E.SubElement(c,Q('is')),Q('t')).text='Serviços Diversos'
   for a,f in {'D15':'C15/$H$1','F15':'C15*E15','G15':'F15/$H$1'}.items():setformula(a,f)
   setnum('E15',1)
   for col in 'CDFG':setformula(col+'16',f'SUM({col}6:{col}15)')
   setformula('C26','F16');setformula('D26','G16')
  totalrow=20 if code=='B2_SC-283' else (16 if code=='SC-110' and extra else (15 if code=='SC-110' else 19))
  suprow=27 if code=='B2_SC-283' else (22 if code=='SC-110' else 26)
  if 'budget_layout' in p:
   totalrow=p['budget_layout']['total'];suprow=p['budget_layout']['sup']
  length=D(result['extensao_original_km']); factors={r['destino']:D(r['fator_aplicado']) for r in rows}
  values={r['destino']:cents(r['acumulado']) for r in rows}
  totals={c:Decimal(0) for c in 'CDFG'}
  for a,val in values.items():
   n=a[1:]; fin=val*factors[a]
   for col,v in [('C',val),('D',val/length),('F',fin),('G',fin/length)]:
    setnum(col+n,v,col!='C');totals[col]+=v
  for col,v in totals.items():setnum(col+str(totalrow),v,True)
  sup=D(result['supervisao_entrada']);sf=D(result['supervisao_fator']);supfin=sup*sf
  if supervision is not None:setnum('C'+str(suprow),sup)
  for col,v in [('C',sup),('D',sup/length),('F',supfin),('G',supfin/length)]:
   if col!='C':setnum(col+str(suprow),v,True)
   setnum(col+str(suprow+1),v,True)
  summary=[31,33,35,38,40,42] if code=='B2_SC-283' else ([26,28,30,33,35,37] if code=='SC-110' else [30,32,34,37,39,41])
  if 'budget_layout' in p:summary=p['budget_layout']['summary']
  obra=totals['F'];glob=obra+supfin
  for r,v in zip(summary,[obra,supfin,glob,obra*D('.8'),supfin*D('.8'),glob*D('.8')]):
   for col,amount in [('C',v),('D',v/length)]:
    f=cell(col+str(r)).findtext(Q('f')) or ''
    if r in summary[3:] and '80%' not in f:raise ValueError('Fator econômico original não corresponde a 80%.')
    setnum(col+str(r),amount,True)
  # Force Excel to rebuild calculation chain and recalculate all sheets on opening.
  cp=wb.find(Q('calcPr'))
  if cp is None:raise ValueError('Configuração de cálculo original ausente.')
  cp.set('fullCalcOnLoad','1');cp.set('forceFullCalc','1');cp.set('calcMode','auto')
  removed=set()
  for r in list(rel):
   if r.get('Type','').endswith('/calcChain'):
    t=r.get('Target');removed.add(t.lstrip('/') if t.startswith('/') else posixpath.normpath(posixpath.join('xl',t)));rel.remove(r)
  for r in list(ct):
   if r.get('PartName','').lstrip('/') in removed:ct.remove(r)
  replacements={path:dump(root),'xl/workbook.xml':dump(wb),'xl/_rels/workbook.xml.rels':dump(rel),'[Content_Types].xml':dump(ct)}
  out=BytesIO()
  with ZipFile(out,'w',ZIP_DEFLATED) as w:
   for item in z.infolist():
    if item.filename not in removed:w.writestr(item,replacements.get(item.filename,z.read(item.filename)))
 b=out.getvalue(); parsed=xlsx_read(b)['orcamento']
 if cents(parsed['C'+str(totalrow)])!=cents(m['total']):raise ValueError('Falha na verificação do total exportado.')
 for a,v in [('C'+str(summary[2]),result['global_financeiro']),('D'+str(summary[-1]),result['global_economico_km'])]:
  if cents(parsed[a])!=cents(v):raise ValueError('Falha na verificação do custo exportado: '+a)
 audit={'versao':'1.7.6' if approval.get('conciliacao') is not None else '1.2.0','status':'ORCAMENTO_PRELIMINAR' if supervision is None or not m['final'] or 'comprovação documental pendente' in str(approval.get('fonte_supervisao','')) else 'ORCAMENTO_RETIFICADO_PARA_CONFERENCIA','projeto':p['project'],'contrato':m['contract'],'medicao':m['measurement'],'data_medicao':m['date'],'medicao_final_indicada':m['final'],'obra_finalizada_indicada':m.get('obra_finalizada',False),'execucao_fisica_pct':m.get('execucao_fisica_pct'),'execucao_financeira_pct':m.get('execucao_financeira_pct'),'observacao_medicao':m.get('observacao',''),'sha_original':sha(original),'sha_exportado':sha(b),'sha_medicao':m['sha256'],'confirmacoes':approval,'grupos':rows,'resultado':result,'limites':'Somente orçamento. Tráfego, cronograma, MDB e Quadro Lógico não alterados. Abrir no Excel e conferir recálculo.'}
 if approval.get('conciliacao') is not None:
  audit['conciliacao']={'configuracao':approval['conciliacao'],'medicao_original':m['rows'],'estimativa_rateio':any(r['method']=='proportional' for r in approval['conciliacao']['sources'].values()),'criterio':'Valores em centavos; fatores originais por célula; nenhuma duplicação.'}
  audit['status']='ORCAMENTO_PRELIMINAR'
 return b,audit
