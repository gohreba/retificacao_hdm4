import streamlit as st
import json, csv, io, zipfile
from core import *
from budget import get_workbook, prepare_budget, export_budget
from budget_ui import show_budget_diagnostic, show_budget_retification, brl
from traffic import MODES, SHARED_MODES, prepare_traffic, load_budget_package, export_traffic
from improvements import show_improvements
from mdb_writer import VERSION, show_writer
from results import show_results
APP_VERSION = "1.7.8.1"  # Comparação e indicadores; schema orçamentário preservado.
from catalog import CATALOG
from onboarding import show_onboarding, original_schedule
from workspace_ui import show_workspace, TAB_LABELS, attach_schedule_report
from logical168 import show_logical
from workflow_ui import show_traffic_series, show_schedule_header, show_schedule_evidence
st.set_page_config(page_title='HDM-4 | Retificação de Estudos',layout='wide')
st.title('HDM-4 | Retificação de Estudos')
st.caption(f'v{APP_VERSION} • BNDES 1, 2 e 3 • Retificação e dashboard de resultados • originais protegidos • 11 abas • perfis de gravação validados/condicionados')
workmode=st.sidebar.radio('Modo de trabalho',['Retificar estudos','Comparar resultados','Quadros Lógicos Individuais'])
if workmode=='Comparar resultados':
 show_results(st);st.stop()
if workmode=='Quadros Lógicos Individuais':
 show_logical(st);st.stop()
contract=st.sidebar.selectbox('Contrato BNDES',list(CATALOG))
code=st.sidebar.selectbox('Projeto',list(CATALOG[contract]),format_func=lambda k:CATALOG[contract][k],key='project_'+contract)
ctx=show_workspace(st,contract,code,CATALOG[contract][code])
if ctx is None:st.stop()
tabs=st.tabs(TAB_LABELS)
t1,t2,t3,t4,t5,t6,t7,t8,t9,t10,t11=tabs
ctx=attach_schedule_report(st,ctx,t4,code)
if code not in PROJECTS:
 from expansion import PROFILES as EXPANSION_PROFILES
 if code in EXPANSION_PROFILES:
  from expansion_ui import show_expansion
  show_expansion(st,contract,code,ctx,tabs);st.stop()
 show_onboarding(st,contract,code,ctx,tabs);st.stop()
data=ctx['data'];selection=ctx['selection'];uploads=ctx['uploads'];pdf=ctx['pdf'];ql=ctx['ql'];end=ctx['end']
if not (ctx['confirmed'] and all(k in ctx['blobs'] for k in ('projeto','rede','planilha','medicao'))):
 for tab in tabs[:9]:
  with tab:st.info('Complete e confirme os insumos originais no painel de identificação acima.')
 with t10:show_results(st,'tab10_'+code,code)
 with t11:show_logical(st,'tab11',contract,code,ql.getvalue() if ql else None)
 st.stop()
try:
 m=parse_pdf(pdf.getvalue())
 if m['contract']!=PROJECTS[code]['contract']: raise ValueError(f'Contrato da medição ({m["contract"]}) não corresponde ao projeto ativo {PROJECTS[code]["name"]} ({PROJECTS[code]["contract"]}). Altere o projeto na barra lateral ou substitua a medição.')
 p=load_project(data,code,selection,uploads)
 rows,missing=reconcile(p,m)
except KeyError as e: st.error(f'Planilha incompatível com o projeto ativo {PROJECTS[code]["name"]}: campo ou célula {e} ausente. Confira a planilha original e o projeto na barra lateral.');st.stop()
except Exception as e: st.error(f'Falha na leitura dos insumos: {e}');st.stop()
with t1:
 st.subheader(p['project']); st.write('Projeto MDB:',p['project_mdb']);st.write('Rede MDB:',p['network_mdb']);st.write('Planilha original:',p['workbook']);st.write('Contrato / medição:',m['contract'],m['measurement'],m['date']);st.write('Quadro Lógico:',ql.name if ql else 'Não anexado — saída futura');st.warning('MDB identificado pelo nome ou seleção manual; cabeçalho verificado, tabelas não inspecionadas nesta versão. Confirme a base original no HDM-4.')
with t2:
 budget_valid=show_budget_diagnostic(st,p,m,code)
