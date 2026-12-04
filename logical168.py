"""2027 indicators: historical cells are never overwritten. Maintenance uses actual complementary runs."""
import io,json,math,re,zipfile,calendar
from itertools import product
from lxml import etree as E
from core import norm,sha,xlsx_read
from logical import PROFILES,CLASSES,ROW_LABELS,require,finite,safe_zip,sheet_xml,Q,dump,traffic_data,traffic_metrics,traffic_cost_check,check_study,csv_out,csv_read
from catalog import CATALOG
from dashboard import load_package,base_checks
from results import parse_xls,description_key
from report_inputs import guided,aggregate
from iri_reports import show_iri
from logical170 import export_integrated, current_rows
from comparison_audit import comparison_id,provenance,session_key,complement_differences,ComplementMismatch,require_active_reference
VERSION='1.7.8.1'
PAVING={'B2_SC-465','B2_SC-156','B3_SC-492'}
VALIDATED={'SC-110':33.39,'SC-283':25.24}
UNITS={'volume':'Veículos','los':'Classe','iri':'m/km','cost':'R$/veíc','speed':'km/h','time':'min','cargo':'%','maintenance':'R$/veículo'}
LABELS={'volume':'Volume anual de tráfego','los':'Nível de serviço','iri':'Índice de irregularidade longitudinal – IRI','cost':'Custo operacional da rota completa','speed':'Velocidade média','time':'Tempo de viagem','cargo':'Percentual de veículos de carga','maintenance':'Custo de manutenção pós-obra'}

def cargo_share(c,t,y,sections=None):
 ss=sections or c['sections'];keys=list(product(ss,CLASSES,[y]));require(all(k in t and 'PROJETO' in t[k] for k in keys),'Tráfego incompleto por seção/classe.')
 weights={k:finite(t[k]['PROJETO'])*c['sections'][k[0]] for k in keys};require(min(weights.values())>=0 and sum(weights.values())>0,'Tráfego inválido.')
 return 100*sum(v for k,v in weights.items() if k[1] in ('VC1','VC2'))/sum(weights.values())

def maintenance_period(code,years=None):
 n=years or (20 if code in PAVING else 10);require(n in (10,20),'Período deve ser 10 ou 20 anos.');return 2027,2026+n

def maintenance_actual(report,t,sections,a,b,days_mode='365'):
 require(a==2027 and b in (2036,2046),'Período pós-obra inválido.');require(set(range(a,b+1))<=set(report['years']),'Horizonte insuficiente: sem extrapolação.')
 require(sections and set(sections)<=set(report['lengths']),'Escopo de manutenção inválido.')
 idx={(r['secao'],r['ano']):r for r in report['records'] if r['alternativa']=='PROJETO'};L=sum(report['lengths'][s] for s in sections);out=[]
 for y in range(a,b+1):
  keys=list(product(sections,CLASSES,[y]));require(all(k in t and 'PROJETO' in t[k] for k in keys),'AADT incompleto em '+str(y))
  ns=[finite(t[k]['PROJETO']) for k in keys];require(min(ns)>=0,'AADT negativo.')
  vmd=sum(n*report['lengths'][k[0]] for k,n in zip(keys,ns))/L;days=366 if days_mode=='calendario' and calendar.isleap(y) else 365
  rec=sum(idx[s,y]['recurrent'] for s in sections);special=sum(idx[s,y]['special'] for s in sections);require(rec>=0 and special>=0,'Manutenção negativa.')
  out.append(dict(ano=y,recorrente=rec,especial=special,vmd_equiv=vmd,dias=days,veiculos=vmd*days))
 total=sum(r['recorrente']+r['especial'] for r in out);n=sum(r['veiculos'] for r in out);require(n>0,'Denominador nulo.')
 return total/n,out

