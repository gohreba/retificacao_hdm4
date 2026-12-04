"""HDM-4 exported XLS reports, strict semantic block parsing and paired comparison.
Does not infer traffic or viability from unit costs, does not overwrite reports.
"""
import csv, io, json, re, math, hashlib, unicodedata, zipfile
from collections import defaultdict
from sc156 import pairs
KINDS={'agency':'Road Agency and User Cost Streams (Undiscounted)', 'comparison':'Comparison of Cost Streams (Undiscounted)', 'speed':'MT Vehicle Operating Speed Averages', 'ruc':'MT RUC Summary per veh-km by Vehicle'}
CLASSES={'VL','ON','VC1','VC2'}
SENSITIVITY={'no sensitivity analysis conducted','base sensitivity scenario'}
AGENCY=('capital','recurrent','special','rac','voc','time','nmt','accidents','ruc','social','transport')
COMP=('capital','recurrent','special','voc_normal','time_normal','nmt_normal','voc_generated','time_generated','nmt_generated','accidents','social','net')

def norm(v):return ''.join(c for c in unicodedata.normalize('NFD',str(v).strip().lower()) if not unicodedata.combining(c))
def need(ok,message):
 if not ok:raise ValueError(message)
def number(v):
 if isinstance(v,str):v=v.strip().replace(',','.')
 x=float(v);need(math.isfinite(x),'Valor não finito.');return x

def year(v):
 try:
  x=number(v);return int(x) if x==int(x) and 1900<=x<=2200 else None
 except (ValueError,TypeError):return None

def find_value(grid,label):
 for r in grid:
  for i,v in enumerate(r[:-1]):
   if norm(v)==norm(label) and str(r[i+1]).strip():return str(r[i+1]).strip()
 return ''

def scenario_value(block):
 # Crystal Reports may put the value directly below the empty adjacent cell.
 values=[]
 for j,row in enumerate(block):
  for i,v in enumerate(row):
   if norm(v)!='sensitivity:':continue
   same=str(row[i+1]).strip() if i+1<len(row) else ''
   below=''
   if not same and j+1<len(block) and i+1<len(block[j+1]):
    nxt=block[j+1]
    if all(not str(x).strip() for c,x in enumerate(nxt) if c!=i+1):
     below=str(nxt[i+1]).strip()
   values.append(norm(same or below))
 need(len(values)==1,'Campo Sensitivity ausente ou duplicado no bloco.')
 return values[0]

def description_key(s):
 # Specific export encoding difference: Windows-1252 en dash 0x96 in BIFF8.
 # Do not normalize section IDs, lengths, words, accents or other punctuation.
 return s.replace('\x96','–')

def descriptions_match(a,b):
 return a.keys()==b.keys() and all(description_key(a[k])==description_key(b[k]) for k in a)

