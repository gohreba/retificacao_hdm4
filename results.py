"""HDM-4 exported XLS reports, strict semantic block parsing and paired comparison.
Does not infer traffic or viability from unit costs, does not overwrite reports.
"""
import csv, io, json, re, math, hashlib, unicodedata, zipfile
from collections import defaultdict
KINDS={'agency':'Road Agency and User Cost Streams (Undiscounted)', 'comparison':'Comparison of Cost Streams (Undiscounted)', 'speed':'MT Vehicle Operating Speed Averages', 'ruc':'MT RUC Summary per veh-km by Vehicle'}
CLASSES={'VL','ON','VC1','VC2'}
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
 records=[];lengths={};descriptions={};blocks=set();keys=set()
 for j,start in enumerate(starts):
  block=grid[start:starts[j+1] if j+1<len(starts) else len(grid)]
  sec=find_value(block,'Sect ID:');alt=find_value(block,'Alternative:').upper();length=find_value(block,'Length:');desc=find_value(block,'Section:')
  need(sec and alt in ('BASE','PROJETO') and desc,'Seção/alternativa incompatível.')
  need(norm(find_value(block,'Sensitivity:'))=='no sensitivity analysis conducted','Relatório de sensibilidade não suportado.')
  need((sec,alt) not in blocks,'Bloco duplicado: '+sec+'/'+alt);blocks.add((sec,alt))
  km=number(length.lower().replace('km','').strip());need(km>0,'Extensão inválida.')
  need(sec not in lengths or abs(lengths[sec]-km)<1e-8,'Extensão divergente por seção.');lengths[sec]=km;descriptions[sec]=desc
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
 expected={(s,a,y) for s in lengths for a in alts for y in years}
 if kind in ('speed','ruc'):expected={(*k,c) for k in expected for c in CLASSES}
 need(keys==expected,'Relatório incompleto ou com alternativas inesperadas.')
 return {'kind':kind,'study':study,'date':date,'lengths':lengths,'descriptions':descriptions,'years':years,'records':records,'discount':find_value(grid[:16],'Discount rate:')}

def parse_xls(data,kind):
 import xlrd
 need(len(data)<=25_000_000,'Relatório excede 25 MB.')
 wb=xlrd.open_workbook(file_contents=data,on_demand=True)
 try:
  need(wb.nsheets==1,'Esperada uma aba de relatório HDM-4.')
  sh=wb.sheet_by_index(0);need(sh.nrows<=200000 and sh.ncols<=100,'Dimensões inesperadas.')
  return {**parse_grid([sh.row_values(i) for i in range(sh.nrows)],kind),'sha256':hashlib.sha256(data).hexdigest()}
 finally:wb.release_resources()

def compare(original,retified,discount=12):
 need(0<=discount<=100,'Taxa inválida.')
 for batch in (original,retified):
  need(set(batch)==set(KINDS),'Carregue os quatro tipos de relatório.')
  ref=batch['agency']
  for k,r in batch.items():
   need(norm(ref['study'])==norm(r['study']) and ref['date']==r['date'] and ref['years']==r['years'] and ref['lengths']==r['lengths'] and ref['descriptions']==r['descriptions'],'Relatórios do lote não pertencem à mesma simulação: '+k)
 ref=original['agency'];new=retified['agency'];need(ref['years']==new['years'] and ref['lengths']==new['lengths'] and ref['descriptions']==new['descriptions'],'Horizontes/seções/extensões diferentes; comparação bloqueada.')
 need(norm(ref['study'])==norm(new['study']),'Nomes de estudo diferentes; use relatórios do mesmo projeto/variante.')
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
    aa=[r for r in agency if r['ano']==y and r['secao']==sec];base=next(r for r in aa if r['alternativa']=='BASE');proj=next(r for r in aa if r['alternativa']=='PROJETO');c=next(r for r in comp if r['ano']==y and r['secao']==sec)
    annual.append({'versao':label,'ano':y,'secao':sec,'capital':c['capital'],'voc_savings':c['voc_normal']+c['voc_generated'],'time_savings':c['time_normal']+c['time_generated'],'maintenance_savings':-c['recurrent']-c['special'],'outros_beneficios':c['nmt_normal']+c['nmt_generated']+c['accidents']+c['social'],'net':c['net'],'vpl_estimado':c['net']/(1+discount/100)**(y-years[0]),'voc_base':base['voc'],'voc_projeto':proj['voc'],'tempo_base':base['time'],'tempo_projeto':proj['time'],'capital_projeto':proj['capital']})
 for sec in ['TOTAL',*ref['lengths']]:
  for metric in [*metrics,'outros_beneficios','voc_base','voc_projeto','tempo_base','tempo_projeto','capital_projeto']:
   a,b=[sumrows([r for r in annual if r['versao']==v and (sec=='TOTAL' or sec==r['secao'])],metric) for v in ('original','retificado')];bysec.append({'secao':sec,'indicador':metric,'original':a,'retificado':b,'delta':b-a})
 summary={r['indicador']:r for r in bysec if r['secao']=='TOTAL'}
 flags=[]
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
 if all(original[k].get('sha256')==retified[k].get('sha256') and original[k].get('sha256') for k in KINDS):flags.append('Os quatro arquivos dos lotes são idênticos.')
 return {'study':ref['study'],'dates':[ref['date'],new['date']],'years':years,'sections':ref['lengths'],'discount':discount,'annual':annual,'summary':bysec,'matched':matched,'flags':flags,'sources':{v:{k:{'sha256':r.get('sha256'),'date':r['date'],'arquivo':r.get('filename'),'discount_report':r['discount']} for k,r in batch.items()} for v,batch in [('original',original),('retificado',retified)]}}