def check_complement(c,r,code):
 check_study(r,code);require(norm(r['study'])==norm(c['study']),'Estudo complementar diferente da aba 10.');require(r['sensitivity']==c.get('sensitivity'),'Cenário complementar diferente.')
 require(r['lengths'].keys()==c['sections'].keys() and all(math.isclose(v,c['sections'][k],abs_tol=1e-6) for k,v in r['lengths'].items()),'Rede complementar diferente.')
 expected_desc=c.get('sources',{}).get('retificado',{}).get('agency',{}).get('descriptions',{})
 if expected_desc:require(set(expected_desc)==set(r['descriptions']) and all(description_key(expected_desc[k])==description_key(v) for k,v in r['descriptions'].items()),'Descrições das seções complementares diferentes da aba 10.')
 require(r['years'][0]==c['years'][0],'Ano inicial alterado.');require(set(c['years'])<=set(r['years']),'Simulação complementar não cobre horizonte original.')
 diagnostic=complement_differences(c,r)
 if diagnostic['divergentes']:raise ComplementMismatch(diagnostic)
 return {'study':r['study'],'dates':[None,r['date']],'years':r['years'],'sections':r['lengths'],'descriptions':r['descriptions'],'sensitivity':r['sensitivity'],'diagnostico_periodo_comum':diagnostic}

def default_scope(code,sections):
 if code=='B2_SC-156':
  from sc156 import TARGETS
  return list(TARGETS) if set(TARGETS)<=set(sections) else []
 if code=='B3_SC-492':return ['S1',"S1'"] if {'S1',"S1'"}<=set(sections) else []
 return list(sections)

def make_rows(c,code,t=None,traffic_source='',iri=None,los=None,maint=None,days='365',sections=None):
 rows=[];ss=sections or list(c['sections']);require(ss and set(ss)<=set(c['sections']),'Escopo inválido.')
 cc={**c,'sections':{s:c['sections'][s] for s in ss}}
 vals={};err='Tráfego indisponível.'
 if t is not None:
  try:
   tm=traffic_metrics(cc,t,'PROJETO',2027,'voc_unit',days);vals.update({k:tm[k] for k in ('volume','speed','time')});vals['cost']=tm['cost_route'];vals['cargo']=cargo_share(cc,t,2027)
  except (ValueError,KeyError) as e:err=str(e)
 vals.update(iri=iri,los=los,maintenance=maint)
 methods={'volume':'Σ(VMD×L)/ΣL × dias','speed':'Σ(VMD×L)/Σ(VMD×L/v)','time':'60×ΣL/v equivalente','cost':'Σ(VMD×L×VOC)/Σ(VMD×L) × ΣL; Real','cargo':'100×Σ(L×VMD carga)/Σ(L×VMD total)','iri':'Σ(IRI×L)/ΣL','los':'Valor informado; não recalculado','maintenance':'Σ(recurrent+special em R$)/Σ(VMD equivalente×dias); sem capital'}
 for k,u in UNITS.items():
  v=vals.get(k);status='PENDENTE' if v is None else 'CALCULADO_PRELIMINAR';src=traffic_source if k in ('volume','speed','time','cost','cargo') else 'Relatório complementar HDM-4' if k in ('iri','maintenance') else 'Informação manual'
  if k=='cargo' and v is not None and code in VALIDATED and abs(v-VALIDATED[code])<0.005 and set(ss)==set(c['sections']):status='COINCIDE_COM_VALOR_VALIDADO_ISMAEL_03/12/2026'
  rows.append(dict(indicador=k,descricao=LABELS[k],unidade=u,valor=v,status=status,metodo=methods[k],fonte=src,pendencia=(err if k in ('volume','speed','time','cost','cargo') else 'Insumo complementar ausente') if v is None else ''))
 return rows

