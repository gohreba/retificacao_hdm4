"""v1.5.2: gravação controlada em cópias Jet, SC-110 e SC-283 SEM RECAPE.
Nunca altera objetos internos do workspace. Confere todas as tabelas de usuário após gravação.
"""
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from pathlib import Path
from tempfile import TemporaryDirectory
from decimal import Decimal, ROUND_HALF_UP
from collections import Counter
import json, math, subprocess, shutil, re, os
from core import sha, norm, cleanpath
from catalog import effective_start
from budget import get_workbook
from traffic import prepare_traffic, SHARED_MODES
from improvements import (get_blob, standards_candidates, read_mdb, load_integrated,
 inspect_links, prepare_plan, require, rows, csv_data, num, integer, SLOTS, schedule_values)
VERSION='1.7.4'
PKEY=('ANALYSISID','ALTTIVE_ID','DIVPD_ID')
DKEY=('ANALYSISID','ALTTIVE_ID','SEC_ID','DIVPD_ID')
VKEY=(*DKEY,'VEH_ID')
ROOT=Path(__file__).resolve().parent

def demand(condition,message):
 if not condition: raise ValueError(message)

def read_all(blob):
 first=read_mdb(blob,())
 return read_mdb(blob,first['catalog'])

def bykey(row,keys):return {k:row[k] for k in keys}
def same_num(a,b):
 try:return math.isclose(float(a),float(b),rel_tol=1.5e-7,abs_tol=1e-6)
 except (ValueError,TypeError,OverflowError):return a==b

def load_plan(package):
 with ZipFile(BytesIO(package)) as z:
  demand(len(z.namelist())==len(set(z.namelist())),'ZIP com nomes duplicados.')
  a=json.loads(z.read('auditoria_improvements.json'))
 demand(a.get('versao')=='1.3.0' and a.get('status')=='PLANO_PRELIMINAR_SEM_GRAVACAO','Use o plano preliminar da aba 08, versão 1.3.0.')
 return a

def balanced_comp(volumes):
 """Largest remainder in tenths of a percent, stable by class name."""
 from decimal import ROUND_FLOOR
 total=sum(volumes.values());demand(total>0 and all(v>=0 for v in volumes.values()),'Volumes inválidos.')
 raw={k:v*1000/total for k,v in volumes.items()};units={k:int(v.to_integral_value(rounding=ROUND_FLOOR)) for k,v in raw.items()}
 for k in sorted(raw,key=lambda k:(-(raw[k]-units[k]),k))[:1000-sum(units.values())]:units[k]+=1
 demand(sum(units.values())==1000,'Composição não fecha 100,0%.')
 return {k:Decimal(v)/10 for k,v in units.items()}