def parse_grid(grid,kind):
 need(kind in KINDS,'Relatório desconhecido.')
 need(any(norm(KINDS[kind])==norm(v) for r in grid[:15] for v in r),'Título incompatível com '+KINDS[kind])
 study=find_value(grid[:16],'Study Name:');date=find_value(grid[:16],'Run Date:')
 if not date:
  date=next((str(v).strip() for r in grid[:16] for v in r if re.fullmatch(r'\d{2}[-/]\d{2}[-/]\d{4}',str(v).strip())), '')
 need(study and date,'Nome ou data da simulação não identificado.')
 if kind in ('agency','comparison'):need(any(norm(v)=='real (millions)' for r in grid[:16] for v in r),'Unidade monetária diferente de Real (millions).')
 if kind=='ruc':need(any(norm(v)=='real' for r in grid[:16] for v in r),'Unidade RUC não reconhecida.')
 starts=[i for i,r in enumerate(grid) if norm(r[0])=='section:'];need(starts,'Nenhuma seção identificada.')
 records=[];lengths={};descriptions={};blocks=set();keys=set();sensitivity=set()
 for j,start in enumerate(starts):
  block=grid[start:starts[j+1] if j+1<len(starts) else len(grid)]
  sec=find_value(block,'Sect ID:');alt=find_value(block,'Alternative:').upper();length=find_value(block,'Length:');desc=find_value(block,'Section:')
  need(sec and alt in ('BASE','PROJETO') and desc,'Seção/alternativa incompatível.')
  scenario=scenario_value(block);need(scenario in SENSITIVITY,'Cenário de sensibilidade não suportado: '+(scenario or 'ausente')+'. Exporte somente o cenário de referência.');sensitivity.add(scenario)
  need(len(sensitivity)==1,'Cenários de sensibilidade misturados no relatório.')
  need((sec,alt) not in blocks,'Bloco duplicado: '+sec+'/'+alt);blocks.add((sec,alt))
  km=number(length.lower().replace('km','').strip());need(km>0,'Extensão inválida.')
  need(sec not in lengths or abs(lengths[sec]-km)<1e-8,f'Extensão divergente por seção: {sec}/{alt}; anterior={lengths.get(sec)!r}, atual={km!r} km.');need(sec not in descriptions or description_key(descriptions[sec])==description_key(desc),f'Descrição divergente por seção: {sec}/{alt}; anterior={descriptions.get(sec)!r}, atual={desc!r}. Confira o XLS sem editar as descrições.');lengths[sec]=km;descriptions[sec]=desc
  if kind in ('speed','ruc'):
   head=next((r for r in block if CLASSES<=set(str(v).strip().upper() for v in r)),None);need(head is not None,'Cabeçalho veicular ausente.')
   cols={str(v).strip().upper():i for i,v in enumerate(head) if str(v).strip().upper() in CLASSES};need(len(cols)==4,'Categorias inválidas.')
  else:
   labels=' '.join(norm(v) for r in block[:25] for v in r)
   expected=['capital','recurrent','special','mt vehicle','mt travel','total'] if kind=='agency' else ['capital','recurrent','special','mt voc','mt time','generated','benefits']
   need(all(x in labels for x in expected),'Cabeçalhos de custos incompatíveis.')
  for i,r in enumerate(block):
   y=year(r[0]);
   if y is None:continue
   if kind in ('agency','comparison'):
    names=AGENCY if kind=='agency' else COMP;need(len(r)>len(names),'Linha de custos incompleta.')
    rr={n:number(r[k+1])*1e6 for k,n in enumerate(names)}
    if kind=='agency':
     need(abs(rr['capital']+rr['recurrent']+rr['special']-rr['rac'])<2 and abs(sum(rr[n] for n in ('voc','time','nmt','accidents'))-rr['ruc'])<2 and abs(rr['rac']+rr['ruc']+rr['social']-rr['transport'])<2,'Custos anuais não conciliam.')
    else:
     need(abs(-sum(rr[n] for n in COMP[:3])+sum(rr[n] for n in COMP[3:-1])-rr['net'])<2,'Benefício líquido não concilia.')
    key=(sec,alt,y);need(key not in keys,'Registro anual duplicado.');keys.add(key);records.append({'secao':sec,'alternativa':alt,'ano':y,**rr})
   else:
    for cls,c in cols.items():
     rr={'velocidade':number(r[c])} if kind=='speed' else {'voc_unit':number(r[c]),'tempo_unit':number(block[i+1][c]),'ruc_unit':number(block[i+2][c])}
     if kind=='ruc':need(year(block[i+1][0]) is None and year(block[i+2][0]) is None and abs(rr['voc_unit']+rr['tempo_unit']-rr['ruc_unit'])<.0001,'Três linhas de RUC incompatíveis.')
     key=(sec,alt,y,cls);need(key not in keys,'Registro veicular duplicado.');keys.add(key);records.append({'secao':sec,'alternativa':alt,'ano':y,'classe':cls,**rr})
 need(records,'Relatório sem linhas anuais.')
 years=sorted({r['ano'] for r in records});need(years==list(range(years[0],years[-1]+1)),'Horizonte descontínuo.')
 alts={'PROJETO'} if kind=='comparison' else {'BASE','PROJETO'}
 expected={(s,a,y) for s,a in pairs(study,lengths,kind) for y in years}
 if kind in ('speed','ruc'):expected={(*k,c) for k in expected for c in CLASSES}
 need(keys==expected,'Relatório incompleto ou com alternativas inesperadas.')
 return {'kind':kind,'sensitivity':next(iter(sensitivity)),'study':study,'date':date,'lengths':lengths,'descriptions':descriptions,'years':years,'records':records,'discount':find_value(grid[:16],'Discount rate:')}

def parse_xls(data,kind):
 import xlrd
 need(len(data)<=25_000_000,'Relatório excede 25 MB.')
 wb=xlrd.open_workbook(file_contents=data,on_demand=True)
 try:
  need(wb.nsheets==1,'Esperada uma aba de relatório HDM-4.')
  sh=wb.sheet_by_index(0);need(sh.nrows<=200000 and sh.ncols<=100,'Dimensões inesperadas.')
  return {**parse_grid([sh.row_values(i) for i in range(sh.nrows)],kind),'sha256':hashlib.sha256(data).hexdigest()}
 finally:wb.release_resources()