def csv_bytes(rows):
 f=io.StringIO();w=csv.DictWriter(f,fieldnames=list(rows[0]),delimiter=';');w.writeheader();w.writerows(rows);return f.getvalue().encode('utf-8-sig')
def export_comparison(c):
 out=io.BytesIO()
 with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
  z.writestr('resumo.csv',csv_bytes(c['summary']));z.writestr('fluxos_anuais.csv',csv_bytes(c['annual']))
  for kind,r in c['matched'].items():z.writestr(kind+'_comparativo.csv',csv_bytes(r))
  z.writestr('auditoria_resultados.json',json.dumps({k:v for k,v in c.items() if k not in ('annual','matched','summary')},ensure_ascii=False,indent=2))
  z.writestr('LEIA-ME.txt','Valores monetários agregados em R$ (não milhões); RUC unitário em R$/veículo-km. VPL estimado a partir de fluxos não descontados com primeiro ano como t=0. Não equivale ao relatório oficial. Velocidades por classe, sem média ponderada presumida. Não infere VMD, IRI, TIR ou emissões ausentes. Não é aprovação econômica.')
 return out.getvalue()

def show_results(st,scope='standalone'):
 st.subheader('10 — Comparar resultados originais e retificados')
 st.info('Importe os quatro relatórios XLS de cada execução. A comparação é independente das bases e das medições. Não altera arquivos HDM-4.')
 left,right=st.columns(2);batches={}
 for col,version in [(left,'original'),(right,'retificado')]:
  with col:
   st.markdown('#### '+version.capitalize());batches[version]={}
   for kind,title in KINDS.items():
    f=st.file_uploader(title,type=['xls'],key=f'res_{scope}_{version}_{kind}')
    if f:batches[version][kind]=f
 discount=st.number_input('Taxa de desconto para VPL estimado (%)',min_value=0.,max_value=100.,value=12.,step=.5,key='res_discount_'+scope)
 if any(len(b)!=4 for b in batches.values()):st.info('Complete os oito relatórios para comparar.');return
 try:
  parsed={v:{k:{**parse_xls(f.getvalue(),k),'filename':f.name} for k,f in b.items()} for v,b in batches.items()};c=compare(parsed['original'],parsed['retificado'],discount)
  st.success('Estruturas, unidades, seções, anos e alternativas compatíveis.');st.write(c['study'], ' | Datas: ',c['dates'])
  for flag in c['flags']:st.warning(flag)
  s={r['indicador']:r for r in c['summary'] if r['secao']=='TOTAL'}
  cols=st.columns(3)
  for col,k,label in zip(cols,['capital_projeto','net','vpl_estimado'],['Capital Projeto','Benefício líquido não descontado','VPL estimado (t=0)']):
   r=s[k];col.metric(label+' — retificado',f'R$ {r["retificado"]/1e6:,.3f} mi',f'{r["delta"]/1e6:+,.3f} mi vs original',delta_color='off')
  st.caption('VPL estimado, não indicador oficial HDM-4. Valores acumulados em R$.')
  st.dataframe(c['summary'],hide_index=True,use_container_width=True)
  section=st.selectbox('Seção (custos agregados)',['TOTAL',*c['sections']],key='res_sec_'+scope)
  metric=st.selectbox('Série anual',['net','capital_projeto','voc_savings','time_savings','voc_base','voc_projeto','tempo_base','tempo_projeto'],key='res_metric_'+scope)
  chart=[{'ano':y,**{v:sum(r[metric] for r in c['annual'] if r['versao']==v and r['ano']==y and (section=='TOTAL' or r['secao']==section))/1e6 for v in ('original','retificado')}} for y in c['years']]
  st.line_chart(chart,x='ano',y=['original','retificado']);st.caption('R$ milhões/ano. Sinal positivo de economia = benefício.')
  st.markdown('#### Velocidade e custos unitários por classe')
  kind=st.selectbox('Relatório',['speed','ruc'],format_func=lambda x:KINDS[x],key='res_unit_kind_'+scope)
  sec=st.selectbox('Seção',list(c['sections']),key='res_unit_sec_'+scope);cls=st.selectbox('Classe',sorted(CLASSES),key='res_unit_cls_'+scope);met=st.selectbox('Indicador',['velocidade'] if kind=='speed' else ['voc_unit','tempo_unit','ruc_unit'],key='res_unit_metric_'+scope)
  rr=[r for r in c['matched'][kind] if r['secao']==sec and r['classe']==cls and r['indicador']==met]
  chart=[{'ano':y,**{f'{a} {v}':next(r[v] for r in rr if r['ano']==y and r['alternativa']==a) for a in ('BASE','PROJETO') for v in ('original','retificado')}} for y in c['years']]
  st.line_chart(chart,x='ano',y=list(chart[0])[1:]);st.dataframe(rr,hide_index=True,use_container_width=True)
  st.caption('Velocidade em km/h; custos unitários em R$/veículo-km. Não são médias ponderadas. Resultados agregados não demonstram causalidade nem validam os volumes de tráfego.')
  st.download_button('Baixar comparação e auditoria (.zip)',export_comparison(c),file_name='HDM4_comparacao_resultados.zip',mime='application/zip',key='res_export_'+scope)
 except Exception as e:st.error('Comparação bloqueada: '+str(e))
