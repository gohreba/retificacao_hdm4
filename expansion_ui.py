"""Shared workspace tabs for six additional inspected profiles (preliminary)."""
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
import json
from core import sha,xlsx_read,parse_pdf,norm
from budget import export_budget,prepare_budget
from budget_mapping import MappingRequired
from budget_ui import show_budget_diagnostic,show_budget_retification
from traffic import load_budget_package
from improvements import rows,inspect_links,export_plan,csv_data
from mdb_writer import read_all,write_copy,apply_expected,verify_database
from results import parse_xls,show_results
from workflow_ui import show_schedule_header,show_schedule_evidence,show_traffic_series
from expansion import PROFILES,budget_profile,checked_dbs,check_schedule,traffic_plan,improvement_plan,normal_traffic_diagnostic
from onboarding import inspect_inputs

def dump(x):return json.dumps(x,ensure_ascii=False,indent=2)
def pack(items):
 out=BytesIO()
 with ZipFile(out,'w',ZIP_DEFLATED) as z:
  for k,v in items.items():z.writestr(k,v)
 return out.getvalue()
def show_expansion(st,contract,code,ctx,tabs):
 p=PROFILES[code];blobs=ctx['blobs'];names=ctx['names'];token=ctx['token'];hashes={k:sha(v) for k,v in blobs.items()};t1,t2,t3,t4,t5,t6,t7,t8,t9,t10,t11=tabs
 info={'versao':'1.7.8.1','contrato_bndes':contract,'projeto_codigo':code,'projeto':p['name'],'arquivos':{k:{'nome':names[k],'sha256':v} for k,v in hashes.items()},'status':'PRELIMINAR','perfil':p}
 wb=m=dbs=bp=report=schedule=None;be=[];de=[];se=[];te=[];ie=[];budget_zip=None;summary=None;ba=None;traffic_ops=None;improvement_ops=None;series=[];plan=[];source='';evidence='';maint=None;traffic_ok=False
 with t1:
  st.subheader('Inventário — '+p['name']);st.write('Contrato esperado de obra:',p['contract']);st.write('Horizonte original:',p['years']);st.write('Extensão de rede (km):',round(sum(p['lengths'].values()),3),'| Extensão dos Improvements existentes (km):',round(sum(p['lengths'][s] for s in p['targets']),3));st.dataframe([{'secao':s,'km':v,'intervencao_vinculada':s in p['targets']} for s,v in p['lengths'].items()],hide_index=True)
  with st.expander('Rastreabilidade — nomes e hashes'):st.write(info['arquivos'])
  if not ctx['confirmed']:de.append('Confirme os insumos no painel acima.')
  elif not all(k in blobs for k in ('projeto','rede','padroes')):de.append('Anexe os três MDBs originais.')
  elif st.checkbox('Confirmo a correspondência dos três MDBs originais. Inspecionar em modo somente leitura.',key='inspect_exp_'+token):
   try:
    ck=tuple(hashes[k] for k in ('projeto','rede','padroes'));cache=st.session_state.get('_exp166_dbs')
    if not cache or cache[0]!=ck:cache=(ck,inspect_inputs(blobs));st.session_state['_exp166_dbs']=cache
    dbs=cache[1];checked_dbs(code,dbs)
    if code=='B2_SC-156':
     from sc156 import EXTRA,validate_extra
     from improvements import read_mdb
     if 'projeto_complementar' not in dbs:dbs['projeto_complementar']=read_mdb(blobs['projeto'],EXTRA)
     st.dataframe([{'secao':s,'padrao':n['NEWSECT_ID'],'inicio':l['START_YEAR']} for s,n,l in validate_extra(dbs)],hide_index=True)
     st.caption('10 seções existentes + 2 de construção nova; escopo de intervenção 21,11 km (16,10 + 5,01).')
    st.success('Conteúdo das tabelas inspecionadas reconhecido.')
    if any(hashes[k]!=p['hashes'][k] for k in ('projeto','rede','padroes')) and not st.checkbox('Confirmo a reexportação dos mesmos originais; tabelas não inspecionadas não foram alteradas.',key='exp_reexport_'+token):de.append('Confirme a reexportação na aba 01.')
   except Exception as e:de.append(str(e))
  else:de.append('Execute a inspeção na aba 01.')
  for e in de:st.warning(e)
 try:
  wb=xlsx_read(blobs['planilha']);m=parse_pdf(blobs['medicao']);info['medicao']=m
  if not ctx['confirmed']:raise ValueError('Confirme os insumos.')
  bp=budget_profile(code,wb,m,hashes['planilha'])
  prepare_budget(bp,m,code)
  # In-memory exporter validates actual formulas/layout before enabling the user workflow.
  export_budget(blobs['planilha'],bp,m,code,None,dict(escopo=True,referencia_monetaria=True,mapeamento=True,exportacao=True))
 except MappingRequired:pass # decisão de conciliação na aba 06, não um bloqueio de layout
 except Exception as e:be.append('Orçamento: '+str(e))
 with t2:
  bv=show_budget_diagnostic(st,bp,m,code,be)
  if code=='B2_SC-156':st.caption('Contrato de obra CT-040/2022. Confira B1/C2, C11 e escopo 23,47 km SICOP × 21,11 km das intervenções modeladas.')
  if code=='B3_SC-492':st.caption('Se os grupos de aquisição RR, EAI, AMP e AB não estiverem discriminados, utilize a conciliação dinâmica da aba 06. Não presumir sua incorporação à Pavimentação.')
  if code=='B3_SC-305':st.warning('A correspondência Instalações e Trabalhos → Infraestrutura é proposta; confirme a equivalência antes de aprovar o mapeamento.')
  if code=='B3_SC-120':st.warning('Cabeçalho B2 indica CT-346/2022, C3 indicava CT-346/2023 na inspeção. Corrija apenas a identificação após confirmação documental. Confirme também a diferença de extensão SICOP × modelada.')
  with st.expander('Dados originais para conferência'):
   if m:st.dataframe(m['rows'],hide_index=True)
   if wb:st.dataframe([{'celula':k,'valor':str(v)} for k,v in wb.get('orcamento',{}).items()],hide_index=True)
 with t3:
  st.subheader('Diagnóstico do tráfego')
  if dbs:
   periods=rows(dbs['projeto'],'Prj_divPeriods');st.write('Períodos de desvio ativos:',len(periods))
   if periods:st.dataframe(periods,hide_index=True)
   else:st.info('Sem períodos de desvio cadastrados no Project MDB. Isso não significa ausência de tráfego normal. A aba 07 preservará a configuração original; não serão criados desvios automaticamente.')
   st.subheader('Tráfego original da rede — diagnóstico somente leitura')
   diagnostic=normal_traffic_diagnostic(dbs)
   if diagnostic['sections']:st.dataframe(diagnostic['sections'],hide_index=True,use_container_width=True)
   if diagnostic['traffic']:st.dataframe(diagnostic['traffic'],hide_index=True,use_container_width=True)
   st.caption('A tabela SECTIONS e os totais classificados de TRAFFIC são mostrados separadamente. SEC_ID numérico de TRAFFIC é mantido sem presumir vínculo posicional com SECT_ID de SECTIONS; dados de cadastro, não AADT simulado.')
   if code=='B3_SC-305':
    st.warning('SC-305: a planilha original distingue 2026 sem obra e com obra, mas o Project MDB inspecionado não contém períodos de desvio. Confira o AADT efetivamente simulado e valide a hipótese antes de criar novos eventos. Os nomes internos existentes são preservados; versões legadas só são aceitas se os vínculos e o conteúdo corresponderem.')
   if wb:
    with st.expander('Planilha original — Taxas de crescimento e VMD'):
     cells=wb.get('taxas de crescimento e vmd',{});st.dataframe([{'celula':k,'valor':str(v)} for k,v in cells.items()],hide_index=True,use_container_width=True)
   with st.expander('Tabelas de desvio originais'):
    for n in ('Prj_sectPeriodsDiv','Prj_sectPeriodsDivVals'):st.write(n);st.dataframe(rows(dbs['projeto'],n),hide_index=True)
  for e in de:st.warning(e)
 with t4:
  show_schedule_header(st)
  try:
   report=parse_xls(blobs['relatorio_original'],'agency');schedule=[]
   for s,l in report['lengths'].items():
    yy=sorted(r['ano'] for r in report['records'] if r['secao']==s and r['alternativa']=='PROJETO' and r['capital']>.01);schedule.append(dict(secao=s,extensao_km=l,inicio_capital=yy[0] if yy else None,fim_capital=yy[-1] if yy else None,anos_capital=yy,duracao_proposta_ate_2026=2027-yy[0] if yy and yy[0]<=2026 else None,obra=s in p['targets']))
   check_schedule(code,report,schedule)
   if code=='B3_SC-305' and dbs and norm(report['study'])!=norm(rows(dbs['projeto'],'Project')[0]['NAME']):raise ValueError('Relatório de outro nome de estudo: execute o original SC-305 ativo e exporte os custos anuais novamente.')
   if code=='B2_SC-156':
    from sc156 import TARGETS
    for r in schedule:r['obra']=r['secao'] in TARGETS
   show_schedule_evidence(st,schedule);info['cronograma_capital_original']=schedule;info['relatorio_original']={k:report[k] for k in ('study','date','sensitivity','years','lengths','sha256')}
   st.warning('Capital agregado pode incluir manutenção futura. Apenas os Improvements vinculados à obra são retificados; preserve outros trechos e intervenções.')
   source='Metadados extraídos automaticamente: '+str(info['relatorio_original'])
   if not st.checkbox('Confirmo que o relatório corresponde à configuração original ativa, sem retificação, e ao cenário de referência.',key='exp_orig_ok_'+token+hashes['relatorio_original']):se.append('Confirme a procedência do relatório original na aba 04.')
  except Exception as e:se.append('Relatório original: '+str(e));schedule=None
  for e in se:st.warning(e)
 with t6:
  prepared=show_budget_retification(st,bp,m,code,blobs.get('planilha'),token,be or (() if bv else ('Orçamento não conciliado na aba 02.',)))
  if prepared:book,ba,bcsv,budget_zip=prepared;summary=ba['resultado']
 with t7:
  st.subheader('Retificação das taxas de crescimento e VMD — '+p['name'])
  if de:te.extend(de)
  if code=='B2_SC-156':
   if se or not schedule:te.append('Aba 04: valide o relatório original de custos anuais da variante com Mariópolis.')
   else:st.info('SC-156: preservar BASE; reproduzir BASE no PROJETO em 2026 nas dez seções existentes e inserir evento de abertura 2027. As duas novas seções mantêm o tráfego cadastrado; abertura depende da duração da construção.')
  if not te:
   budget_source=st.radio('Origem do orçamento já retificado',['Usar orçamento gerado na aba 06 desta sessão','Carregar pacote ZIP da aba 06'],key='exp_budgetsource_'+token)
   if budget_source.startswith('Carregar'):
    budget_zip=None;summary=None;ba=None;u=st.file_uploader('Pacote de retificação do orçamento (.zip)',type='zip',key='exp_loadbudget_'+token)
    if u and bv:
     try:_,ba,_=load_budget_package(u.getvalue(),blobs['planilha'],bp,m,code);budget_zip=u.getvalue();summary=ba['resultado']
     except Exception as e:st.error(str(e))
   active=rows(dbs['projeto'],'Prj_divPeriods');annual=False
   if active:
    st.info('Fonte: MDB original. Em 2027, projetar a abertura original de 2026 por uma taxa anual; manter as âncoras posteriores. Quando há período Base em 2026, igualar Projeto à Base naquele ano. Verifique se o evento 2026 é exclusivo da obra quando não há período Base.')
    annual=st.checkbox('Conferi em Diverted Traffic Details o modo Annual % increase, as categorias VEH_ID (0 VC2, 1 VC1, 2 ON, 3 VL), a natureza dos eventos e a hipótese de postergação.',key='exp_annual_'+token)
    if code=='B2_SC-150_SC-390':st.warning('GROWTHTYPE = 3 no MDB: não deduzir a semântica apenas pelo código. Confira no HDM-4 antes de marcar a confirmação.')
   else:st.info('Sem períodos de desvio ativos no MDB. Não alterar tráfego, rede ou taxas de crescimento.')
   try:
    traffic_ops,detail,series=traffic_plan(code,dbs,annual);st.dataframe(detail,hide_index=True);show_traffic_series(st,series,token)
    if not series:st.caption('Não foi reconstruída a série Base completa. Para a aba 11, use o relatório de AADT efetivamente simulado.')
    traffic_ok=st.checkbox('Aprovo a hipótese preliminar de tráfego e preservação da alternativa BASE.',key='exp_trafficok_'+token+str(annual))
    if traffic_ok and budget_zip:
     with ZipFile(BytesIO(budget_zip)) as z:items={n:z.read(n) for n in z.namelist()}
     items.update({'auditoria_trafego.json':dump({'projeto':p['name'],'projeto_codigo':code,'sha_originais':hashes,'fonte':'MDB original','efeitos':2027,'conclusao':2026,'serie_completa':bool(series),'confirmado_percentual':annual}),'operacoes_trafego.json':dump(traffic_ops),'trafego_2027_por_classe.csv':csv_data(detail)})
     if series:items['trafego_anual_base_projeto.csv']=csv_data(series)
     st.download_button('Baixar orçamento e plano de tráfego',pack(items),file_name=f'aba7_{code}_orcamento_trafego_PRELIMINAR.zip',key='exp_trafdl_'+token)
   except Exception as e:te.append(str(e))
  for e in te:st.warning(e)
 with t8:
  st.subheader('08 — Retificar Improvements | '+p['name'])
  if dbs:
   try:pr,links,std=inspect_links(dbs['projeto'],dbs['padroes'],dbs['rede']);st.dataframe(links,hide_index=True)
   except Exception as e:st.warning(str(e));links=[]
   with st.expander('Tabelas inspecionadas'):
    for role,db in dbs.items():
     st.write(role,db['catalog'])
     for n,t in db['tables'].items():st.write(n);st.dataframe(t['rows'],hide_index=True)
   ins={**info,'vinculos':links,'status':'INSPECAO_SOMENTE_LEITURA','sha_mdb_projeto':dbs['projeto']['sha256'],'sha_mdb_rede':dbs['rede']['sha256'],'sha_mdb_improvements':dbs['padroes']['sha256'],'padroes':[],'alteracoes_propostas':[]}
   st.download_button('Baixar inspeção MDB (.zip)',export_plan(ins,dbs),file_name=f'aba8_{code}_inspecao_mdb.zip',key='exp_insdl_'+token)
   if code=='B2_SC-156' and st.checkbox('Inspecionar também os vínculos das novas seções (somente leitura)',key='exp_newsec_'+token):
    try:
     from improvements import read_mdb
     extra=read_mdb(blobs['projeto'],('Prj_newSectOpt','Prj_newSectOptDesc','Prj_newSectOptImp','Prj_newSectOptMaint','Prj_sectAnalOptions','Prj_secSecVehGrthSet'))
     st.download_button('Baixar inspeção complementar de novas seções',export_plan(ins,{**dbs,'projeto_complementar':extra}),file_name=f'aba8_{code}_novas_secoes.zip',key='exp_newsecdl_'+token)
    except Exception as e:st.error('Inspeção complementar: '+str(e))
  if de or not schedule or not summary:ie.extend(de+([] if schedule else ['Aba 04: relatório original não validado.'])+([] if summary else ['Aba 06/07: orçamento não aprovado.']))
  else:
   st.caption('Alocação proporcional aos custos unitários originais por padrão, normalizada pela extensão física vinculada; não utilizar extensão da rede inteira quando há rotas alternativas.')
   if code=='B3_SC-120':st.warning('S1 possui capital em 2033 no relatório original. Confirmar que é intervenção futura independente e que não integra a obra em retificação.')
   maint=st.selectbox('Manutenção Projeto cadastrada em 2026',[None,'preservar','postergar'],format_func=lambda x:{None:'Não definida','preservar':'Preservar 2026 (intervenção independente ou sem vínculo explícito)','postergar':'Transferir manutenção pós-obra para 2027'}[x],key='exp_maint_'+token)
   evidence='Premissas selecionadas na interface; sem justificativa textual; relatório e hashes registrados na auditoria.'
   if maint:
    try:
     approved=False
     if code=='B2_SC-156':
      st.warning('SC-156: obra modelada 21,11 km; SICOP 23,47 km. O orçamento medido pode não ser definitivo. Confira ligantes C11 e a abrangência antes de autorizar o rateio integrado.')
      if ba and 'C11' in ba.get('confirmacoes',{}).get('conciliacao',{}).get('zero_cells',[]):st.warning('C11 zerado: somente admissível com ausência de execução comprovada; ligantes podem estar incorporados à Pavimentação.')
      approved=st.checkbox('Conferi documentalmente escopo físico, C11, supervisão e caráter preliminar da medição; autorizo distribuir o orçamento aprovado somente nas cinco intervenções.',key='sc156_scope_'+token+sha(dump(ba).encode()))
     improvement_ops,plan=improvement_plan(code,dbs,summary,schedule,maint,approved=approved);st.dataframe(plan,hide_index=True)
     if any(r.get('residuo_fora_duracao_original') for r in plan):st.warning('SC-305: padrões 14/15 com duração original de 2 anos e parcelas 40%, 60%, 30%. Os dois campos ativos fecham 100%; o terceiro é residual segundo a duração cadastrada. O cronograma retificado substitui todos os campos por parcelas que somam 100%. Confira os fluxos originais e os novos fluxos no HDM-4 antes da entrega; a semântica efetiva do campo residual ainda não foi validada no motor HDM-4.')
     if not st.checkbox('Conferi início individual, duração, extensão, alocação proporcional e manutenção pós-obra; autorizo plano preliminar.',key='exp_impok_'+token+hashes.get('relatorio_original','')+sha(dump([summary,maint,evidence]).encode())):improvement_ops=None
     else:st.download_button('Baixar plano dos Improvements',pack({'cronogramas_individuais.csv':csv_data(plan),'operacoes_improvements.json':dump(improvement_ops),'auditoria_improvements.json':dump({'projeto':code,'sha_originais':hashes,'fonte':evidence,'manutencao':maint,'custos':summary})}),file_name=f'aba8_{code}_improvements_PRELIMINAR.zip',key='exp_impdl_'+token)
    except Exception as e:ie.append(str(e));improvement_ops=None
   else:ie.append('Defina o tratamento da manutenção.')
  for e in ie:st.warning(e)
 with t5:
  info['bloqueios']={'orcamento':be or ([] if budget_zip else ['Aba 06/07: orçamento não aprovado.']),'mdb':de,'cronograma':se,'trafego':te,'improvements':ie};items={'diagnostico.json':dump(info)}
  if wb:items['planilha_valores_cache.json']=dump(wb)
  if schedule:items['cronograma_capital_original.json']=dump(schedule)
  st.download_button('Baixar diagnóstico (.zip)',pack(items),file_name=f'aba5_{code}_diagnostico.zip',key='exp_diagdl_'+token)
 with t9:
  st.subheader('09 — Gerar MDBs retificados | '+p['name'])
  errors=be+de+se+te+ie+([] if budget_zip else ['Aba 06/07: orçamento pendente.'])+([] if traffic_ok and traffic_ops is not None else ['Aba 07: tráfego pendente.'])+([] if improvement_ops is not None else ['Aba 08: Improvements pendentes.'])
  if errors:
   for e in dict.fromkeys(errors):st.error(e)
  else:
   ops=traffic_ops+improvement_ops;audit={'versao':'1.7.8.1','status':'PRELIMINAR_TESTE_ISOLADO','projeto_codigo':code,'sha_originais':hashes,'fonte_original':source,'fonte_cronograma':evidence,'manutencao':maint,'escopo_sc156_confirmado':approved if code=='B2_SC-156' else None,'cronograma_original':schedule,'custos':summary,'auditoria_orcamento':ba,'sha_pacote_orcamento':sha(budget_zip),'operacoes':ops};opkey=sha(dump(audit).encode());st.dataframe([{**o,'key':str(o['key'])} for o in ops],hide_index=True)
   st.warning('Somente cópias em workspace isolado; WorkStds contém padrões de outros projetos. Validar resultados no HDM-4 antes da entrega.')
   if st.checkbox('Autorizo somente cópias preliminares, após conferir o plano e o separador decimal.',key='exp_writeok_'+opkey):
    st.download_button('Baixar plano de gravação (JSON)',dump(audit),file_name=f'aba9_{code}_v1781_plano_mdb_PRELIMINAR.json',key='exp_plandl_'+opkey)
    if st.button('Gerar e verificar MDBs retificados',key='exp_write_'+opkey):
     st.session_state.pop('_exp166_output',None)
     try:
      checked_dbs(code,dbs);all_dbs={k:read_all(blobs[k]) for k in ('projeto','rede','padroes')}
      if code=='B2_SC-156':
       from sc156 import validate_extra
       validate_extra(dbs)
      if any(o['action']=='INSERT' for o in traffic_ops):
       for n,t in all_dbs['projeto']['tables'].items():
        if n not in ('Prj_divPeriods','Prj_sectPeriodsDiv','Prj_sectPeriodsDivVals') and 'DIVPD_ID' in t['columns'] and t['rows']:raise ValueError('Dependência adicional de período: '+n)
      result={}
      for k in ('projeto','padroes','rede'):
       if dbs[k]['sha256']!=hashes[k]:raise ValueError('Inspeção não corresponde aos originais ativos.')
       subset=[o for o in ops if o['role']==k];apply_expected(all_dbs[k],subset);result[k]=write_copy(blobs[k],subset) if subset else blobs[k];verify_database(all_dbs[k],read_all(result[k]),subset)
      audit['sha_retificados']={k:sha(v) for k,v in result.items()};items={'MDB/'+names[k].replace('\\','/').rsplit('/',1)[-1]:v for k,v in result.items()};items.update({'auditoria_mdb.json':dump(audit),'cronogramas_individuais.csv':csv_data(plan),'LEIA-ME.txt':'PRELIMINAR. Importar em workspace isolado, simular, conferir cronograma por intervenção, manutenção e BASE. Não substituir objects.dat ou RunData.mdb.'});st.session_state['_exp166_output']=(opkey,pack(items))
     except Exception as e:st.error('Gravação bloqueada: '+str(e))
    saved=st.session_state.get('_exp166_output')
    if saved and saved[0]==opkey:st.success('Cópias gravadas e relidas. Simulação ainda não validada.');st.download_button('Baixar MDBs retificados',saved[1],file_name=f'aba9_{code}_v1781_MDB_retificados_PRELIMINAR.zip',key='exp_mdbdl_'+opkey)
 with t10:show_results(st,'exp10_'+code,code)
 with t11:
  from logical168 import show_logical
  show_logical(st,'exp11',contract,code,ctx['ql'].getvalue() if ctx['ql'] else None,measurement=m if not be else None)