def build_operations(pj,net,std,plan,ba,pinfo,detail,financial,denominator):
 """Reconstrói o plano de 1.3 a partir dos registros reais, não confia no CSV de alterações."""
 demand(financial in ('preserve','fill') and denominator in ('excel','network'),'Escolha os critérios de custo.')
 for db,k in [(pj,'sha_mdb_projeto'),(net,'sha_mdb_rede'),(std,'sha_mdb_improvements')]:
  demand(db['sha256']==plan[k],'MDB original diverge do plano: '+k)
 for k in ('sha_planilha','metodo'):
  demand(plan['pacote_integrado'][k]==pinfo[k],'Pacote integrado diverge do plano: '+k)
 demand(plan['custos_orcamento']==ba['resultado'],'Orçamento diverge do plano.')
 pr,links,standards=inspect_links(pj,std,net)
 demand(len(pr)==1 and pr[0]==plan['analise_original'],'Configuração original do projeto diverge.')
 name=norm(pr[0]['NAME'])
 is110='sc-110' in name and 'pomerode' in name and 'varia' in name
 is283='sc-283' in name and 'aguas de chapeco' in name and 'sem recape' in name
 demand(is110 or is283,'Variante não habilitada: use SC-110 VARIAÇÃO VMD ou SC-283 SEM RECAPE.')
 code='SC-110' if is110 else 'SC-283'
 demand(ba.get('contrato')==('CT-00156/2021' if is110 else 'CT-00039/2021'),'Contrato incompatível com a variante.')
 demand(pr[0]['START_YEAR']=='2022' and pr[0]['END_YEAR']=='2033','Horizonte original diferente dos projetos inspecionados.')
 if is283:demand(pinfo['metodo'] in SHARED_MODES,'SC-283 exige hipótese de tráfego com efeitos externos em ambas as alternativas.')
 expected_links={'S1':'7','S2':'8'} if is110 else {'S1':'2',"S1'":'5','S2':'3','S3':'3',"S3'":'4'}
 nsec=len(expected_links)
 demand(plan['conclusao']==2026 and plan['efeitos']==2027,'Cronograma incompatível.')
 configs={}; chosen=[]
 for s in plan['padroes']:
  sid=s['id'];demand(sid not in configs,'Padrão duplicado.')
  configs[sid]={'start':s['inicio_confirmado'],'scale':s['escala_parcelas'],'finance':s['custo_financeiro_proposto'],'economic':s['custo_economico_proposto'],'source':s['fonte_confirmacao'],'cost_reason':s['criterio_custo']}
  chosen.extend(tuple(l['chave']) for l in s['vinculos'])
 rebuilt=prepare_plan(pj,std,net,chosen,configs,ba,pinfo)
 demand(rebuilt['alteracoes_propostas']==plan['alteracoes_propostas'],'Plano não coincide com reconstrução dos registros.')
 demand(set(chosen)=={tuple(l['chave']) for l in links} and all(l['alternativa']=='PROJETO' and len(l['padroes'])==1 for l in links),'Piloto exige todos os vínculos de obra, exclusivamente Projeto.')
 demand(len(links)==nsec and len(configs)==len(set(expected_links.values())) and {l['secao']:l['padroes'][0] for l in links}==expected_links and set(configs)==set(expected_links.values()),'Vínculos/padrões diferentes da variante inspecionada.')
 # Match section IDs, not descriptions or row positions.
 sections=require(net,'SECTIONS',('SECT_ID','LENGTH')); lengths={r['SECT_ID']:num(r['LENGTH'],'LENGTH') for r in sections}
 demand(len(lengths)==len(sections) and set(lengths)=={l['secao'] for l in links},'Seções da rede não conciliam com intervenções.')
 length=sum(lengths.values()); demand(length>0,'Extensão inválida.')
 if is283:
  expected_lengths={'S1':2.4,"S1'":1.3,'S2':4.3,'S3':5.53,"S3'":6.37}
  demand(all(same_num(lengths[k],v) for k,v in expected_lengths.items()),'Extensões da SC-283 divergem da inspeção validada.')
 b=ba['resultado']; denom=num(b['extensao_original_km'],'Extensão Excel') if denominator=='excel' else length
 fin=num(b['global_financeiro'],'Global financeiro')/denom; eco=num(b['global_economico'],'Global econômico')/denom
 ops=[]; schedules=[]
 def upd(role,table,key,row,field,val):
  old=row[field]; new=str(val)
  if not same_num(old,new):ops.append({'role':role,'table':table,'key':key,'action':'UPDATE','field':field,'old':old,'new':new})
 def delete(table,key,row):ops.append({'role':'projeto','table':table,'key':key,'action':'DELETE','field':'','old':'','new':'','row':row})
 for sid,cfg in configs.items():
  r=next(s for s in standards if s['IMPSTD_ID']==sid)
  demand(r['COST_UNITS']=='0','COST_UNITS não validado para o piloto.')
  expected_start=effective_start(code,sid)
  demand(expected_start is not None and cfg['start']==expected_start, f'Padrão {sid}: início efetivo observado {expected_start}. Gere novamente o plano da aba 08 com esse ano (não EFF_YEAR).')
  demand(all(l['eff_year_original']=='2022' for l in links if sid in l['padroes']),'Vínculo EFF_YEAR difere do original inspecionado.')
  demand(same_num(cfg['finance'],b['global_financeiro_km']) and same_num(cfg['economic'],b['global_economico_km']),'Plano usa alocação manual; não é seguro aplicar custo global automaticamente.')
  key={'IMPSTD_ID':sid}
  start=cfg['start'];duration=2026-start+1;values=schedule_values(start,2026,len(SLOTS),cfg['scale'])
  upd('padroes','Improves',key,r,'DURATION',duration)
  for field,value in zip(SLOTS,values):upd('padroes','Improves',key,r,field,value)
  schedules.append({'id':sid,'nome':r['IMP_NAME'],'secoes':[l['secao'] for l in links if sid in l['padroes']],'inicio_efetivo':start,'duracao':duration,'conclusao':2026,'efeitos':2027,'fonte_inicio':cfg['source'],'parcelas_percentuais':[float(v/Decimal(cfg['scale'])*100) for v in values]})
  upd('padroes','Improves',key,r,'ECON_COST',eco)
  if financial=='fill':upd('padroes','Improves',key,r,'FIN_COST',fin)
  else:demand(num(r['FIN_COST'],'FIN_COST')==0,'Custo financeiro original não é zero; revisão necessária.')
 # Only the exact 2024 opening periods. Reject extra periods or dependent schemas.
 alts=require(pj,'Prj_alternatives',('ANALYSISID','ALTTIVE_ID','DESC'))
 amap={norm(r['DESC']):r for r in alts};demand(len(alts)==2 and set(amap)=={'base','projeto'},'Alternativas não reconhecidas.')
 periods=require(pj,'Prj_divPeriods',(*PKEY,'START_YEAR','DESC'))
 divs=require(pj,'Prj_sectPeriodsDiv',(*DKEY,'NEW_AADT','GROWTHTYPE'))
 vals=require(pj,'Prj_sectPeriodsDivVals',(*VKEY,'COMP','GROWTH'))
 sel=require(pj,'Prj_selSections',('ANALYSISID','SEC_ID','SECTION_ID'))
 for table,t in pj['tables'].items():
  if table not in ('Prj_divPeriods','Prj_sectPeriodsDiv','Prj_sectPeriodsDivVals') and 'DIVPD_ID' in t['columns'] and t['rows']:
   raise ValueError('Dependência adicional de período de variação: '+table)
 demand(len(periods)==2 and all(r['START_YEAR']=='2024' and norm(r['DESC'])=='obra' for r in periods),'Períodos adicionais ou diferentes do piloto: não gravar.')
 demand(len(divs)==2*nsec and len(vals)==8*nsec and len(sel)==nsec and {r['SECTION_ID'] for r in sel}==set(expected_links),'Cardinalidade do tráfego diferente da variante inspecionada.')
 def for_alt(r,a):return all(r[k]==a[k] for k in ('ANALYSISID','ALTTIVE_ID'))
 def match(r,key):return all(r.get(k)==v for k,v in key.items())
 base=amap['base']; proj=amap['projeto']
 demand(base['ALTTIVE_ID']=='0' and proj['ALTTIVE_ID']=='1','Identificadores de alternativas diferentes do piloto.')
 bp=next(r for r in periods if for_alt(r,base)); pp=next(r for r in periods if for_alt(r,proj))
 bk=bykey(bp,PKEY);pk=bykey(pp,PKEY)
 mode=pinfo['metodo']; shared=mode in SHARED_MODES
 for r in vals:
  if not shared and match(r,bk):delete('Prj_sectPeriodsDivVals',bykey(r,VKEY),r)
 for r in divs:
  if not shared and match(r,bk):delete('Prj_sectPeriodsDiv',bykey(r,DKEY),r)
 if not shared:delete('Prj_divPeriods',bk,bp)
 if mode!='shared2024':upd('projeto','Prj_divPeriods',pk,pp,'START_YEAR',2027)
 if mode=='shared2027':upd('projeto','Prj_divPeriods',bk,bp,'START_YEAR',2027)
 def insert(table,keys,row):
  ops.append({'role':'projeto','table':table,'key':bykey(row,keys),'action':'INSERT','field':'','old':'','new':'','row':row})
 if mode=='shared2024':
  demand(set(pp)==set((*PKEY,'START_YEAR','DESC')),'Esquema de período não reconhecido.')
  demand(pp['DIVPD_ID']=='0','ID do período original incompatível.')
  insert('Prj_divPeriods',PKEY,{**pp,'DIVPD_ID':'1','START_YEAR':'2027','DESC':'Obra 2027'})
 traffic=[]; seen=set(); expected_class={'VL':Decimal('1.5'),'ON':Decimal('1.8'),'VC1':Decimal('4.4'),'VC2':Decimal('4.5')}
 for s in sel:
  section=s['SECTION_ID']; rr=[r for r in detail if r['secao'].split(' - ',1)[0].strip()==section]
  demand(len(rr)==4 and {r['classe'] for r in rr}==set(expected_class),'Seção Excel não corresponde: '+section)
  ds=[r for r in divs if match(r,pk) and r['SEC_ID']==s['SEC_ID']]
  demand(len(ds)==1,'Variação Projeto por seção não é única.')
  d=ds[0];dk=bykey(d,DKEY);vv=[r for r in vals if match(r,dk)]
  demand(len(vv)==4 and d['GROWTHTYPE']=='0','Estrutura de composição não reconhecida.')
  # Vehicle ID is mapped by unique growth rate, confirmed in UI, never by row order.
  mapped={}
  for v in vv:
   cc=[k for k,g in expected_class.items() if same_num(v['GROWTH'],g)]
   demand(len(cc)==1 and cc[0] not in mapped,'Taxa não identifica unicamente categoria veicular.')
   mapped[cc[0]]=v
  demand(set(mapped)==set(expected_class),'Mapeamento de classes incompleto.')
  demand(same_num(sum(float(r['COMP']) for r in vv),100),'Composição original não totaliza 100%.')
  for r in rr:
   cls=r['classe'];v=mapped[cls];demand(same_num(r['taxa']*100,v['GROWTH']),'Taxa do Excel difere do MDB.')
   demand(same_num(float(d['NEW_AADT']),sum(x['total_original_2024'] for x in rr)),'VMD original da abertura não concilia com Excel.')
   demand(abs(float(v['COMP'])-r['total_original_2024']/float(d['NEW_AADT'])*100)<=.15,'Composição original incompatível: '+cls)
  # The common background must be checked against the actual BASE rows.
  bd=[r for r in divs if match(r,bk) and r['SEC_ID']==s['SEC_ID']]
  demand(len(bd)==1,'Variação Base não é única.')
  bd=bd[0];bv=[r for r in vals if match(r,bykey(bd,DKEY))]
  bm={cls:next((r for r in bv if r['VEH_ID']==v['VEH_ID']),None) for cls,v in mapped.items()}
  demand(len(bv)==4 and bd['GROWTHTYPE']==d['GROWTHTYPE'] and all(bm.values()),'Composição Base incompatível.')
  demand(same_num(bd['NEW_AADT'],sum(x['normal_original_2024'] for x in rr)),'VMD original Base não concilia com Excel.')
  for r in rr:
   v=bm[r['classe']];demand(same_num(v['GROWTH'],mapped[r['classe']]['GROWTH']) and abs(float(v['COMP'])-r['normal_original_2024']/float(bd['NEW_AADT'])*100)<=.15,'Composição Base original diverge.')
  def record(target,year,src,vm,volumes,add=False,period=None):
   total=sum(volumes.values()); total_int=total.quantize(Decimal('1'),rounding=ROUND_HALF_UP); parts=balanced_comp(volumes)
   if add:
    demand(set(src)==set((*DKEY,'NEW_AADT','GROWTHTYPE')),'Esquema de seção não reconhecido.')
    insert('Prj_sectPeriodsDiv',DKEY,{**src,'DIVPD_ID':period,'NEW_AADT':str(total_int)})
   else:upd('projeto','Prj_sectPeriodsDiv',bykey(src,DKEY),src,'NEW_AADT',total_int)
   for cls,v in vm.items():
    comp=parts[cls]
    if add:
     demand(set(v)==set((*VKEY,'COMP','GROWTH')),'Esquema veicular não reconhecido.')
     insert('Prj_sectPeriodsDivVals',VKEY,{**v,'DIVPD_ID':period,'COMP':str(comp)})
    else:upd('projeto','Prj_sectPeriodsDivVals',bykey(v,VKEY),v,'COMP',comp)
    traffic.append({'secao':section,'classe':cls,'VEH_ID':v['VEH_ID'],'VMD_referencia_Excel':float(volumes[cls]),'AADT_MDB':int(total_int),'COMP_percentual':float(comp),'VMD_MDB_aprox':float(total_int*comp/100),'GROWTH_preservado':v['GROWTH'],'alternativa':target,'ano':year})
  if mode=='shared2024':
   # Preserve the actual BASE period (including original tenths); copy its exact rows' values to PROJECT period 0.
   upd('projeto','Prj_sectPeriodsDiv',dk,d,'NEW_AADT',bd['NEW_AADT'])
   for cls,v in mapped.items():upd('projeto','Prj_sectPeriodsDivVals',bykey(v,VKEY),v,'COMP',bm[cls]['COMP'])
   for target in ('BASE','PROJETO'):
    for cls,v in bm.items():traffic.append({'secao':section,'classe':cls,'VEH_ID':v['VEH_ID'],'VMD_referencia_Excel':None,'AADT_MDB':int(bd['NEW_AADT']),'COMP_percentual':float(v['COMP']),'VMD_MDB_aprox':float(bd['NEW_AADT'])*float(v['COMP'])/100,'GROWTH_preservado':v['GROWTH'],'alternativa':target,'ano':2024})
  if mode=='shared2027':record('BASE',2027,bd,bm,{r['classe']:num(r['base_2027'],'VMD Base') for r in rr})
  record('PROJETO',2027,d,mapped,{r['classe']:num(r['projeto_2027'],'VMD Projeto') for r in rr},add=mode=='shared2024',period='1')
  seen.update((section,r['classe']) for r in rr)
 demand(len(seen)==len(detail)==4*nsec,'Nem todos os registros de tráfego foram abrangidos.')
 return ops,{'versao':VERSION,'projeto_codigo':code,'status':'PRELIMINAR_TESTE_ISOLADO','criterio_financeiro':financial,'denominador':denominator,'extensao_rede_km':float(length),'extensao_calculo_km':float(denom),'custo_financeiro_unitario_orcamento':float(fin),'custo_financeiro_unitario_mdb':float(fin) if financial=='fill' else 0,'custo_economico_unitario':float(eco),'custo_economico_aplicado_rede':float(eco*length),'custo_economico_global_orcamento':b['global_economico'],'diferenca_investimento_rede_orcamento':float(eco*length-num(b['global_economico'],'Global econômico')),'extensao_excel_km':b['extensao_original_km'],'extensao_sicop_km':b['extensao_sicop_km'],'cronogramas_individuais':schedules,'alocacao_por_secao':[{'secao':sec,'padrao_id':expected_links[sec],'extensao_km':float(km),'custo_economico_total':float(eco*km),'custo_financeiro_mdb_total':float(fin*km) if financial=='fill' else 0} for sec,km in lengths.items()],'trafego':traffic,'metodo_trafego':mode,'ano_demais_obras':2024 if mode=='shared2024' else 2027 if mode=='shared2027' else None,'pacote_integrado':pinfo,'analise_original':pr[0],'pendencias':['Validar hipótese de tráfego com fiscal','Confirmar supervisão e referência monetária','Conferir taxas e períodos efetivos de ambas alternativas no HDM-4','Conferir unidade dos custos e início efetivo individual; execução até 2026 na interface HDM-4','Usar workspace isolado: outros projetos podem compartilhar os padrões','Importar e executar HDM-4 para validar os resultados']+(['Medição 022 de 31/03/2023 não indicada como final; obter medição final ou validação formal do escopo','AP6 do Excel exclui S3 de linha prima (W6); conferir denominador e abrangência da obra','Manutenção Fresa permanece inalterada: conferir seu custo e possível sobreposição ao orçamento','Descrições de S3 e S3 de linha prima divergem entre Excel e MDB; associação por ID, confirmar na interface'] if is283 else [])}