def export_sheet(raw,code,rows):
 """Append explicit 2027 block to right of old layouts; never overwrite historical units or cells."""
 sheet=PROFILES[code][0];require(sheet in xlsx_read(raw),'Aba individual não localizada: '+sheet)
 with safe_zip(raw) as z:
  wb,path,root=sheet_xml(z,sheet);sd=root.find(Q('sheetData'));allcells={c.get('r'):c for c in sd.iter(Q('c'))}
  def colnum(s):
   n=0
   for a in re.match('[A-Z]+',s).group():n=n*26+ord(a)-64
   return n
  def colname(n):
   s=''
   while n:n,r=divmod(n-1,26);s=chr(65+r)+s
   return s
  data=xlsx_read(raw)[sheet];existing=[k for k,v in data.items() if v in ('Indicadores retificados — 2027 (v1.6.8)','Indicadores retificados — 2027 (v1.6.9)')];require(len(existing)<=1,'Bloco 2027 duplicado.')
  # If a model explicitly has the 2027 column and matching units, fill those cells too, never replace formulas.
  header=next((i for i in range(1,5) if norm(data.get('C'+str(i),''))=='indicadores'),None)
  require(header is not None,'Cabeçalho de indicadores não reconhecido.')
  target=[re.match('[A-Z]+',k).group() for k,v in data.items() if re.fullmatch('[A-Z]+'+str(header),k) and str(v).strip() in ('2027','2027.0','Situação PROJETO - 2027','Situação PROJETO — 2027')]
  def put(addr,v):
   if v is None:return
   cell=allcells.get(addr);rownum=int(re.search(r'\d+$',addr).group())
   if cell is None:
    row=next((r for r in sd if r.get('r')==str(rownum)),None)
    if row is None:row=E.SubElement(sd,Q('row'),r=str(rownum))
    cell=E.SubElement(row,Q('c'),r=addr);allcells[addr]=cell
    ordered=sorted([n for n in row if n.tag==Q('c')],key=lambda n:colnum(n.get('r')))
    for n in ordered:row.remove(n);row.append(n)
   require(cell.find(Q('f')) is None,'Fórmula protegida: '+addr)
   for n in list(cell):
    if n.tag in (Q('v'),Q('is')):cell.remove(n)
   if isinstance(v,str):cell.set('t','inlineStr');E.SubElement(E.SubElement(cell,Q('is')),Q('t')).text=v
   else:cell.attrib.pop('t',None);E.SubElement(cell,Q('v')).text=str(finite(v))
  start=colnum(existing[0]) if existing else max(map(colnum,allcells))+2
  cols=[colname(start+i) for i in range(5)];put(cols[0]+'1','Indicadores retificados — 2027 (v1.6.9)')
  for col,v in zip(cols,['Indicador','Unidade','Valor 2027','Situação','Método']):put(col+'2',v)
  for i,r in enumerate(rows,3):
   for col,v in zip(cols,[r['descricao'],r['unidade'],r['valor'] if r['valor'] is not None else 'Pendente',r['status'],r['metodo']]):put(col+str(i),v)
  if len(target)==1:
   for r in rows:
    if r['valor'] is None:continue
    for k,v in data.items():
     if not re.fullmatch(r'C\d+',k):continue
     y=int(k[1:]);label=norm(v);metric=r['indicador'];prefix=ROW_LABELS.get(metric,'')
     matches=label.startswith(prefix) if prefix else ('veiculos de carga' in label and metric=='cargo')
     if not matches:continue
     u=norm(data.get('D'+str(y),'')).replace(' ','');accepted={'cost':('r$/veic','r$/veiculo'),'maintenance':('r$/veiculo','r$/(veic.dia)'),'cargo':('%',),'time':('minutos','min'),'speed':('km/h',),'volume':('veiculos',),'iri':('m/km',),'los':('classe',)}
     if metric not in accepted or u not in accepted[metric]:continue
     addr=target[0]+str(y);cell=allcells.get(addr)
     if cell is not None and cell.find(Q('f')) is not None:continue
     # Excel percentage styles use fractions. For blank/unformatted target use displayed percentage points.
     value=r['valor']
     if metric=='cargo' and cell is not None and 'xl/styles.xml' in z.namelist():
      styles=E.fromstring(z.read('xl/styles.xml'));xfs=styles.find(Q('cellXfs'));sid=int(cell.get('s','0'));fmt=int(xfs[sid].get('numFmtId','0'));custom=styles.find(Q('numFmts'));formatcode=next((n.get('formatCode','') for n in custom if int(n.get('numFmtId'))==fmt),'') if custom is not None else ''
      if fmt in (9,10) or '%' in formatcode:value/=100
     put(addr,value)
  # Extend sheet dimension without shrinking existing range.
  dim=root.find(Q('dimension'));last=max(int(re.search(r'\d+$',k).group()) for k in allcells);right=colname(max(map(colnum,allcells)))
  if dim is not None:dim.set('ref','A1:'+right+str(last))
  cpr=wb.find(Q('calcPr'))
  if cpr is not None:cpr.set('fullCalcOnLoad','1')
  out=io.BytesIO()
  with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as dest:
   for f in z.infolist():dest.writestr(f,dump(root) if f.filename==path else dump(wb) if f.filename=='xl/workbook.xml' else z.read(f.filename))
  return out.getvalue()

