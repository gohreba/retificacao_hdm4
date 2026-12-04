"""Guided import of complementary HDM-4 XLS reports. No assumed report layouts.
Column numbers are explicit (1-based), applied to annual rows of each Section block.
Reject mismatched metadata, duplicate keys, missing sections/years and ambiguous headers.
"""
import math
from itertools import product
from results import find_value, year, norm, number, scenario_value, description_key
from core import sha

CLASSES=('VL','ON','VC1','VC2')
def need(ok,msg):
 if not ok:raise ValueError(msg)

def read_grid(raw):
 import xlrd
 need(len(raw)<=25_000_000,'Relatório excede 25 MB.')
 wb=xlrd.open_workbook(file_contents=raw,on_demand=True)
 try:
  need(wb.nsheets==1,'Exporte uma única aba por relatório.')
  sh=wb.sheet_by_index(0);need(sh.nrows<=200000 and sh.ncols<=100,'Dimensões inesperadas.')
  return [sh.row_values(i) for i in range(sh.nrows)]
 finally:wb.release_resources()

def blocks(grid,c,kind,year_col=1):
 need(grid and c.get('sensitivity'),'ZIP da aba 10 sem cenário registrado: gere comparação atualizada.')
 need(norm(find_value(grid[:16],'Study Name:'))==norm(c['study']),'Estudo diferente da aba 10.')
 need(norm(find_value(grid[:16],'Run Date:'))==norm(c['dates'][1]),'Data de execução diferente da aba 10 (ou ausente).')
 starts=[i for i,r in enumerate(grid) if r and norm(r[0])=='section:'];need(starts,'Layout sem blocos Section:; envie CSV conferido ou exemplo do relatório.')
 seen=set();out=[]
 for j,start in enumerate(starts):
  b=grid[start:starts[j+1] if j+1<len(starts) else len(grid)]
  s=find_value(b,'Sect ID:');a=find_value(b,'Alternative:').upper();length=find_value(b,'Length:')
  need(s in c['sections'] and a in ('BASE','PROJETO'),'Seção ou alternativa incompatível.')
  need((s,a) not in seen,'Bloco duplicado.');seen.add((s,a))
  need(scenario_value(b)==c['sensitivity'],'Cenário de sensibilidade diferente.')
  need(math.isclose(number(length.lower().replace('km','').strip()),c['sections'][s],abs_tol=1e-6),'Extensão diferente da aba 10.')
  annual={}
  for r in b:
   y=year(r[year_col-1]) if len(r)>=year_col else None
   if y is None:continue
   need(y in c['years'] and y not in annual,'Ano incompatível ou duplicado: '+str(y))
   annual[y]=r
  need(set(annual)==set(c['years']),'Horizonte incompleto em '+s+'/'+a)
  out.append((s,a,annual,b))
 need(seen==set(product(c['sections'],('BASE','PROJETO'))),'Seções/alternativas incompletas.')
 return out

def parse_complement(grid,c,kind,columns,unit,year_col=1):
 need(kind in ('aadt','iri','co2'),'Tipo desconhecido.')
 need(year_col>=1 and all(isinstance(x,int) and x>=1 for x in columns) and len(set(columns+[year_col]))==len(columns)+1,'Colunas inválidas ou repetidas.')
 need(len(columns)==(4 if kind=='aadt' else 1),'Quantidade de colunas incompatível.')
 units={'aadt':('veic/dia',),'iri':('m/km',),'co2':('kg/ano','t/ano','kg CO2e/ano','t CO2e/ano')}
 need(unit in units[kind],'Unidade não suportada.')
 data={}
 for s,a,annual,b in blocks(grid,c,kind,year_col):
  if kind=='aadt':
   need(any(all(len(r)>=col and norm(r[col-1])==norm(k) for k,col in zip(CLASSES,columns)) for r in b),'Colunas AADT não coincidem com os cabeçalhos VL/ON/VC1/VC2.')
  for y,r in annual.items():
   need(len(r)>=max(columns),'Linha incompleta.')
   vals=[number(r[col-1]) for col in columns];need(min(vals)>=0,'Valor negativo.')
   if kind=='aadt':
    for k,v in zip(CLASSES,vals):data.setdefault((s,k,y),{})[a]=v
   else:data[s,a,y]=vals[0]
 return data

def aggregate(data,c,kind,unit,alt,years,target_unit):
 need(years and set(years)<=set(c['years']),'Período incompatível.')
 need(all((s,alt,y) in data for s in c['sections'] for y in years),'Dados incompletos.')
 if kind=='iri':
  need(len(years)==1 and norm(target_unit)=='m/km','IRI exige um ano e m/km.')
  return sum(data[s,alt,years[0]]*l for s,l in c['sections'].items())/sum(c['sections'].values())
 need(kind=='co2','Indicador não suportado.')
 is_equiv='equivalente' in norm(target_unit);need(norm(target_unit) in ('toneladas','toneladas co2 equivalente'),'Unidade do quadro não suportada.')
 need(is_equiv==('CO2e' in unit),'CO2 e CO2 equivalente não são intercambiáveis.')
 return sum(data[s,alt,y] for s in c['sections'] for y in years)/(1000 if unit.startswith('kg') else 1)

