"""Project-specific tab content; the shared workspace shell is in workspace_ui.py."""
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
import json, csv, io
from results import parse_xls
from logical import check_study
from core import inventory, label, is_rundata, sha, xlsx_read, parse_pdf, norm
from improvements import read_mdb, check_mdb, PROJECT_TABLES, NETWORK_TABLES, STANDARD_TABLES, inspect_links, export_plan
from catalog import CATALOG

def inspect_inputs(blobs):
 for role in ('projeto','rede','padroes'):check_mdb(blobs[role])
 if len({sha(blobs[r]) for r in ('projeto','rede','padroes')})!=3:raise ValueError('Os três MDBs devem ser distintos.')
 return {r:read_mdb(blobs[r],wanted) for r,wanted in [('projeto',PROJECT_TABLES),('rede',NETWORK_TABLES),('padroes',STANDARD_TABLES)]}

def original_schedule(report,code):
 check_study(report,code)
 active=[]
 for s,l in report['lengths'].items():
  years=sorted(r['ano'] for r in report['records'] if r['secao']==s and r['alternativa']=='PROJETO' and r['capital']>0.01)
  active.append({'secao':s,'extensao_km':l,'inicio_capital':years[0] if years else None,'fim_capital':years[-1] if years else None,'anos_capital':years,'duracao_proposta_ate_2026':2026-years[0]+1 if years and years[0]<=2026 else None})
 return active

