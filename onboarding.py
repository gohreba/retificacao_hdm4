"""Read-only intake for projects not yet mapped; never assumes the BNDES 1 layouts."""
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

def show_onboarding(st,contract,code):
 from arvoredo import CODE, profile, budget_profile, traffic_plan, improvement_plan, HASHES, CLASSES
 from budget import prepare_budget, export_budget
 from mdb_writer import read_all, write_copy, verify_database, apply_expected
 from improvements import csv_data
 from results import show_results
 enabled=code==CODE
 st.sidebar.markdown('**Conclusão: 2026 | Efeitos: 2027**')
 st.info('Fluxo completo de 11 abas. '+('Chapecó–Arvoredo: retificação preliminar condicionada aos insumos inspecionados e às confirmações de tráfego, custos e cronograma.' if enabled else 'Perfil de gravação ainda não validado: diagnóstico e comparação disponíveis; bloqueios específicos dentro das abas.'))
 z=st.file_uploader('Workspace '+contract+' (.zip, opcional se anexar separadamente)',type='zip',key='new_zip_'+code)
 raw=z.getvalue() if z else None;token=code+'_'+(sha(raw) if raw else 'manual')
 try:inv=inventory(raw) if raw else {'mdb':[],'xlsx':[],'workspace':[],'names':[]}
 except Exception as e:st.error(str(e));return
 st.dataframe([{'arquivo':label(n)} for n in inv['mdb']+inv['xlsx']+inv['workspace']],hide_index=True)
 names={};blobs={}
 for role,title,ext in [('projeto','Project MDB','mdb'),('rede','Road Network MDB','mdb'),('padroes','Improvement Standards MDB','mdb'),('planilha','Dados de Projeto HDM original','xlsx')]:
  opts=[n for n in inv[ext] if not is_rundata(n)]
  choice=st.selectbox(title+' no ZIP',[None]+opts,format_func=lambda x:label(x) if x else 'Não selecionado',key='new_select_'+role+token)
  up=st.file_uploader('Ou anexar '+title,type=ext,key='new_upload_'+role+token)
  if up:
   if is_rundata(up.name):st.error('RunData.mdb não é exportação de projeto, rede ou padrões.');continue
   names[role]=up.name;blobs[role]=up.getvalue()
  elif choice:
   with ZipFile(BytesIO(raw)) as zz:blobs[role]=zz.read(choice)
   names[role]=choice
 pdf=st.file_uploader('Medição SICOP da obra (.pdf)',type='pdf',key='new_pdf_'+token)
 ql=st.file_uploader('Quadro Lógico (modelo de saída, opcional)',type='xlsx',key='new_ql_'+token)
 if pdf:names['medicao']=pdf.name;blobs['medicao']=pdf.getvalue()
 if ql:names['quadro_logico']=ql.name;blobs['quadro_logico']=ql.getvalue()
 report=st.file_uploader('Relatório ORIGINAL — Road Agency and User Cost Streams (Undiscounted) (.xls)',type='xls',key='new_report_'+token)
 if report:names['relatorio_original']=report.name;blobs['relatorio_original']=report.getvalue()
 required=('projeto','rede','padroes','planilha','medicao','relatorio_original')
 st.dataframe([{'insumo':r,'situacao':'Recebido (a validar)' if r in blobs else 'Pendente'} for r in required],hide_index=True)
 st.progress(sum(r in blobs for r in required)/len(required))
 t1,t2,t3,t4,t5,t6,t7,t8,t9,t10,t11=st.tabs(['01 • Inventário','02 • Orçamento','03 • Tráfego','04 • Cronograma','05 • Auditoria','06 • Retificar orçamento','07 • Retificar tráfego','08 • Retificar Improvements','09 • Gerar MDBs','10 • Comparar resultados','11 • Quadros Lógicos'])
 info={'versao':'1.6.2','contrato_bndes':contract,'projeto_codigo':code,'projeto':CATALOG[contract][code],'status':'DIAGNOSTICO_PRELIMINAR','arquivos':{r:{'nome':names[r],'sha256':sha(b)} for r,b in blobs.items()},'inventario':inv}
 with t1:
  st.write(info['arquivos'])
  if 'planilha' in blobs:
   try:
    wb=xlsx_read(blobs['planilha']);info['abas_planilha']={k:len(v) for k,v in wb.items()};st.write('Abas e células com valor:',info['abas_planilha'])
    for sheet,values in wb.items():
     with st.expander(sheet):st.dataframe([{'celula':k,'valor':str(v)} for k,v in values.items()],hide_index=True)
   except Exception as e:info['erro_planilha']=str(e);st.warning(str(e))
  if pdf:
   try:info['medicao']=parse_pdf(blobs['medicao']);st.write(info['medicao'])
   except Exception as e:info['erro_medicao']=str(e);st.warning('Layout de medição ainda não reconhecido: '+str(e))
 wb=None; measurement=None; bp=None; dbs=None; summary=None; budget_zip=None; traffic_ops=None; improvement_ops=None; detail=None; series=None; schedule_rows=None; plan_rows=None
 if 'planilha' in blobs:
  try:wb=xlsx_read(blobs['planilha'])
  except Exception:pass
 if 'medicao' in info:measurement=info['medicao']
 ready=False
 if enabled:
  try:profile(blobs);ready=True
  except Exception as e:st.warning(str(e))
 # Inspection is cached by MDB hash, not by selected filename; only read after explicit confirmation.
 if all(k in blobs for k in ('projeto','rede','padroes')):
  with t1:
   inspect_ok=st.checkbox('Confirmo a correspondência dos três MDBs originais. Inspecionar em modo somente leitura.',key='inspect_'+token+'_'+''.join(sha(blobs[k]) for k in ('projeto','rede','padroes')))
   if inspect_ok:
    try:
     ck=tuple(sha(blobs[k]) for k in ('projeto','rede','padroes'));cached=st.session_state.get('_expansion_dbs')
     if not cached or cached[0]!=ck:cached=(ck,inspect_inputs(blobs));st.session_state['_expansion_dbs']=cached
     dbs=cached[1]
     st.success('MDBs inspecionados em modo somente leitura.')
    except Exception as e:st.error(str(e))
 with t2:
  st.subheader('Diagnóstico do orçamento')
  if measurement:st.dataframe(measurement['rows'],hide_index=True);st.write('Contrato / medição',measurement['contract'],measurement['measurement'],measurement['date'],'| total',measurement['total'])
  if wb and 'orcamento' in wb:st.dataframe([{'celula':k,'valor':str(v)} for k,v in wb['orcamento'].items()],hide_index=True)
  if ready and wb and measurement:
   try:bp=budget_profile(wb,measurement);mapped,summary0=prepare_budget(bp,measurement,code);st.dataframe(mapped,hide_index=True);st.write(summary0)
   except Exception as e:st.error(str(e))
  else:st.info('A retificação do orçamento exige perfil validado e os insumos originais correspondentes.')
 with t3:
  st.subheader('Diagnóstico do tráfego')
  if wb and 'taxas de crescimento e vmd' in wb:st.dataframe([{'celula':k,'valor':str(v)} for k,v in wb['taxas de crescimento e vmd'].items()],hide_index=True)
  if dbs:
   for table in ('Prj_divPeriods','Prj_sectPeriodsDiv','Prj_sectPeriodsDivVals'):st.write(table);st.dataframe(dbs['projeto']['tables'].get(table,{}).get('rows',[]),hide_index=True)
  if enabled:st.warning('Projeto 2026: S2/S2′ = 5.951 no MDB e 5.828 no Excel. Base 2026 = 5.805. Preserve a Base e as mudanças futuras de taxa; escolha a fonte de abertura na aba 07 após conferência com o fiscal.')
 with t4:
  st.caption('Anos com capital positivo observado por seção. Não confundir com EFF_YEAR ou início efetivo de cada padrão; revisar os vínculos e intervenções intermediárias.')
  if report:
   try:
    r=parse_xls(blobs['relatorio_original'],'agency');schedule=original_schedule(r,code)
    info['relatorio_original']={k:r[k] for k in ('study','date','sensitivity','years','lengths','sha256')};info['cronograma_capital_original']=schedule;schedule_rows=schedule
    st.dataframe(schedule,hide_index=True)
   except Exception as e:info['erro_relatorio_original']=str(e);st.warning('Relatório original não validado: '+str(e))
  else:st.info('Anexe o relatório de custos original acima.')
 with t5:
  st.caption('Diagnóstico dos arquivos selecionados. Não confirma mapeamento nem executa alterações.')
  out=BytesIO()
  with ZipFile(out,'w',ZIP_DEFLATED) as zz:
   zz.writestr('diagnostico.json',json.dumps(info,ensure_ascii=False,indent=2))
   if 'planilha' in blobs and 'abas_planilha' in info:zz.writestr('planilha_valores_cache.json',json.dumps(xlsx_read(blobs['planilha']),ensure_ascii=False,indent=2))
   if 'cronograma_capital_original' in info:zz.writestr('cronograma_capital_original.json',json.dumps(info['cronograma_capital_original'],ensure_ascii=False,indent=2))
  st.download_button('Baixar diagnóstico (.zip)',out.getvalue(),file_name=f'aba5_{code}_diagnostico.zip',mime='application/zip',key='new_diag_'+token)
 with t6:
  st.subheader('Retificar orçamento')
  if not bp:st.info('Aguardando validação específica do layout e medição na aba 02.')
  else:
   st.warning('Medição 044 final da obra; supervisão original provisória, salvo atualização documental. Extensão da rede 12,88 km, medição 12,89 km.')
   sm=st.radio('Supervisão',['Manter original — provisório','Informar medição'],key='b2sup_'+token);sup=None;supsrc='Valor original provisório'
   if sm.startswith('Informar'):
    sup=st.number_input('Valor acumulado antes do fator original',min_value=0.,value=float(bp['supervision_original']),key='b2supval_'+token);supsrc=st.text_input('Fonte da supervisão',key='b2supsrc_'+token)
   mapped,summary=prepare_budget(bp,measurement,code,sup);st.dataframe(mapped,hide_index=True);st.write(summary)
   approvals={k:st.checkbox(v,key='b2bud_'+k+token) for k,v in [('escopo','Confirmo escopo da medição e extensão da rede.'),('referencia_monetaria','Confirmo referência monetária e fatores originais.'),('mapeamento','Confirmo correspondência dos grupos, inclusive OAC e OAE.'),('exportacao','Autorizo cópia preliminar do orçamento.')]};approvals['fonte_supervisao']=supsrc
   if all(approvals[k] for k in ('escopo','referencia_monetaria','mapeamento','exportacao')) and supsrc.strip():
    try:
     book,ba=export_budget(blobs['planilha'],bp,measurement,code,sup,approvals)
     out=BytesIO()
     with ZipFile(out,'w',ZIP_DEFLATED) as zz:zz.writestr('Dados_de_Projeto_Orcamento.xlsx',book);zz.writestr('auditoria_orcamento.json',json.dumps(ba,ensure_ascii=False,indent=2));zz.writestr('grupos_retificados.csv',csv_data(mapped))
     budget_zip=out.getvalue();st.download_button('Baixar planilha de orçamento retificada',book,file_name=f'aba6_{code}_Dados_de_Projeto_Orcamento_PRELIMINAR.xlsx',key='b2book_'+token);st.download_button('Baixar pacote de orçamento',budget_zip,file_name=f'aba6_{code}_orcamento_PRELIMINAR.zip',key='b2budzip_'+token)
    except Exception as e:st.error('Exportação do Excel bloqueada: '+str(e))
 with t7:
  st.subheader('Retificar tráfego')
  if not ready or not dbs:st.info('Inspecione os MDBs na aba 01 e valide os insumos. Nenhuma hipótese de outro projeto será aplicada automaticamente.')
  else:
   st.warning('Proposta: manter Base 2026/2030 intacta, igualar Projeto à Base em 2026, inserir abertura em 2027 e preservar evento original do Projeto em 2031. O MDB e o Excel divergem em S2/S2′; confirme a fonte e a manutenção das âncoras futuras.')
   source=st.selectbox('Fonte da abertura original em 2026',[None,'mdb','excel'],format_func=lambda v:{None:'Não definida','mdb':'MDB original (reproduzir tráfego efetivamente cadastrado)','excel':'Excel original (usar projeção de abertura da planilha)'}[v],key='b2trafsource_'+token)
   if source:
    try:
     traffic_ops,detail,series=traffic_plan(dbs,wb,source);st.dataframe(detail,hide_index=True);st.dataframe(series,hide_index=True)
     sec=st.selectbox('Seção para gráfico',['S1','S2',"S2'"],key='b2trafsec_'+token);chart=[{'ano':y,'Base':sum(r['vmd_base'] for r in series if r['secao']==sec and r['ano']==y),'Projeto':sum(r['vmd_projeto'] for r in series if r['secao']==sec and r['ano']==y)} for y in range(2026,2036)];st.line_chart(chart,x='ano',y=['Base','Projeto'])
     st.caption('Projeção dos períodos MDB a partir de 2026; não é tráfego efetivamente simulado. A série de 2023–2025 permanece original, não reconstruída. A planilha Excel de tráfego original não é alterada nesta versão.')
     traffic_ok=st.checkbox('Conferi fonte, categorias VEH_ID (0 VC2, 1 VC1, 2 ON, 3 VL), composição e preservação dos eventos futuros; aprovo a hipótese preliminar.',key='b2trafok_'+token+source)
     if traffic_ok and budget_zip:
      out=BytesIO()
      with ZipFile(out,'w',ZIP_DEFLATED) as zz:
       with ZipFile(BytesIO(budget_zip)) as bz:
        for n in bz.namelist():zz.writestr(n,bz.read(n))
       zz.writestr('auditoria_trafego.json',json.dumps({'projeto':CATALOG[contract][code],'efeitos':2027,'conclusao':2026,'fonte':source,'sha_originais':HASHES,'observacao':'CSV de tráfego previsto, Excel somente orçamento; período 2026–2035'},ensure_ascii=False,indent=2));zz.writestr('trafego_anual_base_projeto.csv',csv_data(series));zz.writestr('trafego_2027_por_classe.csv',csv_data(detail));zz.writestr('operacoes_trafego.json',json.dumps(traffic_ops,ensure_ascii=False,indent=2))
      st.download_button('Baixar orçamento e plano de tráfego',out.getvalue(),file_name=f'aba7_{code}_orcamento_trafego_PRELIMINAR.zip',key='b2trafzip_'+token)
     if not traffic_ok:traffic_ops=None
    except Exception as e:traffic_ops=None;st.error(str(e))
 with t8:
  st.subheader('Retificar Improvements — inspeção e planejamento')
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
   if enabled and ready and budget_zip and schedule_rows:
    st.warning('S1: início efetivo 2024; S2: 2023. S2′ possui duas intervenções: restauração e terceira faixa. O relatório de capital agregado por seção não comprova o início efetivo individual da terceira faixa. Verifique no HDM-4. A alocação preserva a proporção original dos dois padrões sobre a S2′, sem duplicar o orçamento.')
    lane=st.selectbox('Início efetivo confirmado — terceira faixa',[None,2025,2026],key='b2lane_'+token);maint=st.selectbox('Manutenção Projeto cadastrada em 2026',[None,'preservar','postergar'],format_func=lambda v:{None:'Não definida','preservar':'Preservar 2026 (intervenção independente)','postergar':'Transferir manutenção pós-obra para 2027'}[v],key='b2maint_'+token);evidence=st.text_input('Fonte da confirmação dos inícios e manutenção',key='b2evidence_'+token)
    if lane and maint and evidence.strip():
     try:
      improvement_ops,plan_rows=improvement_plan(dbs,summary,{'0':2024,'1':2023,'2':2023,'3':lane},maint);st.dataframe(plan_rows,hide_index=True);st.caption('Confirme que os padrões em S2′ podem ter execução sobreposta e que o custo unitário é por km. FIN_COST original não é zero: atualiza-se o custo financeiro e econômico.')
      if st.checkbox('Conferi cronogramas, escopo, custos por km, partilha S2′ e manutenção; autorizo plano preliminar.',key='b2impok_'+token+str(lane)+maint):
       out=BytesIO()
       with ZipFile(out,'w',ZIP_DEFLATED) as zz:zz.writestr('cronogramas_individuais.csv',csv_data(plan_rows));zz.writestr('operacoes_improvements.json',json.dumps(improvement_ops,ensure_ascii=False,indent=2));zz.writestr('auditoria_improvements.json',json.dumps({'status':'PLANO_PRELIMINAR','fonte':evidence,'manutencao':maint,'sha_originais':HASHES,'custos':summary},ensure_ascii=False,indent=2))
       st.download_button('Baixar plano dos Improvements',out.getvalue(),file_name=f'aba8_{code}_improvements_PRELIMINAR.zip',key='b2impzip_'+token)
      else:improvement_ops=None
     except Exception as e:improvement_ops=None;st.error(str(e))
 with t9:
  st.subheader('Gerar MDBs retificados')
  if not enabled:st.warning('Perfil ainda não validado para este projeto. Exporte diagnóstico da aba 05 e inspeção da aba 08. Nenhum MDB será alterado.')
  elif not (ready and budget_zip and traffic_ops and improvement_ops):st.info('Complete e confirme as abas 01, 06, 07 e 08 nesta sessão; a gravação não usa pacotes de outro projeto.')
  else:
   ops=traffic_ops+improvement_ops;st.dataframe([{**o,'key':str(o['key'])} for o in ops],hide_index=True);st.warning('Teste preliminar em workspace isolado. WorkStds.mdb contém manutenção e padrões de outros projetos; serão preservados, mas não importe todo o arquivo em workspace compartilhado. Verifique o separador decimal ponto no intl.cpl.')
   opkey=sha(json.dumps(ops,sort_keys=True).encode());auth=st.checkbox('Confirmo a hipótese de tráfego, cronograma e custos e autorizo somente cópias para teste isolado.',key='b2write_'+token+opkey)
   if auth:
    st.download_button('Baixar plano de gravação (JSON)',json.dumps({'status':'PRELIMINAR','sha_originais':HASHES,'operacoes':ops,'fonte_cronograma':evidence,'fonte_trafego':source,'manutencao':maint},ensure_ascii=False,indent=2),file_name=f'aba9_{code}_v162_plano_mdb_PRELIMINAR.json',key='b2plan_'+token)
    if st.button('Gerar e verificar MDBs retificados',key='b2go_'+token+opkey):
     st.session_state.pop('_b2_output',None)
     try:
      all_dbs={k:read_all(blobs[k]) for k in ('projeto','rede','padroes')}
      # Refuse unknown dependent records before changing period keys.
      for n,t in all_dbs['projeto']['tables'].items():
       if n not in ('Prj_divPeriods','Prj_sectPeriodsDiv','Prj_sectPeriodsDivVals') and 'DIVPD_ID' in t['columns'] and t['rows']:raise ValueError('Dependência adicional de período: '+n)
      result={};audit={'versao':'1.6.2','status':'PRELIMINAR_TESTE_ISOLADO','sha_originais':HASHES,'fonte_trafego':source,'fonte_cronograma':evidence,'manutencao':maint,'custos':summary,'operacoes':ops}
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
    if saved and saved[0]==opkey:st.success('Cópias gravadas e relidas. Simulação HDM-4 ainda não validada.');st.download_button('Baixar MDBs retificados',saved[1],file_name=f'aba9_{code}_v162_MDB_retificados_PRELIMINAR.zip',key='b2dl_'+token)
 with t10:
  show_results(st,'onboard10_'+code)
 with t11:
  from logical import show_logical
  show_logical(st,"onboard11",contract,code,ql.getvalue() if ql else None)