def capital_schedule(c):
 """Observed positive capital in the project alternative, not an inferred works trigger."""
 rows=[]
 for sec in c['sections']:
  row={'secao':sec}
  for v in ('original','retificado'):
   active=sorted(r['ano'] for r in c['annual'] if r['versao']==v and r['secao']==sec and r['capital_projeto']>0.01)
   row[v+'_inicio']=active[0] if active else None
   row[v+'_fim']=active[-1] if active else None
   row[v+'_anos']=len(active)
  rows.append(row)
 return rows

def compare(original,retified,discount=12,allow_old_suffix=False):
 need(0<=discount<=100,'Taxa inválida.')
 for batch in (original,retified):
  need(set(batch)==set(KINDS),'Carregue os quatro tipos de relatório.')
  ref=batch['agency']
  for k,r in batch.items():
   need(norm(ref['study'])==norm(r['study']) and ref['date']==r['date'] and ref['years']==r['years'] and ref['lengths']==r['lengths'] and descriptions_match(ref['descriptions'],r['descriptions']) and ref['sensitivity']==r['sensitivity'],'Relatórios do lote não pertencem à mesma simulação: '+k)
 ref=original['agency'];new=retified['agency'];same=norm(ref['study'])==norm(new['study']);alias=allow_old_suffix and norm(ref['study']).endswith(' old') and norm(ref['study'])[:-4].rstrip()==norm(new['study']);need(same or alias,'Nomes de estudo diferentes; use relatórios do mesmo projeto/variante.');need(ref['years']==new['years'] and ref['lengths']==new['lengths'] and descriptions_match(ref['descriptions'],new['descriptions']),'Horizontes/seções/extensões diferentes; comparação bloqueada.')
 need(ref['sensitivity']==new['sensitivity'],'Cenários de sensibilidade diferentes entre original e retificado.')
 years=ref['years']; out={}; matched={}
 for kind in KINDS:
  def key(r):return (r['secao'],r['alternativa'],r['ano'],r.get('classe',''))
  a={key(r):r for r in original[kind]['records']};b={key(r):r for r in retified[kind]['records']};need(set(a)==set(b),'Chaves divergentes: '+kind)
  vals=[]
  for k,x in a.items():
   for metric,v in x.items():
    if metric not in ('secao','alternativa','ano','classe'):
     w=b[k][metric];vals.append(dict(secao=k[0],alternativa=k[1],ano=k[2],classe=k[3],indicador=metric,original=v,retificado=w,delta=w-v,variacao_pct=(w/v-1)*100 if v else None))
  matched[kind]=vals
 annual=[];bysec=[];metrics=['capital','voc_savings','time_savings','maintenance_savings','net','vpl_estimado']
 def sumrows(rows,n):return sum(r[n] for r in rows)
 for label,batch in [('original',original),('retificado',retified)]:
  agency=batch['agency']['records'];comp=batch['comparison']['records'];
  for y in years:
   for sec in ref['lengths']:
    aa=[r for r in agency if r['ano']==y and r['secao']==sec];base=next((r for r in aa if r['alternativa']=='BASE'),None);proj=next(r for r in aa if r['alternativa']=='PROJETO');c=next(r for r in comp if r['ano']==y and r['secao']==sec)
    annual.append({'versao':label,'ano':y,'secao':sec,'capital':c['capital'],'voc_savings':c['voc_normal']+c['voc_generated'],'time_savings':c['time_normal']+c['time_generated'],'maintenance_savings':-c['recurrent']-c['special'],'outros_beneficios':c['nmt_normal']+c['nmt_generated']+c['accidents']+c['social'],'net':c['net'],'vpl_estimado':c['net']/(1+discount/100)**(y-years[0]),'voc_base':base['voc'] if base is not None else 0.0,'voc_projeto':proj['voc'],'tempo_base':base['time'] if base is not None else 0.0,'tempo_projeto':proj['time'],'capital_projeto':proj['capital']})
 for sec in ['TOTAL',*ref['lengths']]:
  for metric in [*metrics,'outros_beneficios','voc_base','voc_projeto','tempo_base','tempo_projeto','capital_projeto']:
   a,b=[sumrows([r for r in annual if r['versao']==v and (sec=='TOTAL' or sec==r['secao'])],metric) for v in ('original','retificado')];bysec.append({'secao':sec,'indicador':metric,'original':a,'retificado':b,'delta':b-a})
 summary={r['indicador']:r for r in bysec if r['secao']=='TOTAL'}
 flags=[]
 if len(pairs(ref['study'],ref['lengths']))!=2*len(ref['lengths']):flags.append('SC-156: seções novas exclusivas do PROJETO; BASE ausente nos registros detalhados. Zero apenas como contribuição contábil à soma de VOC/tempo da BASE, sem criar registros físicos.')
 if any(r['descriptions']!=ref['descriptions'] for batch in (original,retified) for r in batch.values()):flags.append('Descrições equivalentes após normalização específica do travessão 0x96/Unicode; IDs, extensões e chaves anuais conferidos.')
 from datetime import datetime
 try:
  dates=[datetime.strptime(d.replace('/','-'),'%d-%m-%Y') for d in (ref['date'],new['date'])]
  if dates[1]<dates[0]:flags.append('Data do lote retificado anterior ao original: verifique se os lotes foram trocados.')
 except ValueError:flags.append('Formato da data não reconhecido para verificar ordem cronológica.')
 for label,batch in [('original',original),('retificado',retified)]:
  rate=batch['comparison'].get('discount','')
  if rate:
   try:
    if abs(number(rate.replace('%','').strip())-discount)>1e-8:flags.append('Taxa de desconto escolhida difere da indicada no relatório '+label+'.')
   except ValueError:flags.append('Taxa de desconto não reconhecida no relatório '+label+'.')
 if summary['net']['original']>=0>summary['net']['retificado']:flags.append('Benefício líquido acumulado passou de não negativo para negativo.')
 if summary['voc_savings']['original']>=0>summary['voc_savings']['retificado']:flags.append('Economia acumulada de VOC mudou de sinal; investigar demanda/composição e comparabilidade das alternativas.')
 if summary['vpl_estimado']['retificado']<0:flags.append('VPL estimado negativo; conferir relatório descontado oficial.')
 schedule=capital_schedule({'sections':ref['lengths'],'annual':annual})
 ends={r['retificado_fim'] for r in schedule if r['retificado_fim'] is not None}
 if len(ends)>1:flags.append('O último ano com investimento de capital difere entre seções do estudo retificado. Confira o cronograma por seção (não implica erro em todos os estudos).')
 if all(original[k].get('sha256')==retified[k].get('sha256') and original[k].get('sha256') for k in KINDS):flags.append('Os quatro arquivos dos lotes são idênticos.')
 if alias:flags.append('Sufixo terminal old no lote original aceito por confirmação explícita; demais metadados conferidos.')
 if all(math.isclose(r['original'],r['retificado'],rel_tol=1e-10,abs_tol=1e-8) for rr in matched.values() for r in rr):flags.append('Todos os resultados numéricos são idênticos na tolerância; confira a independência das execuções.')
 return {'study':new['study'],'study_names':{'original':ref['study'],'retificado':new['study']},'sensitivity':ref['sensitivity'],'versao_comparador':'1.7.8.1','dates':[ref['date'],new['date']],'years':years,'sections':ref['lengths'],'discount':discount,'annual':annual,'summary':bysec,'matched':matched,'flags':flags,'sources':{v:{k:{'sha256':r.get('sha256'),'date':r['date'],'arquivo':r.get('filename'),'discount_report':r['discount'],'sensitivity':r['sensitivity'],'descriptions':r['descriptions']} for k,r in batch.items()} for v,batch in [('original',original),('retificado',retified)]}}