def apply_expected(db,ops):
 from copy import deepcopy
 expect=deepcopy(db)
 for op in ops:
  rr=expect['tables'][op['table']]['rows']; matches=[r for r in rr if all(r[k]==v for k,v in op['key'].items())]
  if op['action']=='INSERT':
   demand(not matches,'Chave já existe: '+str(op['key']));demand(set(op['row'])==set(expect['tables'][op['table']]['columns']),'Colunas de inserção divergentes.');rr.append(dict(op['row']));continue
  demand(len(matches)==1,'Chave não é única no banco: '+str(op['key']))
  r=matches[0]
  if op['action']=='DELETE':demand(r==op['row'],'Registro original diverge.');rr.remove(r)
  else:demand(r[op['field']]==op['old'],'Valor original diverge.');r[op['field']]=op['new']
 return expect

def verify_database(before,after,ops):
 expected=apply_expected(before,ops)
 demand(set(expected['catalog'])==set(after['catalog']),'Catálogo alterado inesperadamente.')
 # For changed tables compare keyed rows, tolerating only intended numeric rounding.
 for name,t in expected['tables'].items():
  actual=after['tables'][name];demand(t['columns']==actual['columns'],'Colunas alteradas: '+name)
  changed=[o for o in ops if o['table']==name]
  if not changed:
   demand(Counter(tuple(r[k] for k in t['columns']) for r in t['rows'])==Counter(tuple(r[k] for k in t['columns']) for r in actual['rows']),'Tabela não autorizada alterada: '+name);continue
  keys=tuple(changed[0]['key']); aa={tuple(r[k] for k in keys):r for r in actual['rows']}; ee={tuple(r[k] for k in keys):r for r in t['rows']}
  demand(len(aa)==len(actual['rows']) and len(ee)==len(t['rows']) and set(aa)==set(ee),'Chaves ou cardinalidade divergem: '+name)
  allowed={(tuple(o['key'][k] for k in keys),o['field']) for o in changed if o['action']=='UPDATE'}
  inserted={tuple(o['key'][k] for k in keys) for o in changed if o['action']=='INSERT'}
  for key,row in ee.items():
   for field,val in row.items():
    demand((same_num(val,aa[key][field]) if (key,field) in allowed or key in inserted else val==aa[key][field]),f'Divergência após gravação: {name} / {key} / {field}')
 return True