def detect_columns(grid,kind):
 """Only suggest a layout if all matching headers agree. No guess on ambiguous IRI."""
 candidates=set()
 for row in grid:
  labels=[norm(v) for v in row];yy=[i+1 for i,v in enumerate(labels) if v in ('year','ano')]
  if len(yy)!=1:continue
  if kind=='aadt':
   cols=[[i+1 for i,v in enumerate(labels) if v==norm(k)] for k in CLASSES]
   if all(len(x)==1 for x in cols):candidates.add((yy[0],tuple(x[0] for x in cols)))
  elif kind=='iri':
   cc=[i+1 for i,v in enumerate(labels) if v in ('iri','iri (m/km)','roughness (m/km)','irregularidade (m/km)')]
   if len(cc)==1:candidates.add((yy[0],tuple(cc)))
 return next(iter(candidates)) if len(candidates)==1 else None

def is_mt_aadt(grid):
 return any(norm(v)=='mt aadt (by vehicle)' for r in grid[:16] for v in r)

def parse_mt_aadt(grid,c):
 """Crystal MT AADT: each year has normal/diverted, generated, total rows."""
 need(is_mt_aadt(grid),'Título MT AADT (by Vehicle) ausente.')
 need(norm(find_value(grid[:16],'Study Name:'))==norm(c['study']),'Estudo diferente do relatório de referência.')
 need(norm(find_value(grid[:16],'Run Date:'))==norm(c['dates'][1]),'Data de execução diferente do relatório de referência.')
 desc=c.get('descriptions') or c.get('sources',{}).get('retificado',{}).get('agency',{}).get('descriptions',{})
 need(set(desc)==set(c['sections']),'Descrições das seções ausentes no relatório de referência.')
 mapping={description_key(v):k for k,v in desc.items()};need(len(mapping)==len(desc),'Descrições de seção ambíguas.')
 legend=' '.join(norm(v) for r in grid[:23] for v in r)
 need(all(x in legend for x in ('1st row','normal (& diverted) traffic','2nd row','generated traffic','3rd row','total traffic')),'Legenda das três linhas de AADT ausente ou incompatível.')
 starts=[i for i,r in enumerate(grid) if r and norm(r[0])=='section:'];need(starts,'Nenhum bloco de seção identificado.')
 seen=set();data={}
 for j,start in enumerate(starts):
  b=grid[start:starts[j+1] if j+1<len(starts) else len(grid)]
  name=find_value(b,'Section:');sec=mapping.get(description_key(name));alt=find_value(b,'Alternative:').upper()
  need(sec is not None and alt in ('BASE','PROJETO'),'Seção ou alternativa incompatível: '+name+' / '+alt)
  need((sec,alt) not in seen,'Bloco duplicado: '+sec+'/'+alt);seen.add((sec,alt))
  need(scenario_value(b)==c['sensitivity'],'Cenário de sensibilidade diferente.')
  sid=find_value(b,'Sect ID:');length=find_value(b,'Length:')
  need(not sid or sid==sec,'Identificador de seção divergente.')
  if length:need(math.isclose(number(length.lower().replace('km','').strip()),c['sections'][sec],abs_tol=1e-6),'Extensão divergente.')
  heads=[]
  for i,r in enumerate(b):
   labels=[norm(v) for v in r];keys=[norm(k) for k in (*CLASSES,'Total')]
   if all(labels.count(k)==1 for k in keys):heads.append((i,{k:labels.index(norm(k)) for k in (*CLASSES,'Total')}))
  need(len(heads)==1,'Cabeçalho veicular ausente ou ambíguo: '+sec+'/'+alt);hi,cols=heads[0]
  need(all(col>0 for col in cols.values()),'Coluna de ano conflita com categoria.')
  years=set()
  for i,r in enumerate(b):
   y=year(r[0]) if r else None
   if y is None:continue
   need(i>hi and y in c['years'] and y not in years,'Ano incompatível ou duplicado: '+str(y));years.add(y)
   need(i+2<len(b) and all(not str(b[k][0]).strip() for k in (i+1,i+2)),'Três linhas anuais incompletas em '+sec+'/'+str(y))
   trip=[]
   for row in b[i:i+3]:
    need(len(row)>max(cols.values()),'Linha de AADT incompleta.')
    vals={k:number(row[col]) for k,col in cols.items()};need(min(vals.values())>=0,'AADT negativo.')
    need(abs(sum(vals[k] for k in CLASSES)-vals['Total'])<=.031,'Total por categoria não concilia em '+sec+'/'+str(y));trip.append(vals)
   need(all(abs(trip[0][k]+trip[1][k]-trip[2][k])<=.021 for k in cols),'Tráfego normal + gerado não concilia em '+sec+'/'+str(y))
   for k in CLASSES:data.setdefault((sec,k,y),{})[alt]=trip[2][k]
  need(years==set(c['years']),'Horizonte incompleto em '+sec+'/'+alt)
 need(seen==set(product(c['sections'],('BASE','PROJETO'))),'Seções/alternativas incompletas.')
 return data