def show_onboarding(st,contract,code,ctx,tabs):
 from arvoredo import CODE, profile, validate_budget_inputs, validate_schedule, checked_dbs, traffic_plan, improvement_plan, HASHES, CLASSES, check_db_identity, baseline_gate, REV2_DIFFS, REV2_HASHES
 from budget_ui import show_budget_diagnostic, show_budget_retification
 from traffic import load_budget_package
 from workflow_ui import show_traffic_series, show_schedule_header, show_schedule_evidence
 from budget import prepare_budget, export_budget
 from budget_mapping import MappingRequired
 from mdb_writer import read_all, write_copy, verify_database, apply_expected
 from improvements import csv_data
 from results import show_results
 enabled=code==CODE
 inv=ctx['inv'];names=ctx['names'];blobs=ctx['blobs'];pdf=ctx['pdf'];ql=ctx['ql'];report=ctx['report'];token=ctx['token']
 t1,t2,t3,t4,t5,t6,t7,t8,t9,t10,t11=tabs
 info={'versao':'1.7.6','contrato_bndes':contract,'projeto_codigo':code,'projeto':CATALOG[contract][code],'status':'DIAGNOSTICO_PRELIMINAR','arquivos':{r:{'nome':names[r],'sha256':sha(b)} for r,b in blobs.items()},'inventario':inv}
 with t1:
  st.info('Retificação preliminar de Chapecó–Arvoredo, condicionada à validação dos insumos.' if enabled else 'Perfil de gravação ainda não validado: diagnóstico e comparação disponíveis; bloqueios específicos dentro das abas.')
  st.subheader(CATALOG[contract][code])
  for role,title in [('projeto','Projeto MDB'),('rede','Rede MDB'),('planilha','Planilha original'),('padroes','Padrões MDB'),('medicao','Medição'),('relatorio_original','Relatório original')]:
   st.write(title+':',label(names[role]) if role in names else 'Não anexado')
  with st.expander('Rastreabilidade — nomes e hashes',expanded=False):st.write(info['arquivos'])
  if 'planilha' in blobs:
   try:
    wb=xlsx_read(blobs['planilha']);info['abas_planilha']={k:len(v) for k,v in wb.items()};st.write('Abas e células com valor:',info['abas_planilha'])
    for sheet,values in wb.items():
     with st.expander(sheet):st.dataframe([{'celula':k,'valor':str(v)} for k,v in values.items()],hide_index=True)
   except Exception as e:info['erro_planilha']=str(e);st.warning(str(e))
  if pdf:
   try:
    info['medicao']=parse_pdf(blobs['medicao']);st.write('Contrato / medição:',info['medicao']['contract'],info['medicao']['measurement'],info['medicao']['date'])
   except Exception as e:info['erro_medicao']=str(e);st.warning('Layout de medição ainda não reconhecido: '+str(e))
 wb=None; measurement=None; bp=None; dbs=None; summary=None; budget_zip=None; traffic_ops=None; improvement_ops=None; detail=None; series=None; schedule_rows=None; plan_rows=None; revision=None; revision_evidence=""; baseline_errors=[]
 if 'planilha' in blobs:
  try:wb=xlsx_read(blobs['planilha'])
  except Exception:pass
 if 'medicao' in info:measurement=info['medicao']
 actual_hashes={k:sha(blobs[k]) for k in HASHES if k in blobs}
 if enabled:
  info['comparacao_hashes']=profile(blobs)
  with t1:
   with st.expander('Comparação com os insumos da inspeção de referência'):
    st.dataframe([{'insumo':k,**v} for k,v in info['comparacao_hashes'].items()],hide_index=True)
    st.caption('Hash diferente não bloqueia orçamento. Cada etapa verifica seu próprio conteúdo; MDB com conteúdo divergente exige novo mapeamento.')
 budget_errors=[];mdb_errors=[];schedule_errors=[];traffic_errors=[]
 if not enabled:
  budget_errors.append('Perfil orçamentário ainda não mapeado para este projeto. Envie os pacotes das abas 05 e 08.')
 else:
  try:
   bp=validate_budget_inputs(blobs,wb,measurement,ctx['confirmed'])
   # Test the exporter in memory only: no download or approval is issued here.
   export_budget(blobs['planilha'],bp,measurement,code,None,{'escopo':True,'referencia_monetaria':True,'mapeamento':True,'exportacao':True,'fonte_supervisao':'Teste interno de layout — não constitui aprovação'})
  except MappingRequired:pass
  except KeyError as e:budget_errors.append('Orçamento: campo/célula '+str(e)+' ausente ou sem valor cacheado. Confira a planilha original e recalcule/salve no Excel se necessário.');bp=None
  except Exception as e:budget_errors.append('Orçamento: '+str(e));bp=None
  if info.get('erro_planilha'):budget_errors.append('Planilha: '+info['erro_planilha'])
  if info.get('erro_medicao'):budget_errors.append('Medição: '+info['erro_medicao'])
 # Inspection is cached by MDB hash, not by selected filename; only read after explicit confirmation.
 if ctx['confirmed'] and all(k in blobs for k in ('projeto','rede','padroes')):
  with t1:
   inspect_ok=st.checkbox('Confirmo a correspondência dos três MDBs originais. Inspecionar em modo somente leitura.',key='inspect_'+token+'_'+''.join(sha(blobs[k]) for k in ('projeto','rede','padroes')))
   if inspect_ok:
    try:
     ck=tuple(sha(blobs[k]) for k in ('projeto','rede','padroes'));cached=st.session_state.get('_expansion_dbs')
     if not cached or cached[0]!=ck:cached=(ck,inspect_inputs(blobs));st.session_state['_expansion_dbs']=cached
     dbs=cached[1]
     st.success('MDBs inspecionados em modo somente leitura.')
    except Exception as e:st.error(str(e))
 if enabled:
  if not ctx['confirmed']:mdb_errors.append('Confirme a correspondência dos insumos acima.')
  for role in ('projeto','rede','padroes'):
   if role not in blobs:mdb_errors.append('Anexe o MDB: '+role)
  if not dbs:mdb_errors.append('Execute a inspeção somente leitura na aba 01.')
  else:
   try:
    checked_dbs(dbs)
    revision=check_db_identity(dbs)
    info['revisao_mdb']=revision
    with t1:
     if revision=='referencia_2':
      info['divergencias_referencia']=REV2_DIFFS
      st.warning('Segunda inspeção reconhecida. Tráfego e rede iguais; mudança na manutenção de referência. Planejamento preliminar liberado após confirmação; gravação exige nova simulação original na aba 04.')
      st.dataframe(REV2_DIFFS,hide_index=True,use_container_width=True)
     ref_hashes=REV2_HASHES if revision=='referencia_2' else HASHES
     if any(actual_hashes[k]!=ref_hashes[k] for k in ('projeto','rede','padroes')) or revision=='referencia_2':
      st.caption('As tabelas não incluídas na inspeção não puderam ser comparadas historicamente.')
      msg=('Confirmo que os três MDBs correspondem à segunda inspeção do estudo original, sem retificação; estou ciente das diferenças registradas.' if revision=='referencia_2' else 'Confirmo que o MDB com hash diferente é uma reexportação dos mesmos originais, sem mudanças de conteúdo nas tabelas não inspecionadas.')
      if not st.checkbox(msg,key='b2reexport_'+token+revision+''.join(actual_hashes[k] for k in ('projeto','rede','padroes'))):mdb_errors.append('Aba 01: confirme a revisão dos MDBs originais.')
     else:st.success('Perfil MDB compatível com a inspeção de referência.')
   except Exception as e:mdb_errors.append(str(e))
  if wb is None:traffic_errors.append('Planilha original de tráfego não lida.')
 with t2:
  budget_valid=show_budget_diagnostic(st,bp,measurement,code,budget_errors)
  with st.expander('Dados originais para conferência',expanded=False):
   if measurement:st.dataframe(measurement['rows'],hide_index=True,use_container_width=True)
   if wb and 'orcamento' in wb:st.dataframe([{'celula':k,'valor':str(v)} for k,v in wb['orcamento'].items()],hide_index=True,use_container_width=True)
  if budget_valid:st.caption('Avance à aba 06; não é necessário validar o relatório de custos nem os MDBs para esta etapa.')
 with t3:
  st.subheader('Diagnóstico do tráfego')
  if enabled and not mdb_errors and wb:
   try:
    _,comparison,_=traffic_plan(dbs,wb,'mdb');st.dataframe(comparison,hide_index=True,use_container_width=True)
   except Exception as e:traffic_errors.append(str(e))
  for reason in mdb_errors+traffic_errors:st.warning(reason)
  with st.expander('Dados originais de tráfego — Excel e MDB',expanded=False):
   if wb and 'taxas de crescimento e vmd' in wb:st.dataframe([{'celula':k,'valor':str(v)} for k,v in wb['taxas de crescimento e vmd'].items()],hide_index=True,use_container_width=True)
   if dbs:
    for table in ('Prj_divPeriods','Prj_sectPeriodsDiv','Prj_sectPeriodsDivVals'):st.write(table);st.dataframe(dbs['projeto']['tables'].get(table,{}).get('rows',[]),hide_index=True,use_container_width=True)
  if enabled:st.warning('Confira a comparação de abertura Excel × MDB acima. Preserve a Base e as mudanças futuras de taxa; escolha a fonte de abertura na aba 07 após conferência com o fiscal.')
 with t4:
  show_schedule_header(st)
  if report:
   try:
    r=parse_xls(blobs['relatorio_original'],'agency');schedule=original_schedule(r,code)
    if enabled:validate_schedule(r,schedule)
    info['relatorio_original']={k:r[k] for k in ('study','date','sensitivity','years','lengths','sha256')};info['cronograma_capital_original']=schedule;schedule_rows=schedule
    show_schedule_evidence(st,schedule)
   except Exception as e:info['erro_relatorio_original']=str(e);schedule_errors.append('Relatório original não validado: '+str(e));st.warning(schedule_errors[-1])
  else:schedule_errors.append('Anexe o relatório de custos original na aba 04.');st.info(schedule_errors[-1])
  if schedule_rows:st.success('Cronograma original conferido por seção. A confirmação individual da terceira faixa ocorre na aba 08.')
  if revision=='referencia_2':
   st.warning('MIN_INTVL da manutenção rotineira (padrão 2) mudou de 0 para 1. O relatório anterior não comprova a BASE atual. Execute novamente o original, sem retificar, e anexe o relatório desta execução na aba 04.')
   revision_evidence='Metadados extraídos automaticamente: '+str(info.get('relatorio_original',{}))
   rev_ok=st.checkbox('Confirmei no HDM-4 a rede vinculada, o cenário Base Sensitivity e os padrões de manutenção atuais. O relatório anexado foi gerado com estes originais antes da retificação.',key='rev2_report_ok_'+token+''.join(actual_hashes.get(k,'') for k in ('projeto','rede','padroes','relatorio_original')))
   baseline_errors=baseline_gate(revision,actual_hashes.get('relatorio_original'),rev_ok,revision_evidence)
   for reason in baseline_errors:st.warning(reason)
   info['referencia_revisada']={'fonte':revision_evidence,'confirmada':rev_ok,'bloqueios':baseline_errors}

 with t5:
  st.caption('Diagnóstico dos arquivos selecionados. Não confirma mapeamento nem executa alterações.')
  info['bloqueios']={'orcamento':budget_errors if budget_errors else ([] if budget_valid else ['Conciliação não aprovada']), 'mdb':mdb_errors,'trafego':traffic_errors,'cronograma':schedule_errors,'referencia_original':baseline_errors}
  out=BytesIO()
  with ZipFile(out,'w',ZIP_DEFLATED) as zz:
   zz.writestr('diagnostico.json',json.dumps(info,ensure_ascii=False,indent=2))
   if 'planilha' in blobs and 'abas_planilha' in info:zz.writestr('planilha_valores_cache.json',json.dumps(xlsx_read(blobs['planilha']),ensure_ascii=False,indent=2))
   if 'cronograma_capital_original' in info:zz.writestr('cronograma_capital_original.json',json.dumps(info['cronograma_capital_original'],ensure_ascii=False,indent=2))
  st.download_button('Baixar diagnóstico (.zip)',out.getvalue(),file_name=f'aba5_{code}_diagnostico.zip',mime='application/zip',key='new_diag_'+token)
 with t6:
  prepared=show_budget_retification(st,bp,measurement,code,blobs.get('planilha'),token,budget_errors or (() if budget_valid else ('Conciliação do orçamento não aprovada na aba 02.',)))
  if prepared:
   book,ba,bcsv,budget_zip=prepared;summary=ba['resultado']
 with t7:
  st.subheader('Retificação das taxas de crescimento e VMD — '+CATALOG[contract][code])
  if not enabled:st.info('Perfil de tráfego ainda não mapeado. Envie diagnóstico e inspeção.')
  elif mdb_errors or traffic_errors:
   for reason in mdb_errors+traffic_errors:st.error(reason)
  else:
   st.caption('Retificação de tráfego independente da etapa de orçamento; para exportar o pacote integrado, confirme ou carregue o orçamento.')
   budget_source=st.radio('Origem do orçamento já retificado',['Usar orçamento gerado na aba 06 desta sessão','Carregar pacote ZIP da aba 06'],key='b2budgetsource_'+token)
   if budget_source.startswith('Carregar'):
    budget_zip=None;summary=None
    uploaded=st.file_uploader('Pacote de retificação do orçamento (.zip)',type='zip',key='b2loadbudget_'+token)
    if uploaded and budget_valid:
     try:
      _,ba,_=load_budget_package(uploaded.getvalue(),blobs['planilha'],bp,measurement,code);budget_zip=uploaded.getvalue();summary=ba['resultado'];st.success('Orçamento identificado e conciliado com os insumos ativos.')
     except Exception as e:st.error('Pacote de orçamento: '+str(e))
   if not budget_zip:st.info('Para exportar o pacote integrado, complete as confirmações da aba 06 ou carregue seu ZIP.')
   st.warning('Proposta: manter Base 2026/2030 intacta, igualar Projeto à Base em 2026, inserir abertura em 2027 e preservar evento original do Projeto em 2031. Confira as eventuais diferenças entre MDB e Excel; confirme a fonte e a manutenção das âncoras futuras.')
   source=st.selectbox('Fonte da abertura original em 2026',[None,'mdb','excel'],format_func=lambda v:{None:'Não definida','mdb':'MDB original (reproduzir tráfego efetivamente cadastrado)','excel':'Excel original (usar projeção de abertura da planilha)'}[v],key='b2trafsource_'+token)
   if source:
    try:
     traffic_ops,detail,series=traffic_plan(dbs,wb,source);st.dataframe(detail,hide_index=True,use_container_width=True)
     show_traffic_series(st,series,token)
     st.caption('Projeção dos períodos MDB a partir de 2026; não é tráfego efetivamente simulado. A série de 2023–2025 permanece original, não reconstruída. A planilha Excel de tráfego original não é alterada nesta versão.')
     traffic_ok=st.checkbox('Conferi fonte, categorias VEH_ID (0 VC2, 1 VC1, 2 ON, 3 VL), composição e preservação dos eventos futuros; aprovo a hipótese preliminar.',key='b2trafok_'+token+source)
     if traffic_ok and budget_zip:
      out=BytesIO()
      with ZipFile(out,'w',ZIP_DEFLATED) as zz:
       with ZipFile(BytesIO(budget_zip)) as bz:
        for n in bz.namelist():zz.writestr(n,bz.read(n))
       zz.writestr('auditoria_trafego.json',json.dumps({'projeto':CATALOG[contract][code],'efeitos':2027,'conclusao':2026,'fonte':source,'revisao_mdb':revision,'sha_originais':actual_hashes,'observacao':'CSV de tráfego previsto, Excel somente orçamento; período 2026–2035'},ensure_ascii=False,indent=2));zz.writestr('trafego_anual_base_projeto.csv',csv_data(series));zz.writestr('trafego_2027_por_classe.csv',csv_data(detail));zz.writestr('operacoes_trafego.json',json.dumps(traffic_ops,ensure_ascii=False,indent=2))
      st.download_button('Baixar orçamento e plano de tráfego',out.getvalue(),file_name=f'aba7_{code}_orcamento_trafego_PRELIMINAR.zip',key='b2trafzip_'+token)
     if not traffic_ok:traffic_ops=None
    except Exception as e:traffic_ops=None;st.error(str(e))
 with t8:
  st.subheader('08 — Retificar Improvements | '+CATALOG[contract][code])
  if not dbs:st.info('Inspecione os três MDBs na aba 01.')
  else:
   for r,db in dbs.items():
    with st.expander(r+' — tabelas'):
     st.write(db['catalog'])
     for name,t in db['tables'].items():st.write(name);st.dataframe(t['rows'],hide_index=True)
   link_info={}
   try:
    pr,links,std=inspect_links(dbs['projeto'],dbs['padroes'],dbs['rede']);st.write('Análise original',pr);st.dataframe(links,hide_index=True);link_info={'analise_original':pr,'vinculos':links}
   except Exception as e:st.warning('Vínculos ainda não mapeados: '+str(e))
   plan={**info,**link_info,'status':'INSPECAO_SOMENTE_LEITURA','sha_mdb_projeto':dbs['projeto']['sha256'],'sha_mdb_rede':dbs['rede']['sha256'],'sha_mdb_improvements':dbs['padroes']['sha256'],'padroes':[],'alteracoes_propostas':[]}
   st.download_button('Baixar inspeção MDB (.zip)',export_plan(plan,dbs),file_name=f'aba8_{code}_inspecao_mdb.zip',mime='application/zip',key='new_mdb_'+token)
   if enabled and (mdb_errors or not budget_zip or not schedule_rows):
    for reason in mdb_errors+([] if budget_zip else ['Orçamento: confirme ou carregue a aba 06 na aba 07.'])+schedule_errors:st.warning(reason)
   if enabled and not mdb_errors and budget_zip and schedule_rows:
    st.warning('S1: início efetivo 2024; S2: 2023. S2′ possui duas intervenções: restauração e terceira faixa. O relatório de capital agregado por seção não comprova o início efetivo individual da terceira faixa. Verifique no HDM-4. A alocação preserva a proporção original dos dois padrões sobre a S2′, sem duplicar o orçamento.')
    lane=st.selectbox('Início efetivo confirmado — terceira faixa',[None,2025,2026],key='b2lane_'+token);maint=st.selectbox('Manutenção Projeto cadastrada em 2026',[None,'preservar','postergar'],format_func=lambda v:{None:'Não definida','preservar':'Preservar 2026 (intervenção independente)','postergar':'Transferir manutenção pós-obra para 2027'}[v],key='b2maint_'+token);evidence='Premissas selecionadas na interface; sem justificativa textual; relatório e hashes registrados na auditoria.'
    if lane and maint:
     try:
      improvement_ops,plan_rows=improvement_plan(dbs,summary,{'0':2024,'1':2023,'2':2023,'3':lane},maint);st.dataframe(plan_rows,hide_index=True);st.caption('Confirme que os padrões em S2′ podem ter execução sobreposta e que o custo unitário é por km. FIN_COST original não é zero: atualiza-se o custo financeiro e econômico.')
      if st.checkbox('Conferi cronogramas, escopo, custos por km, partilha S2′ e manutenção; autorizo plano preliminar.',key='b2impok_'+token+actual_hashes.get('relatorio_original','')+str(lane)+maint+sha(json.dumps(summary,sort_keys=True).encode())+sha(evidence.encode())):
       out=BytesIO()
       with ZipFile(out,'w',ZIP_DEFLATED) as zz:zz.writestr('cronogramas_individuais.csv',csv_data(plan_rows));zz.writestr('operacoes_improvements.json',json.dumps(improvement_ops,ensure_ascii=False,indent=2));zz.writestr('auditoria_improvements.json',json.dumps({'status':'PLANO_PRELIMINAR','fonte':evidence,'manutencao':maint,'sha_originais':actual_hashes,'hashes_referencia':HASHES,'custos':summary},ensure_ascii=False,indent=2))
       st.download_button('Baixar plano dos Improvements',out.getvalue(),file_name=f'aba8_{code}_improvements_PRELIMINAR.zip',key='b2impzip_'+token)
      else:improvement_ops=None
     except Exception as e:improvement_ops=None;st.error(str(e))
 with t9:
  st.subheader('09 — Gerar MDBs retificados | '+CATALOG[contract][code])
  if not enabled:st.warning('Perfil ainda não validado para este projeto. Exporte diagnóstico da aba 05 e inspeção da aba 08. Nenhum MDB será alterado.')
  elif mdb_errors or schedule_errors or baseline_errors or not (budget_zip and traffic_ops and improvement_ops):
   for reason in mdb_errors+schedule_errors+baseline_errors+([] if budget_zip else ['Aba 06/07: orçamento não aprovado ou carregado.'])+([] if traffic_ops else ['Aba 07: tráfego não aprovado.'])+([] if improvement_ops else ['Aba 08: plano dos Improvements não aprovado.']):st.error(reason)
   st.caption('A gravação depende da validação de cada etapa. Reexportações com hash novo exigem correspondência do catálogo e das tabelas inspecionadas e confirmação explícita na aba 01.')
  else:
   ops=traffic_ops+improvement_ops;st.dataframe([{**o,'key':str(o['key'])} for o in ops],hide_index=True);st.warning('Teste preliminar em workspace isolado. WorkStds.mdb contém manutenção e padrões de outros projetos; serão preservados, mas não importe todo o arquivo em workspace compartilhado. Verifique o separador decimal ponto no intl.cpl.')
   opkey=sha(json.dumps({'ops':ops,'hashes':actual_hashes,'custos':summary,'fonte':evidence,'referencia_revisada':info.get('referencia_revisada'),'manutencao':maint,'trafego':source},sort_keys=True).encode());auth=st.checkbox('Confirmo a hipótese de tráfego, cronograma e custos e autorizo somente cópias para teste isolado.',key='b2write_'+token+opkey)
   if auth:
    st.download_button('Baixar plano de gravação (JSON)',json.dumps({'status':'PRELIMINAR','sha_originais':actual_hashes,'operacoes':ops,'fonte_cronograma':evidence,'referencia_revisada':info.get('referencia_revisada'),'fonte_trafego':source,'manutencao':maint},ensure_ascii=False,indent=2),file_name=f'aba9_{code}_v176_plano_mdb_PRELIMINAR.json',key='b2plan_'+token)
    if st.button('Gerar e verificar MDBs retificados',key='b2go_'+token+opkey):
     st.session_state.pop('_b2_output',None)
     try:
      checked_dbs(dbs)
      if any(dbs[k]['sha256']!=actual_hashes[k] for k in ('projeto','rede','padroes')):raise ValueError('Inspeção não corresponde aos MDBs ativos.')
      all_dbs={k:read_all(blobs[k]) for k in ('projeto','rede','padroes')}
      # Refuse unknown dependent records before changing period keys.
      for n,t in all_dbs['projeto']['tables'].items():
       if n not in ('Prj_divPeriods','Prj_sectPeriodsDiv','Prj_sectPeriodsDivVals') and 'DIVPD_ID' in t['columns'] and t['rows']:raise ValueError('Dependência adicional de período: '+n)
      result={};audit={'versao':'1.7.6','status':'PRELIMINAR_TESTE_ISOLADO','sha_originais':actual_hashes,'hashes_referencia':REV2_HASHES if revision=='referencia_2' else HASHES,'revisao_mdb':revision,'referencia_revisada':info.get('referencia_revisada'),'fonte_trafego':source,'fonte_cronograma':evidence,'manutencao':maint,'custos':summary,'operacoes':ops}
      for k in ('projeto','padroes'):
       subset=[o for o in ops if o['role']==k];apply_expected(all_dbs[k],subset);result[k]=write_copy(blobs[k],subset);verify_database(all_dbs[k],read_all(result[k]),subset)
      result['rede']=blobs['rede'];audit['sha_retificados']={k:sha(v) for k,v in result.items()};audit['verificacao']='Releitura integral das tabelas; rede preservada byte a byte.'
      out=BytesIO()
      with ZipFile(out,'w',ZIP_DEFLATED) as zz:
       for k,v in result.items():zz.writestr('MDB/'+names[k].replace('\\','/').rsplit('/',1)[-1],v)
       zz.writestr('auditoria_mdb.json',json.dumps(audit,ensure_ascii=False,indent=2));zz.writestr('cronogramas_individuais.csv',csv_data(plan_rows));zz.writestr('trafego_anual_base_projeto.csv',csv_data(series));zz.writestr('LEIA-ME.txt','PRELIMINAR. Importar somente em workspace isolado e conferir períodos 2026/2027/2030/2031, custos de S2 e S2′, duração e manutenção. Não substituir objects.dat nem RunData.mdb. Rodar HDM-4 e comparar resultados na aba 10. WorkStds inclui padrões de manutenção; preservar outros projetos.')
      st.session_state['_b2_output']=(opkey,out.getvalue())
     except Exception as e:st.error('Gravação bloqueada: '+str(e))
    saved=st.session_state.get('_b2_output')
    if saved and saved[0]==opkey:st.success('Cópias gravadas e relidas. Simulação HDM-4 ainda não validada.');st.download_button('Baixar MDBs retificados',saved[1],file_name=f'aba9_{code}_v176_MDB_retificados_PRELIMINAR.zip',key='b2dl_'+token)
 with t10:
  show_results(st,'onboard10_'+code,code)
 with t11:
  from logical168 import show_logical
  show_logical(st,"onboard11",contract,code,ql.getvalue() if ql else None)