def write_copy(blob,ops):
 import base64
 demand(shutil.which('java') and shutil.which('mvn'),'Java/Maven indisponíveis. Confira packages.txt e refaça deploy.')
 # Maven resolves the pinned writer dependencies, then Java runs in a temporary directory.
 with TemporaryDirectory(prefix='hdm4_write_') as temp:
  d=Path(temp); file=d/'copy.mdb';file.write_bytes(blob); lib=d/'lib'
  r=subprocess.run(['mvn','-B','-q','-f',str(ROOT/'pom.xml'),'org.apache.maven.plugins:maven-dependency-plugin:3.6.1:copy-dependencies','-DincludeScope=runtime','-DoutputDirectory='+str(lib)],capture_output=True,text=True,timeout=180)
  demand(r.returncode==0,'Falha ao carregar Jackcess via Maven: '+(r.stdout+r.stderr)[-1800:])
  def enc(s):return base64.b64encode(str(s).encode()).decode()
  lines=[]
  for o in ops:
   parts=[o['action'],o['table'],str(len(o['key']))]
   for k,v in o['key'].items():parts.extend((k,v))
   parts.extend((o['field'],o['old'],o['new']))
   if o['action']=='INSERT':
    parts.append(str(len(o['row'])))
    for k,v in o['row'].items():parts.extend((k,v))
   lines.append('\t'.join(enc(x) for x in parts))
  script=d/'operations.tsv';script.write_text('\n'.join(lines)+'\n',encoding='ascii')
  r=subprocess.run(['java','-cp',str(lib/'*'),str(ROOT/'MdbWriter.java'),str(file),str(script)],capture_output=True,text=True,timeout=120)
  demand(r.returncode==0,'Gravação Jackcess falhou; cópia descartada: '+(r.stdout+r.stderr)[-2000:])
  return file.read_bytes()