def guided(st,c,kind,token):
 title={'aadt':'AADT por categoria','iri':'IRI por seção','co2':'Emissões anuais totais por seção'}[kind]
 st.markdown('**'+title+'**')
 f=st.file_uploader('Relatório XLS — '+title,type=['xls'],key=token+'_xls')
 if not f:return None
 raw=f.getvalue();grid=read_grid(raw);token=token+'_'+sha(raw)
 if kind=='co2':
  from emissions_reports import show_emissions
  return show_emissions(st,grid,c,f,raw)
 if kind=='aadt' and is_mt_aadt(grid):
  data=parse_mt_aadt(grid,c)
  meta={'arquivo':f.name,'sha256':sha(raw),'tipo':kind,'unidade':'veic/dia','metodo':'MT AADT (by Vehicle): terceira linha (Total traffic); categorias pelo cabeçalho; seções pela descrição do relatório de custos','registros':len(data)}
  st.success(f'{len(data)} registros normalizados automaticamente; tráfego total, seções, alternativas, cenário e anos conferidos.')
  st.dataframe([{'secao':s,'classe':k,'ano':y,**v} for (s,k,y),v in data.items() if y in (2026,2027,c['years'][-1])],hide_index=True)
  return data,meta
 st.caption('Confira o título, os cabeçalhos e a unidade; não use relatórios de custo ou totais cumulativos. Colunas numeradas a partir de 1.')
 with st.expander('Prévia das primeiras 60 linhas do XLS',expanded=True):
  st.dataframe([{str(i+1):str(v) for i,v in enumerate(r)} for r in grid[:60]],hide_index=True)
 # Suggest unambiguous headers, retaining guided confirmation for unknown Crystal layouts.
 inferred=detect_columns(grid,kind)
 if inferred:st.caption('Colunas sugeridas automaticamente pelos cabeçalhos; confira a unidade.')
 y=int(st.number_input('Coluna do ano',min_value=1,max_value=100,value=inferred[0] if inferred else 1,key=token+'_year'))
 labels=CLASSES if kind=='aadt' else (title,)
 cols=[int(st.number_input('Coluna — '+k,min_value=1,max_value=100,value=inferred[1][i] if inferred else i+2,key=token+'_col'+str(i))) for i,k in enumerate(labels)]
 unit=st.selectbox('Unidade confirmada no relatório',{'aadt':['veic/dia'],'iri':['m/km'],'co2':['kg/ano','t/ano','kg CO2e/ano','t CO2e/ano']}[kind],key=token+'_unit')
 if not st.checkbox('Confirmo que o relatório, colunas, unidade e grandeza correspondem a '+title+'; dados da execução retificada.',key=token+'_confirm_'+str([y,cols,unit])):return None
 data=parse_complement(grid,c,kind,cols,unit,y)
 meta={'arquivo':f.name,'sha256':sha(raw),'tipo':kind,'unidade':unit,'colunas':cols,'coluna_ano':y,'registros':len(data)}
 st.success(f'{len(data)} registros normalizados; metadados e cobertura conferidos.')
 return data,meta

def show_dashboard(st,rr,scope="ql"):
 import plotly.graph_objects as go
 proposed=[r for r in rr if r['proposto'] is not None]
 cols=st.columns(3);cols[0].metric('Células com proposta',len(proposed));cols[1].metric('Pendentes',len(rr)-len(proposed));cols[2].metric('Cobertura das células',f'{100*len(proposed)/max(1,len(rr)):.0f}%')
 for alt in ('BASE','PROJETO'):
  group=[r for r in proposed if r['alternativa']==alt and isinstance(r['proposto'],(int,float))]
  if not group:continue
  st.markdown('**'+alt+' — indicadores por unidade**')
  for r in group:
   fig=go.Figure();old=r['original']
   if isinstance(old,(int,float)) and math.isfinite(old):fig.add_bar(name='Modelo original (não revalidado)',x=['Original'],y=[old],marker_color='#94a3b8')
   fig.add_bar(name='Proposta',x=['Proposta '+r['referencia']],y=[r['proposto']],marker_color='#087f74')
   fig.update_layout(title=r['indicador'],yaxis_title=r['unidade'],height=260,showlegend=False,margin=dict(l=45,r=15,t=60,b=40))
   st.plotly_chart(fig,use_container_width=True,key=scope+'_qlchart_'+r['celula'])