with t3:
 st.subheader('Diagnóstico do tráfego')
 st.dataframe(p['traffic'],use_container_width=True,hide_index=True)
 st.caption('Valores em cache da planilha original, incluindo ano-base do quadro de tráfego (não necessariamente ano-base interno do MDB).')
 mode=st.selectbox('Hipótese de transferência para 2027 — prévia não aprovada',[None,*SHARED_MODES],format_func=lambda v:SHARED_MODES[v] if v else 'Não definida',key='preview_'+code+'_'+p['hashes']['workbook'])
 traffic=[]
 if mode:
  try:
   _,_,traffic=prepare_traffic(get_workbook(data,p,uploads),p,code,mode,end)
   st.dataframe(traffic,hide_index=True,use_container_width=True)
  except Exception as e:st.error(str(e))
 st.warning('As demais obras devem estar presentes nas duas alternativas. Confirme com o fiscal se seu efeito começa em 2024 ou 2027. A hipótese definitiva é escolhida na aba 07.')

with t4:
 show_schedule_header(st)
 start=st.text_input('Ano original de início do Improvement (consultar no HDM-4)',value='')
 sched=[]
 if start:
  try:sched=schedule(int(start),end);st.dataframe(sched,hide_index=True,use_container_width=True)
  except ValueError:st.error('Informe um ano de início válido, não posterior a 2026.')
 if ctx['report']:
  try:
   from results import parse_xls
   show_schedule_evidence(st,original_schedule(parse_xls(ctx['report'].getvalue(),'agency'),code))
  except Exception as e:st.warning('Relatório original não validado: '+str(e))
with t5:
 st.warning('Pacote de diagnóstico, não base HDM-4 retificada. Nenhum MDB ou XLSX original será alterado.')
 report={'versao':VERSION,'status':'PREVIA_NAO_APROVADA','projeto':p,'medicao':m,'reconciliacao':rows,'grupos_originais_sem_medicao':missing,'conclusao':end,'efeitos':end+1,'hipotese_trafego':mode,'trafego_previa':traffic,'cronograma_previa':sched,'quadro_logico_modelo':{'nome':ql.name,'sha256':sha(ql.getvalue())} if ql else None,'pendencias':['Validar abrangência das medições e extensão','Obter medição de supervisão','Confirmar mapeamento dos grupos e referência monetária','Inspecionar MDB e validar cronograma e tráfego com o fiscal']}
 def csv_bytes(rows):
  if not rows:return b''
  buf=io.StringIO();w=csv.DictWriter(buf,fieldnames=list(rows[0]),delimiter=';');w.writeheader();w.writerows(rows);return buf.getvalue().encode('utf-8-sig')
 buf=io.BytesIO()
 with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as out:
  out.writestr('diagnostico.json',json.dumps(report,ensure_ascii=False,indent=2));out.writestr('orcamento.csv',csv_bytes(rows));out.writestr('trafego_original.csv',csv_bytes(p['traffic']));out.writestr('trafego_previa.csv',csv_bytes(traffic));out.writestr('cronograma_previa.csv',csv_bytes(sched))
 st.download_button('Baixar diagnóstico e memória de cálculo',buf.getvalue(),file_name='aba5_'+code+'_diagnostico.zip',mime='application/zip')

scopekey=code+'_'+p['hashes']['workbook']+'_'+m['sha256']
budget_ready=None
with t6:
 prepared=show_budget_retification(st,p,m,code,get_workbook(data,p,uploads),scopekey,() if budget_valid else ('Conciliação do orçamento não aprovada na aba 02.',))
 if prepared:budget_ready=prepared[:3]