def show_writer(st,data,p,m,code,uploads,scopekey,standards=None):
 st.subheader('09 — Gerar MDBs retificados | '+p['project'])
 st.warning('BNDES 1 — cópias para testes em workspace isolado. Não substitui objects.dat, não grava na base original nem executa o HDM-4. Não importar em workspace compartilhado. Antes de importar, confira intl.cpl: símbolo decimal ponto (.) e agrupamento vírgula (,).')
 if code not in ('SC-110','SC-283'):st.info('Variante ainda não habilitada.');return
 try:
  ip=st.file_uploader('Pacote integrado da aba 07 (.zip)',type='zip',key='write_int_'+scopekey)
  pp=st.file_uploader('Plano da aba 08 (.zip)',type='zip',key='write_plan_'+scopekey)
  if standards:
   stdname,sb=standards
   st.caption('MDB dos padrões selecionado na identificação dos insumos: '+stdname)
   if not ip or not pp:st.info('Anexe os dois pacotes das abas 07 e 08.');return
  else:
   cand=standards_candidates(data);stdname=st.selectbox('ImprovStds.mdb original no ZIP',[None]+cand,index=1 if len(cand)==1 else 0,key='write_std_'+scopekey)
   su=st.file_uploader('Ou anexar ImprovStds.mdb original',type='mdb',key='write_std_up_'+scopekey)
   if not ip or not pp or not(su or stdname):st.info('Anexe os dois pacotes e o MDB de padrões original.');return
   if su: sb=su.getvalue()
   else:
    with ZipFile(BytesIO(data)) as z:sb=z.read(stdname)
  pn,pb=get_blob(data,p,uploads,'project');nn,nb=get_blob(data,p,uploads,'network');original=get_workbook(data,p,uploads)
  plan=load_plan(pp.getvalue());ba,ta,pinfo=load_integrated(ip.getvalue(),original,p,m,code)
  token=scopekey+'_'+sha(pp.getvalue())+'_'+sha(ip.getvalue())+'_'+sha(sb)
  if not st.checkbox('Inspecionar e reconstruir plano de gravação (somente leitura)',key='write_inspect_'+token):return
  cache=st.session_state.setdefault('_writer_cache',{})
  if len(cache)>=6 and any(sha(blob) not in cache for blob in (pb,nb,sb)):cache.clear()
  for blob in (pb,nb,sb):
   if sha(blob) not in cache:cache[sha(blob)]=read_all(blob)
  pj,net,std=(cache[sha(x)] for x in (pb,nb,sb))
  if ta['metodo'] not in SHARED_MODES:st.error('Pacote legado: para evitar excluir os efeitos externos da Base, gere novo pacote na aba 07 com uma das duas hipóteses de demais obras e novo plano na aba 08.');return
  _,detail,_=prepare_traffic(original,p,code,ta['metodo'])
  f=st.radio('Custo financeiro FIN_COST',['preserve','fill'],format_func=lambda v:'Manter zero — convenção original' if v=='preserve' else 'Preencher custo financeiro global/km',key='write_fin_'+token)
  network_km=sum(float(r['LENGTH']) for r in require(net,'SECTIONS',('SECT_ID','LENGTH')))
  excel_km=ba['resultado']['extensao_original_km']
  if code=='SC-283':
   st.warning('SC-283: AP6 da planilha original soma 13,53 km e exclui W6 (S3′, 6,37 km). A rede inclui 19,90 km e a medição abrange 19,98 km. Recomenda-se, para teste de orçamento global em todas as cinco seções, conciliar à rede. A planilha da aba 07 ainda conserva sua fórmula original; não confundir os custos unitários.')
   st.warning('A medição 022 fornecida é de 31/03/2023 e não está identificada como final. Custos de supervisão provisórios e abrangência da medição precisam de validação. Manutenção Fresa preservada. Confirme também a identificação de S3/S3′ pelas descrições divergentes.')
  d=st.radio('Denominador para custos unitários',['excel','network'],index=1 if code=='SC-283' else 0,format_func=lambda v:(f'Preservar extensão do Excel ({excel_km:.2f} km)' if v=='excel' else f'Conciliar investimento total à extensão da rede ({network_km:.2f} km)').replace('.',','),key='write_den_'+token)
  ops,audit=build_operations(pj,net,std,plan,ba,pinfo,detail,f,d)
  st.write('Hipótese:',ta['descricao_metodo']);st.write('Custos e extensão:',{k:v for k,v in audit.items() if k.startswith(('custo','extensao','diferenca'))})
  st.markdown('#### Cronogramas individualizados por padrão')
  st.dataframe(audit['cronogramas_individuais'],hide_index=True,use_container_width=True)
  st.caption('Início efetivo conforme relatório original; EFF_YEAR preservado. Confirme a execução até 2026 no HDM-4.')
  st.caption('Alocação dos custos de capital por seção (sem custos de manutenção).')
  st.dataframe(audit['alocacao_por_secao'],hide_index=True,use_container_width=True)
  if code=='SC-283' and d=='excel':st.warning('Usar 13,53 km para distribuir custos sobre 19,90 km aumenta o investimento aplicado em aproximadamente 47%. Somente para teste diagnóstico, não para entrega.')
  st.dataframe(audit['trafego'],hide_index=True,use_container_width=True)
  st.dataframe([{**o,'key':str(o['key'])} for o in ops],hide_index=True,use_container_width=True)
  st.warning('Efeitos das demais obras presentes nas duas alternativas. Confira a data acordada com o fiscal, o VMD e as taxas efetivas na interface do HDM-4. Mapeamento VEH_ID inferido pelas quatro taxas distintas e conferido pela composição original; valide na frota.')
  ck=token+'_'+f+'_'+d
  checks=[st.checkbox(t,key='write_check_'+str(i)+'_'+ck) for i,t in enumerate(['Conferi o ano das demais obras, hipótese de tráfego, categorias VEH_ID, volumes e composição.','Conferi unidade, início original, custos e denominador. Reconheço supervisão provisória.','Usarei exclusivamente uma cópia isolada do workspace e preservarei os originais.','Autorizo gravar somente as cópias para teste preliminar e conferir a importação no HDM-4.'])]
  if code=='SC-283':
   checks.append(st.checkbox('Reconheço que a medição de 2023 não comprova o custo final de 2026, que o escopo e o denominador precisam de validação e que S3/S3′ foram associados por ID. Autorizo apenas teste preliminar.',key='write_scope_283_'+ck))
  if not all(checks):return
  st.download_button('Baixar plano conferido (JSON — sem MDB)',json.dumps({**audit,'operacoes':ops,'sha_originais':{'projeto':sha(pb),'rede':sha(nb),'padroes':sha(sb)}},ensure_ascii=False,indent=2),file_name=f'aba9_{code}_v{VERSION}_{ta["metodo"]}_{f}_{d}_plano_mdb_PRELIMINAR.json',mime='application/json',key='write_plan_download_'+ck)
  if st.button('Gerar e verificar MDBs retificados',key='write_go_'+ck):
   st.session_state.pop('_writer_output',None)
   with st.spinner('Gravando cópias e relendo todas as tabelas…'):
    out_blobs={}
    for role,blob,db in [('projeto',pb,pj),('padroes',sb,std)]:
     ro=[o for o in ops if o['role']==role]; result=write_copy(blob,ro);verify_database(db,read_all(result),ro);out_blobs[role]=result
    audit['sha_originais']={'projeto':sha(pb),'padroes':sha(sb),'rede':sha(nb)};audit['sha_retificados']={**{k:sha(v) for k,v in out_blobs.items()},'rede':sha(nb)};audit['verificacao']='Todas as tabelas de usuário relidas e comparadas; rede idêntica byte a byte.';audit['operacoes']=ops
    out=BytesIO()
    with ZipFile(out,'w',ZIP_DEFLATED) as z:
     z.writestr('MDB/'+cleanpath(pn).rsplit('/',1)[-1],out_blobs['projeto']);z.writestr('MDB/ImprovStds.mdb',out_blobs['padroes']);z.writestr('MDB/'+cleanpath(nn).rsplit('/',1)[-1],nb)
     z.writestr('cronogramas_individuais.csv',csv_data(audit['cronogramas_individuais']));z.writestr('alocacao_custos_por_secao.csv',csv_data(audit['alocacao_por_secao']));z.writestr('auditoria_mdb.json',json.dumps(audit,ensure_ascii=False,indent=2));z.writestr('trafego_mdb_periodos.csv',csv_data(audit['trafego']));z.writestr('alteracoes_mdb.csv',csv_data([{**o,'key':json.dumps(o['key'])} for o in ops],['role','table','key','action','field','old','new']));z.writestr('LEIA-ME.txt','PRELIMINAR. Use uma cópia isolada do workspace HDM-4, com o programa fechado durante a cópia. Importe padrões e projeto pelos comandos próprios do HDM-4; não substitua objects.dat, objects.idx ou RunData.mdb. Rede original incluída para conferência. Antes de importar, confira o separador decimal ponto (.) no intl.cpl do Windows. Confira duração, parcelas, custo, tráfego e horizonte na interface antes de simular. SC-283: verificar medição final, supervisão, extensão, escopo e manutenção Fresa; a planilha integrada conserva a fórmula AP6 original. Não use os resultados como finais sem validação do fiscal.')
    st.session_state['_writer_output']=(ck,out.getvalue())
  saved=st.session_state.get('_writer_output')
  if saved and saved[0]==ck:
   st.success('Cópias geradas e verificadas por releitura. A execução no HDM-4 ainda precisa ser validada.')
   st.download_button('Baixar MDBs retificados e auditoria (.zip)',saved[1],file_name=f'aba9_{code}_v{VERSION}_{ta["metodo"]}_{f}_{d}_MDB_retificados_PRELIMINAR.zip',mime='application/zip',key='write_download_'+ck)
 except Exception as e:st.error('Geração bloqueada: '+str(e))