def horizon_operation(db,code,end):
 rr=db['tables']['Project']['rows'];require(len(rr)==1,'MDB deve conter um único projeto.');r=rr[0];check_study({'study':r['NAME']},code);old=int(float(r['END_YEAR']));require(old<end and end in (2036,2046),'Horizonte já suficiente ou inválido.')
 key={'NAME':r['NAME']};return {'role':'projeto','table':'Project','key':key,'action':'UPDATE','field':'END_YEAR','old':r['END_YEAR'],'new':str(end)}

def show_logical(st,scope='standalone11',contract=None,code=None,template=None,measurement=None):
 st.subheader('11 — Quadros Lógicos Individuais | indicadores 2026 e 2027')
 st.caption('Preserva as referências históricas. Memória de cálculo automática; nenhuma justificativa textual obrigatória.')
 if contract is None:contract=st.selectbox('Contrato BNDES',list(CATALOG),key=scope+'_contract')
 if code is None:code=st.selectbox('Projeto',list(CATALOG[contract]),format_func=lambda k:CATALOG[contract][k],key=scope+'_code_'+contract)
 key=scope+'_'+code;sessionkey='ql170_consolidado_'+contract
 u=st.file_uploader('Modelo Excel original ou consolidado (.xlsx)',type='xlsx',key=key+'_template');raw=u.getvalue() if u else template
 if raw is None:return
 if st.session_state.get(sessionkey):
  if st.button('Limpar consolidação desta sessão (não altera arquivos baixados)',key=key+'_clear'):
   st.session_state.pop(sessionkey,None);st.session_state.pop(sessionkey+'_audits',None)
  elif st.checkbox('Continuar no Excel consolidado desta sessão',value=not bool(u),key=key+'_consolidate'):
   raw=st.session_state[sessionkey]
 active=st.session_state.get(session_key(code)) if scope!='standalone11' else None
 mode=st.radio('Referência da comparação',['Usar comparação ativa da aba 10','Importar ZIP da aba 10'],index=0 if active else 1,key=key+'_cmp_mode177')
 if mode=='Usar comparação ativa da aba 10':
  if not active:st.info('Complete uma comparação válida na aba 10 ou selecione Importar ZIP.');return
  cmp_raw=active
 else:
  cp=st.file_uploader('ZIP da aba 10 — comparação original × retificado',type='zip',key=key+'_cmp177')
  if not cp:return
  cmp_raw=cp.getvalue()
 try:
  c=load_package(cmp_raw);check_study(c,code);require(2027 in c['years'],'2027 ausente na simulação.')
  cid=comparison_id(c);token=key+'_'+cid
  require_active_reference(c,load_package(active) if active else None)
  if not active:st.warning('Comparação por ZIP, sem comparação ativa da aba 10 nesta tela. Confira a identificação dos relatórios abaixo.')
  if code=='B2_SC-156':
   from sc156 import validate_retified_capital
   validate_retified_capital(c)
  st.write('Estudo:',c['study'],'| horizonte:',c['years'][0],c['years'][-1]);st.caption('Identificador da comparação: '+cid)
  with st.expander('Relatórios de referência da aba 11 (SHA-256)',expanded=False):st.dataframe(provenance(c),hide_index=True,use_container_width=True)
  st.dataframe(base_checks(c),hide_index=True)
  if c['flags']:st.warning('Alertas da comparação: '+' | '.join(c['flags']))
  if any(r['Registros divergentes'] for r in base_checks(c)):st.warning('A alternativa BASE diverge; resultados ainda preliminares.')
  st.markdown('**Escopo dos indicadores**');ss=st.multiselect('Seções da rota avaliada (excluir rotas alternativas não integrantes da obra)',list(c['sections']),default=default_scope(code,c['sections']),key=token+'_sections');require(ss,'Selecione o escopo da rota.')
  st.caption(f'Extensão selecionada: {sum(c["sections"][s] for s in ss):.3f} km | {len(ss)} de {len(c["sections"])} seções.')
  if code in ('B2_SC-156','B3_SC-492') or set(ss)!=set(c['sections']):
   st.warning('Rede inclui rotas adicionais: confirme a extensão e as seções da obra, evitando dupla contagem de rotas.')
   require(st.checkbox('Escopo físico da rota conferido',key=token+'_scope_'+sha(str(ss).encode())),'Selecione e confira o escopo físico antes de calcular.')
  typ=st.radio('Dados de tráfego',['ZIP aba 07 — projeção','Relatório XLS AADT efetivo','CSV AADT efetivo','Sem tráfego'],index=1,key=token+'_type');t=None;src='';meta={};days='365'
  if typ=='Relatório XLS AADT efetivo':
   x=guided(st,c,'aadt',token+'_aadt');
   if x:t,meta=x;src=meta['arquivo']+' | '+meta['sha256']
  elif typ!='Sem tráfego':
   planned=typ.startswith('ZIP');f=st.file_uploader('Dados de tráfego',type='zip' if planned else 'csv',key=token+'_traffic_'+typ)
   if not planned:st.download_button('Modelo CSV AADT',csv_out([dict(secao=s,classe=k,ano=y,vmd_base='',vmd_projeto='') for s,k,y in product(c['sections'],CLASSES,c['years'])]),'aba11_modelo_aadt.csv',key=token+'_csv')
   if f:
    try:t=traffic_data(f.getvalue(),c,code,planned);src=typ+' | '+f.name+' | '+sha(f.getvalue())
    except (ValueError,KeyError) as e:st.warning('Tráfego pendente: '+str(e)+' Selecione Relatório XLS AADT efetivo para continuar.')
  if t is not None and code=='B2_SC-156':
   from sc156 import verify_opening
   try:verify_opening(t)
   except ValueError as e:st.error(str(e));t=None
  if t is not None:
   try:st.dataframe([traffic_cost_check({**c,'sections':{s:c['sections'][s] for s in ss}},t,'PROJETO',2027)],hide_index=True)
   except (ValueError,KeyError) as e:st.warning(str(e))
  st.markdown('**IRI e nível de serviço**');iri=None;los=None;iri_meta=None
  try:
   x=show_iri(st,c,ss,token,allow_partial=code in PAVING)
   if x:iri,iri_meta=x
  except Exception as e:st.warning('IRI pendente: '+str(e))
  if iri is None and st.checkbox('Informar IRI de 2027 extraído do gráfico por seção',key=token+'_iri_manual'):
   vals={s:st.number_input('IRI '+s+' (m/km)',min_value=0.0,value=None,step=0.1,key=token+'_iri_'+s) for s in ss}
   if all(v is not None for v in vals.values()):
    iri=sum(vals[s]*c['sections'][s] for s in ss)/sum(c['sections'][s] for s in ss);iri_meta={'tipo':'valores informados pelo operador, não extraídos automaticamente','valores_por_secao':vals}
  los=st.selectbox('Nível de serviço 2027 (opcional, resultado externo)',[None,*'ABCDEF'],key=token+'_los')
  st.markdown('**Manutenção pós-obra**');n=st.radio('Vida útil de projeto',[10,20],index=int(code in PAVING),format_func=lambda v:f'{v} anos',key=token+'_life');a,b=maintenance_period(code,n);st.info(f'Período: {a}–{b}. Horizonte da execução retificada: {c["years"][-1]}.');needs_extension=b>c['years'][-1]
  if not needs_extension:st.success('Horizonte suficiente: use os custos anuais da própria execução retificada da aba 10. Não gere MDB complementar.')
  if needs_extension:
   with st.expander('Gerar cópia complementar do Project MDB (somente horizonte)',expanded=False):
    f=st.file_uploader('Project MDB retificado, já validado no HDM-4',type='mdb',key=token+'_mdb');st.warning('Use workspace isolado. Confira validade das taxas futuras, manutenção e efeitos de fim do horizonte. A cópia não substitui a análise econômica.')
    if f and st.checkbox('Project MDB corresponde à execução retificada da aba 10; preservar configuração e conferir taxas futuras',key=token+'_mdbok_'+sha(f.getvalue())) and st.button('Gerar MDB complementar',key=token+'_gen'):
     from mdb_writer import read_all,write_copy,verify_database
     blob=f.getvalue();st.session_state.pop(token+'_horizon',None)
     try:
      db=read_all(blob);op=horizon_operation(db,code,b);pr=db['tables']['Project']['rows'][0]
      require(norm(pr['NAME'])==norm(c['study']),'O nome do Project MDB não corresponde ao estudo da aba 10.')
      require(int(float(pr['START_YEAR']))==c['years'][0] and int(float(op['old']))==c['years'][-1],'O Project MDB não tem o horizonte do estudo da aba 10.')
      result=write_copy(blob,[op]);verify_database(db,read_all(result),[op]);st.session_state[token+'_horizon']=(sha(blob),b,result,op)
      st.success('Cópia complementar gravada e relida. Confira o horizonte no HDM-4 antes de simular.')
     except Exception as e:st.error('MDB complementar não gerado: '+str(e));st.info('Alternativa: em workspace isolado, ajuste manualmente o período de análise para terminar em '+str(b)+'.')
    saved=st.session_state.get(token+'_horizon')
    if f and saved and saved[:2]==(sha(f.getvalue()),b):st.download_button('Baixar Project MDB complementar',saved[2],file_name=f'aba11_{code}_manutencao_{b}.mdb',key=token+'_horizondl');st.json(saved[3])
  maint=None;annual=[];mmeta=None;mdiag=None;emission_reference=None;maintenance_reason="Relatório de custos e AADT do período de manutenção não informados."
  f=st.file_uploader(('Custos anuais da simulação complementar' if needs_extension else 'Custos anuais da execução retificada')+' — Road Agency and User Cost Streams (Undiscounted) (.xls)',type='xls',key=token+'_mcost_'+str(b))
  if f:
   try:
    report=parse_xls(f.getvalue(),'agency');reference=c['sources']['retificado']['agency'];st.dataframe([{'origem':'Referência aba 10','arquivo':reference.get('arquivo'),'sha256':reference['sha256'],'horizonte':str(c['years'][0])+'–'+str(c['years'][-1])},{'origem':'Arquivo carregado','arquivo':f.name,'sha256':sha(f.getvalue()),'horizonte':str(report['years'][0])+'–'+str(report['years'][-1])}],hide_index=True);cc=check_complement(c,report,code);require(b<=cc['years'][-1],'Horizonte complementar insuficiente.');st.success(f"Período comum compatível: {cc['diagnostico_periodo_comum']['comparados']} valores conferidos.");emission_reference={**cc,'custos_sha256':sha(f.getvalue()),'custos_arquivo':f.name};x=guided(st,cc,'aadt',token+'_maadt_'+sha(f.getvalue()))
    if not x:maintenance_reason='AADT da execução correspondente ausente.'
    if x:
     tt,tm=x
     if code=='B2_SC-156':
      from sc156 import verify_opening
      verify_opening(tt)
     maint,annual=maintenance_actual(report,tt,ss,a,b);mmeta={'custos_sha256':sha(f.getvalue()),'custos_arquivo':f.name,'trafego':tm,'data':report['date'],'periodo':[a,b],'referencia_sha256':reference['sha256'],'diagnostico_periodo_comum':cc['diagnostico_periodo_comum']};st.dataframe(annual,hide_index=True);st.metric('Manutenção por passagem equivalente',f'R$ {maint:.5f}')
   except ComplementMismatch as e:
    maintenance_reason=str(e);st.warning('Manutenção pendente: '+str(e));d=e.diagnostic;mdiag={'referencia_sha256':reference['sha256'],'complementar_sha256':sha(f.getvalue()),'complementar_arquivo':f.name,**d};st.dataframe(d['linhas'],hide_index=True,use_container_width=True);st.download_button('Baixar diagnóstico completo das divergências (.csv)',csv_out(d['linhas']),file_name=f'aba11_{code}_divergencias_periodo_comum.csv',key=token+'_diff_'+sha(f.getvalue()));st.caption('Valores em R$; tolerância preservada: R$ 2 ou relativa de 1e-6. Confira o ZIP de referência, Work Standards e a execução retificada. Não foi calculada manutenção com estes custos.')
   except Exception as e:maintenance_reason=str(e);st.warning('Manutenção pendente: '+str(e))
  rr=make_rows(c,code,t,src,iri,los,maint,days,ss)
  if maint is None:next(r for r in rr if r['indicador']=='maintenance')['pendencia']=maintenance_reason
  if iri_meta and iri_meta.get('tipo')=='IRI por seção — relatório tabular':
   next(r for r in rr if r['indicador']=='iri').update(fonte=' | '.join(a['arquivo']+' | '+a['sha256'] for a in iri_meta['arquivos']))
  if iri_meta and iri_meta.get('tipo','').startswith('valores informados'):
   next(r for r in rr if r['indicador']=='iri').update(fonte='Valores informados pelo operador',status='INFORMADO_PRELIMINAR')
  if los is not None:next(r for r in rr if r['indicador']=='los')['status']='INFORMADO_PRELIMINAR'
  if mmeta:
   next(r for r in rr if r['indicador']=='maintenance').update(fonte=mmeta['custos_arquivo']+' | '+mmeta['custos_sha256']+' | AADT: '+str(mmeta['trafego'].get('arquivo','relatório complementar'))+' | '+str(a)+'–'+str(b))
  co2meta=None;co2_reason='Relatório de emissões não informado.';co2_unit=None
  with st.expander('Emissões de CO₂ — relatório complementar opcional',expanded=False):
   try:
    from emissions_reports import emission_years,check_emission_overlap
    d=xlsx_read(raw)[PROFILES[code][0]];rows=[int(k[1:]) for k,v in d.items() if re.fullmatch(r'C\d+',k) and norm(v).startswith('emissao de co2')]
    if rows:
     row=rows[0];unit=str(d['D'+str(row)]);co2_unit=unit;description=' '.join(str(v) for k,v in d.items() if re.fullmatch(r'[I-Z]+{0}'.format(row),k) and isinstance(v,str))
     years_co2=emission_years(d.get('E'+str(row),''),description,a,b);scope_co2={**c,'sections':{s:c['sections'][s] for s in ss}}
     st.caption(f'Período exigido pelo Quadro Lógico: {years_co2[0]}–{years_co2[-1]}. Exporte Emissions Summary da execução retificada da aba 10.')
     x=guided(st,c,'co2',token+'_co2')
     if x:
      vals,meta0=x;co2meta={'relatorio_retificado':meta0,'escopo':ss,'periodo':years_co2,'alternativa':'PROJETO','co2_2027_t':aggregate(vals,scope_co2,'co2',meta0['unidade'],'PROJETO',[2027],'Toneladas')}
      st.metric('CO₂ anual em 2027 (t/ano)',f"{co2meta['co2_2027_t']:.2f}");st.caption('Valor anual diagnóstico; o Quadro Lógico pode exigir o total acumulado.')
      if norm(unit)!='toneladas':raise ValueError('O modelo exige '+unit+'; este relatório fornece CO₂, não CO₂e. Indicador não preenchido.')
      if not set(years_co2)<=set(c['years']):
       require(emission_reference is not None and set(years_co2)<=set(emission_reference['years']),'Para o acumulado, valide os custos anuais da simulação complementar acima e carregue seu Emissions Summary.')
       st.markdown('**Emissões da simulação complementar (horizonte integral)**');xx=guided(st,emission_reference,'co2',token+'_co2_comp_'+emission_reference['custos_sha256'])
       require(xx is not None,'Carregue o Emissions Summary da mesma execução complementar de manutenção.')
       vv,mm=xx;co2meta['relatorio_complementar']=mm;co2meta['custos_complementares_sha256']=emission_reference['custos_sha256'];co2meta['registros_comuns_conferidos']=check_emission_overlap(vals,meta0['unidade'],vv,mm['unidade']);vals,meta0=vv,mm
      val=aggregate(vals,scope_co2 if set(years_co2)<=set(c['years']) else {**scope_co2,'years':emission_reference['years']},'co2',meta0['unidade'],'PROJETO',years_co2,unit)
      co2meta.update(unidade_quadro=unit,valor_quadro=val);st.metric('CO₂ do período — toneladas',f'{val:.2f}');rr.append(dict(indicador='co2',descricao='Emissões de CO₂ '+str(years_co2[0])+'–'+str(years_co2[-1]),unidade=unit,valor=val,status='CALCULADO_PRELIMINAR',metodo='Soma de massa anual por seção e ano; alternativa PROJETO; período '+str(years_co2[0])+'–'+str(years_co2[-1]),fonte=meta0['arquivo']+' | '+meta0['sha256'],pendencia=''))
   except Exception as e:
    co2_reason=str(e);st.warning('CO₂ pendente: '+str(e))
    if co2meta is not None:co2meta['pendencia']=str(e)
  if co2_unit is not None and not any(r['indicador']=='co2' for r in rr):
   rr.append(dict(indicador='co2',descricao='Emissões de CO₂ — período pós-obra',unidade=co2_unit,valor=None,status='PENDENTE',metodo='Soma de massa anual por seção e ano; sem extrapolação ou conversão CO₂e presumida.',fonte='',pendencia=co2_reason))
  current=current_rows(c,t,src,ss)
  from fiscal_ui import show_iss
  iss_now,iss_final,iss_meta=show_iss(st,xlsx_read(raw)[PROFILES[code][0]],token+'_iss_'+sha(raw),sha(raw),measurement)
  current.extend(iss_now);rr.extend(iss_final)
  pending=[{'ano':year,'indicador':r['descricao'],'motivo':r['pendencia']} for year,items in ((2026,current),(2027,rr)) for r in items if r['valor'] is None]
  if pending:
   with st.expander('Checklist de indicadores pendentes',expanded=False):st.dataframe(pending,hide_index=True)
  st.markdown('**Situação Atual — 2026 (estimativas de tráfego e dados fiscais)**')
  st.dataframe(current,hide_index=True)
  st.caption('Volume e participação de carga estimados para 2026 na alternativa PROJETO retificada, antes da abertura. Não são contagens de campo. Outros dados de 2026 dependem de insumos externos.')
  st.markdown('**Situação PROJETO — 2027**')
  st.dataframe(rr,hide_index=True)
  st.caption('Exportação integrada ao Quadro Lógico: colunas 2026 e 2027 antes de Fontes. Colunas históricas preservadas; nos modelos BNDES 2/3, situação atual sem ano explícito permanece separada. Memória de cálculo e auditoria em abas próprias; QL Geral não recalculado.')
  if any(r['valor'] is not None for r in rr+current):
   result=export_integrated(raw,code,rr,current);audit={'versao':VERSION,'status':'PRELIMINAR','projeto_codigo':code,'sha_modelo':sha(raw),'sha_saida':sha(result),'sha_comparacao':sha(cmp_raw),'id_comparacao':cid,'relatorios_referencia':provenance(c),'escopo':ss,'periodo':[a,b],'trafego':src,'iri':iri_meta,'co2':co2meta,'iss':iss_meta,'manutencao':mmeta,'diagnostico_manutencao':mdiag,'indicadores':rr,'indicadores_2026':current,'memoria_manutencao':annual}
   out=io.BytesIO();name=f'aba11_{contract.replace(" ","")}_Quadros_Logicos_2026_2027_PRELIMINAR.xlsx'
   with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:z.writestr(name,result);z.writestr('auditoria_quadro_logico.json',json.dumps(audit,ensure_ascii=False,indent=2));z.writestr('indicadores.csv',csv_out([{**r,'ano':2027} for r in rr]));z.writestr('indicadores_2026.csv',csv_out([{**r,'ano':2026} for r in current]));z.writestr('manutencao_anual.csv',csv_out(annual) if annual else '');z.writestr('iss_memoria.json',json.dumps(iss_meta,ensure_ascii=False,indent=2)) if iss_meta else None
   if iss_meta and iss_meta.get('periodos'):
    details=[row for period in iss_meta['periodos'].values() for row in period.get('detalhes',[])]
    if details:
     with zipfile.ZipFile(out,'a',zipfile.ZIP_DEFLATED) as z:z.writestr('iss_por_municipio_contrato.csv',csv_out(details))
   if st.button('Incorporar este projeto ao Excel consolidado da sessão',key=token+'_save'):
    st.session_state[sessionkey]=result;audits=dict(st.session_state.get(sessionkey+'_audits',{}));audits[code]=audit;st.session_state[sessionkey+'_audits']=audits;st.success('Projeto incorporado. Selecione o próximo projeto do mesmo contrato.')
   if st.session_state.get(sessionkey):
    allzip=io.BytesIO()
    with zipfile.ZipFile(allzip,'w',zipfile.ZIP_DEFLATED) as z:
     z.writestr(name,st.session_state[sessionkey]);z.writestr('auditoria_projetos_sessao.json',json.dumps(st.session_state.get(sessionkey+'_audits',{}),ensure_ascii=False,indent=2))
    st.download_button('Baixar consolidado do contrato + auditorias da sessão',allzip.getvalue(),file_name=f"aba11_{contract.replace(chr(32),chr(95))}_consolidado_v1781.zip",key=token+'_allzip')
   st.download_button('Baixar Excel atualizado (.xlsx)',result,file_name=name,key=token+'_dl');st.download_button('Baixar Excel + memória de cálculo (.zip)',out.getvalue(),file_name=f'aba11_{code}_v178_Quadro_Logico_PRELIMINAR.zip',key=token+'_zip')
 except Exception as e:st.error('Quadro Lógico: '+str(e))