with t7:
 st.subheader('Retificação das taxas de crescimento e VMD — '+p['project'])
 st.info('Mantém o ano-base, os volumes iniciais e as taxas originais. As demais obras são comuns à Base e ao Projeto; a obra avaliada tem efeito em 2027. Gera uma única planilha com orçamento e tráfego retificados. Nenhum MDB é alterado.')
 st.caption('Série anual de 2022 a 2043: Base e Projeto separados no CSV. Na aba original do Excel, a série anual representa Projeto; o bloco G:J apresenta os volumes de referência de 2027 e não integra a sequência anual.')
 source=st.radio('Origem do orçamento já retificado',['Carregar pacote ZIP da aba 06','Usar orçamento gerado na aba 06 desta sessão'],key='traf_source_'+scopekey)
 selected_budget=None
 try:
  original=get_workbook(data,p,uploads)
  if source.startswith('Carregar'):
   file_budget=st.file_uploader('Pacote de retificação do orçamento (.zip)',type=['zip'],key='traf_budget_'+scopekey)
   if file_budget:selected_budget=load_budget_package(file_budget.getvalue(),original,p,m,code)
   else:st.info('Anexe o ZIP do orçamento já baixado. Não é necessário refazer a aba 06.')
  else:
   selected_budget=budget_ready
   if selected_budget is None:st.info('Complete as confirmações da aba 06 para disponibilizar o orçamento desta sessão.')
  if selected_budget:
   bcopy,baudit,bcsv=selected_budget
   st.success('Orçamento identificado e conciliado com a planilha original e a medição ativa.')
   st.write('Custo financeiro global/km:',brl(baudit['resultado']['global_financeiro_km']),'| Custo econômico global/km:',brl(baudit['resultado']['global_economico_km']))
   if baudit['status']=='ORCAMENTO_PRELIMINAR':st.warning('Orçamento preliminar: pendências de supervisão ou medição final permanecem registradas.')
  st.markdown('#### Hipótese de transferência para 2027')
  chosen_method=st.selectbox('Método de cálculo',[None,*SHARED_MODES],format_func=lambda v:MODES[v] if v else 'Selecione uma hipótese para visualizar',key='traf_method_'+scopekey)
  st.caption('Confirme o ano dos efeitos das demais obras com o fiscal. As duas hipóteses são preliminares. Gera novo pacote; não use os pacotes antigos para gravar MDBs.')
  if chosen_method:
   blocks,tdetail,tseries=prepare_traffic(original,p,code,chosen_method,end)
   st.dataframe([{k:v for k,v in r.items() if k!='linha'} for r in tdetail],hide_index=True,use_container_width=True)
   show_traffic_series(st,tseries,scopekey)
   if any(r['diferenca_projeto_base_2027']<0 for r in tdetail):st.warning('Há classes com Projeto inferior à Base em 2027. Confira o sinal e os dados originais de redistribuição.')
   if selected_budget:
    tk=scopekey+'_'+sha(bcopy)+'_'+chosen_method
    a1=st.checkbox('Conferi o ano dos efeitos externos escolhido, os volumes originais e os resultados de 2027; autorizo somente teste preliminar.',key='traf_a1_'+tk)
    a2=st.checkbox('Confirmo que o ano-base, as taxas e as seções originais devem permanecer preservados; os efeitos da obra começam em 2027.',key='traf_a2_'+tk)
    a3=st.checkbox('Autorizo a exportação da cópia integrada, reconhecendo as pendências de validação do orçamento e do tráfego.',key='traf_a3_'+tk)
    if a1 and a2 and a3:
     integrated,taudit,details,annual=export_traffic(original,bcopy,baudit,p,code,chosen_method,dict(metodo=a1,premissas=a2,exportacao=a3))
     name=f'{code}_Dados_de_Projeto_HDM_Orcamento_e_Trafego_PRELIMINAR.xlsx'
     package=io.BytesIO()
     with zipfile.ZipFile(package,'w',zipfile.ZIP_DEFLATED) as out:
      out.writestr(name,integrated)
      out.writestr('auditoria_orcamento.json',json.dumps(baudit,ensure_ascii=False,indent=2))
      out.writestr('grupos_retificados.csv',bcsv)
      out.writestr('auditoria_trafego.json',json.dumps(taudit,ensure_ascii=False,indent=2))
      out.writestr('trafego_2027_por_classe.csv',csv_bytes(details))
      out.writestr('trafego_anual_base_projeto.csv',csv_bytes(annual))
     st.success('Cópia integrada gerada. Orçamento preservado; tráfego retificado. Abra no Excel, confira o recálculo e não substitua a planilha original.')
     st.download_button('Baixar planilha integrada (.xlsx)',integrated,file_name="aba7_"+name,mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',key='traf_xlsx_'+tk)
     st.download_button('Baixar pacote de retificação de orçamento e tráfego (.zip)',package.getvalue(),file_name=f'aba7_{code}_orcamento_trafego_PRELIMINAR.zip',mime='application/zip',key='traf_zip_'+tk)
    else:st.info('Marque as três confirmações de tráfego após conferir os resultados para habilitar a exportação.')
 except Exception as e:st.error('Não foi possível preparar a retificação do tráfego: '+str(e))

with t8:
 show_improvements(st,data,p,m,code,uploads,scopekey,standards=(ctx['names']['padroes'],ctx['blobs']['padroes']) if 'padroes' in ctx['blobs'] else None)

with t9:
 show_writer(st,data,p,m,code,uploads,scopekey,standards=(ctx['names']['padroes'],ctx['blobs']['padroes']) if 'padroes' in ctx['blobs'] else None)

with t10:
 show_results(st,"tab10_"+code,code)

with t11:
 show_logical(st,"tab11",contract,code,ql.getvalue() if ql else None,measurement=m)