def csv_bytes(rows):
 f=io.StringIO();w=csv.DictWriter(f,fieldnames=list(rows[0]),delimiter=';');w.writeheader();w.writerows(rows);return f.getvalue().encode('utf-8-sig')
def export_comparison(c):
 from comparison_audit import comparison_id
 c={**c,'id_comparacao':comparison_id(c)}
 out=io.BytesIO()
 with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
  def put(name,data):
   info=zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED;z.writestr(info,data)
  put('resumo.csv',csv_bytes(c['summary']));put('fluxos_anuais.csv',csv_bytes(c['annual']))
  for kind,r in c['matched'].items():put(kind+'_comparativo.csv',csv_bytes(r))
  put('auditoria_resultados.json',json.dumps({k:v for k,v in c.items() if k not in ('annual','matched','summary')},ensure_ascii=False,indent=2))
  put('LEIA-ME.txt','Valores monetários agregados em R$ (não milhões); RUC unitário em R$/veículo-km. VPL estimado a partir de fluxos não descontados com primeiro ano como t=0. Não equivale ao relatório oficial. Velocidades por classe, sem média ponderada presumida. Não infere VMD, IRI, TIR ou emissões ausentes. Não é aprovação econômica.')
 return out.getvalue()

def show_results(st,scope='standalone',code=None):
 from dashboard import show_dashboard
 show_dashboard(st,scope,code)
