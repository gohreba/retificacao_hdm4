import streamlit as st
import json, csv, io, zipfile
from core import *
from budget import get_workbook, prepare_budget, export_budget
st.set_page_config(page_title='HDM-4 | Retificação de Estudos',layout='wide')
st.title('HDM-4 | Retificação de Estudos')
st.caption('v1.1.0 • BNDES 1 • Retificação de orçamento em cópia Excel — originais protegidos')
code=st.sidebar.selectbox('Projeto',list(PROJECTS),format_func=lambda k:PROJECTS[k]['name'])
end=st.sidebar.number_input('Novo ano de conclusão',2026,2026,2026,disabled=True)
st.sidebar.markdown('**Primeiro ano de efeitos: 2027**')
st.info('Projeto ativo: '+PROJECTS[code]['name']+' | Contrato: '+PROJECTS[code]['contract'])
a,b=st.columns(2)
z=a.file_uploader('Workspace BNDES 1 (.zip)',type='zip',key='workspace')
pdf=b.file_uploader('Resumo de medição da obra (.pdf)',type='pdf',key='pdf_'+code)
ql=st.file_uploader('Quadro Lógico (modelo de saída, opcional)',type='xlsx')
if not z: st.info('Carregue o ZIP original (ou um ZIP com os arquivos exportados).');st.stop()
try:
 data=z.getvalue(); inv=inventory(data); candidates=identify(data,code)
except Exception as e:
 st.error(f'Não foi possível ler o ZIP: {e}');st.stop()
with st.expander('Diagnóstico do ZIP — arquivos encontrados',expanded=any(len(v)!=1 for v in candidates.values())):
 st.write(f"MDBs: {len(inv['mdb'])} | Planilhas XLSX: {len(inv['xlsx'])} | Arquivos internos DAT/IDX: {len(inv['workspace'])}")
 st.dataframe([{'arquivo':label(n),'tipo':n.rsplit('.',1)[-1]} for n in inv['mdb']+inv['xlsx']+inv['workspace']],hide_index=True,use_container_width=True)
 if inv['workspace'] and not inv['mdb']: st.warning('O ZIP parece conter somente a base interna do HDM-4. Exporte separadamente o Project e a Road Network em MDB pelo HDM-4; este programa não converte objects.dat em MDB.')
 if not inv['xlsx']: st.warning('Nenhuma planilha XLSX encontrada. Anexe a planilha original Dados de Projeto HDM abaixo.')
selection={}; uploads={}; manual=False; complete=True
with st.expander('Identificação dos insumos — seleção ou importação manual',expanded=any(len(v)!=1 for v in candidates.values())):
 for role,title,ext in [('project','MDB do projeto','mdb'),('network','MDB da rede rodoviária','mdb'),('workbook','Planilha Dados de Projeto HDM','xlsx')]:
  opts=[n for n in inv[ext] if not is_rundata(n)]; matches=[n for n in candidates[role] if n in opts]; default=opts.index(matches[0])+1 if len(matches)==1 else 0
  chosen=st.selectbox(title+' dentro do ZIP',[None]+opts,index=default,format_func=lambda n:label(n) if n else 'Não selecionado',key=f'{code}_{role}_{sha(data)}')
  upload=st.file_uploader('Ou anexar '+title,type=[ext],key=f'upload_{code}_{role}')
  if upload:
   if chosen: st.caption('O anexo manual tem prioridade sobre a seleção do ZIP.')
   uploads[role]=(upload.name,upload.getvalue());manual=True
  elif chosen:
   selection[role]=chosen; manual=manual or len(matches)!=1 or chosen!=matches[0]
  else: complete=False;st.warning(title+': selecione um arquivo ou anexe separadamente.')
 confirmed=st.checkbox('Confirmo que os arquivos selecionados manualmente correspondem ao projeto e à variante original indicada.',key=f'confirm_{code}_{sha(data)}') if manual else True
if not complete or not confirmed: st.info('Complete e confirme a identificação dos insumos para continuar.');st.stop()
if not pdf: st.info('Carregue a medição SICOP correspondente.');st.stop()
try:
 m=parse_pdf(pdf.getvalue())
 if m['contract']!=PROJECTS[code]['contract']: raise ValueError(f'Contrato da medição ({m["contract"]}) não corresponde ao projeto ativo {PROJECTS[code]["name"]} ({PROJECTS[code]["contract"]}). Altere o projeto na barra lateral ou substitua a medição.')
 p=load_project(data,code,selection,uploads)
 rows,missing=reconcile(p,m)
except KeyError as e: st.error(f'Planilha incompatível com o projeto ativo {PROJECTS[code]["name"]}: campo ou célula {e} ausente. Confira a planilha original e o projeto na barra lateral.');st.stop()
except Exception as e: st.error(f'Falha na leitura dos insumos: {e}');st.stop()
t1,t2,t3,t4,t5,t6=st.tabs(['01 • Inventário','02 • Orçamento','03 • Tráfego','04 • Cronograma','05 • Auditoria','06 • Retificar orçamento'])
with t1:
 st.subheader(p['project']); st.write('Projeto MDB:',p['project_mdb']);st.write('Rede MDB:',p['network_mdb']);st.write('Planilha original:',p['workbook']);st.write('Contrato / medição:',m['contract'],m['measurement'],m['date']);st.write('Quadro Lógico:',ql.name if ql else 'Não anexado — saída futura');st.warning('MDB identificado pelo nome ou seleção manual; cabeçalho verificado, tabelas não inspecionadas nesta versão. Confirme a base original no HDM-4.')
with t2:
 x,y=st.columns(2);x.metric('Acumulado da obra',f'R$ {m["total"]:,.2f}');y.metric('Orçamento original da obra',f'R$ {sum(r["original"] for r in p["budget"]):,.2f}')
 st.dataframe(rows,use_container_width=True,hide_index=True)
 if missing:st.warning('Grupos originais sem correspondência: '+str(missing))
 if any(r['original'] is None for r in rows):st.warning('Há grupo novo sem célula equivalente. Não será descartado ou incorporado automaticamente.')
 st.write('Extensão original do cálculo:',round(p['length'],3),'km | SICOP:',m['length'],'km')
 if abs(p['length']-m['length'])>.001:st.warning('Extensões divergentes. Confirme a abrangência do contrato e da rede; extensão original preservada na prévia.')
 if not m['final']:st.warning('Relatório sem indicação MEDIÇÃO FINAL. Confirme encerramento e existência de outros contratos.')
 st.write('Supervisão original:',p['supervision_original'],'| fator:',p['supervision_factor']);st.info('A medição de obra não substitui a medição de supervisão. Custos globais finais permanecem pendentes.')
with t3:
 st.dataframe(p['traffic'],use_container_width=True,hide_index=True)
 st.caption('Valores em cache da planilha original, incluindo ano-base do quadro de tráfego (não necessariamente ano-base interno do MDB).')
 mode=st.selectbox('Hipótese de transferência para 2027 — prévia não aprovada',['Não definida','Usar volumes originais de abertura sem correção','Projetar volumes de abertura até 2027 pelas taxas originais'])
 traffic=traffic_preview(p['traffic'],end,'absolute' if mode.startswith('Usar') else 'grow') if mode!='Não definida' else []
 if traffic:st.dataframe(traffic,use_container_width=True,hide_index=True)
 st.warning('A Base mantém crescimento vegetativo, inclusive em 2027. A variação de abertura é aplicada apenas ao Projeto, em hipótese ainda não aprovada. Nenhuma alteração automática no MDB.')
with t4:
 st.write('Ano de conclusão: 2026 | início dos efeitos: 2027')
 start=st.text_input('Ano original de início do Improvement (consultar no HDM-4)',value='')
 sched=[]
 if start:
  try:sched=schedule(int(start),end);st.dataframe(sched,hide_index=True,use_container_width=True)
  except ValueError:st.error('Informe um ano de início válido, não posterior a 2026.')
 st.caption('Distribuição uniforme, com ajuste residual para totalizar 100%. Ano do contrato SICOP não é assumido como ano do Improvement.')
with t5:
 st.warning('Pacote de diagnóstico, não base HDM-4 retificada. Nenhum MDB ou XLSX original será alterado.')
 report={'versao':'1.1.0','status':'PREVIA_NAO_APROVADA','projeto':p,'medicao':m,'reconciliacao':rows,'grupos_originais_sem_medicao':missing,'conclusao':end,'efeitos':end+1,'hipotese_trafego':mode,'trafego_previa':traffic,'cronograma_previa':sched,'quadro_logico_modelo':{'nome':ql.name,'sha256':sha(ql.getvalue())} if ql else None,'pendencias':['Validar abrangência das medições e extensão','Obter medição de supervisão','Confirmar mapeamento dos grupos e referência monetária','Inspecionar MDB e validar cronograma e tráfego com o fiscal']}
 def csv_bytes(rows):
  if not rows:return b''
  buf=io.StringIO();w=csv.DictWriter(buf,fieldnames=list(rows[0]),delimiter=';');w.writeheader();w.writerows(rows);return buf.getvalue().encode('utf-8-sig')
 buf=io.BytesIO()
 with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as out:
  out.writestr('diagnostico.json',json.dumps(report,ensure_ascii=False,indent=2));out.writestr('orcamento.csv',csv_bytes(rows));out.writestr('trafego_original.csv',csv_bytes(p['traffic']));out.writestr('trafego_previa.csv',csv_bytes(traffic));out.writestr('cronograma_previa.csv',csv_bytes(sched))
 st.download_button('Baixar diagnóstico e memória de cálculo',buf.getvalue(),file_name=code+'_diagnostico.zip',mime='application/zip')

with t6:
 st.subheader('Retificação do orçamento — '+p['project'])
 st.info('Gera uma cópia do Excel original com a aba Orçamento atualizada. Não altera tráfego, Improvements, MDBs ou Quadros Lógicos. Utilize apenas as planilhas originais como entrada.')
 def brl(v):return 'R$ '+f'{v:,.2f}'.replace(',','_').replace('.',',').replace('_','.')
 scopekey=code+'_'+p['hashes']['workbook']+'_'+m['sha256']
 st.write('Contrato:',m['contract'],'| Medição:',m['measurement'],'| Data:',m['date'])
 st.write('Extensão de cálculo preservada:',round(p['length'],3),'km | Extensão SICOP:',m['length'],'km')
 if not m['final']:st.warning('Medição não identificada como final. Mesmo após confirmação, a exportação será preliminar. Confirme se não existem outros contratos ou valores referentes à variante SEM RECAPE.')
 if abs(p['length']-m['length'])>.001:st.warning('A extensão do SICOP é diferente da extensão modelada. Nenhuma alteração de extensão será efetuada. Valide se o custo acumulado é integralmente aplicável ao trecho modelado.')
 scope=st.checkbox('Confirmo que o valor acumulado desta medição se aplica à variante e à extensão original da modelagem, para a finalidade desta retificação.',key='scope_'+scopekey)
 ref=st.checkbox('Confirmo que a referência monetária dos valores acumulados é compatível com os fatores da planilha original (sem somar reajustes automaticamente).',key='ref_'+scopekey)
 if code=='SC-110':
  st.write('Serviços Diversos: será criada linha própria 15; o total passa à linha 16, sem deslocar a supervisão. Fator de referência proposto: 1,00, sujeito à sua confirmação.')
 mapping=st.checkbox('Aprovo a correspondência dos grupos e os fatores de referência financeira apresentados abaixo, inclusive eventual grupo novo.',key='map_'+scopekey)
 mode_sup=st.radio('Tratamento da supervisão',['Manter valor original — provisório','Informar valor acumulado medido'],key='supmode_'+scopekey)
 sup=None; fonte=''; sup_ok=True
 if mode_sup.startswith('Informar'):
  sup=st.number_input('Valor acumulado de supervisão (R$), antes do fator original',min_value=0.0,value=float(p['supervision_original']),step=100.0,format='%.2f',key='supval_'+scopekey)
  fonte=st.text_input('Fonte: contrato, medição e data da supervisão',key='supsource_'+scopekey)
  sup_ok=bool(fonte.strip())
 else:st.warning('A supervisão original permanece provisória. O custo global não será considerado definitivo.')
 try:
  mapped,summary=prepare_budget(p,m,code,sup)
  st.dataframe([{k:r[k] for k in ['codigo','grupo','original','acumulado','destino','fator_aplicado','financeiro']} for r in mapped],hide_index=True,use_container_width=True)
  st.caption(('Para Pomerode, C15 é a nova linha de Serviços Diversos, não o total. ' if code=='SC-110' else '')+'Os valores unitários usam a extensão original.')
  st.table([{'Indicador':k,'Valor':brl(summary[v])} for k,v in [('Custo financeiro da obra','obra_financeiro'),('Custo financeiro da obra por km','obra_financeiro_km'),('Custo econômico da obra por km','obra_economico_km'),('Supervisão na referência HDM','supervisao_financeiro'),('Custo financeiro global','global_financeiro'),('Custo financeiro global por km','global_financeiro_km'),('Custo econômico global','global_economico'),('Custo econômico global por km','global_economico_km')]])
  st.caption('Fator econômico original: 80%. Fator de supervisão original: '+f"{summary['supervisao_fator']:.9f}")
  exportok=st.checkbox('Autorizo a geração de uma cópia para conferência, sem substituir nenhum arquivo original. Reconheço as pendências apresentadas.',key='exp_'+scopekey)
  if scope and ref and mapping and exportok and sup_ok:
   original=get_workbook(data,p,uploads)
   result,audit=export_budget(original,p,m,code,sup,{'escopo':scope,'referencia_monetaria':ref,'mapeamento':mapping,'exportacao':exportok,'fonte_supervisao':fonte or 'Valor original provisório'})
   is_pre=audit['status']=='ORCAMENTO_PRELIMINAR'
   suffix='PRELIMINAR' if is_pre else 'PARA_CONFERENCIA'
   name=f'{code}_Dados_de_Projeto_HDM_Orcamento_{suffix}.xlsx'
   st.success('Cópia gerada e totais conciliados. Abra no Excel, confira as fórmulas e salve após o recálculo.')
   st.download_button('Baixar planilha de orçamento retificada (.xlsx)',result,file_name=name,mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',key='xlsx_'+scopekey)
   package=io.BytesIO()
   with zipfile.ZipFile(package,'w',zipfile.ZIP_DEFLATED) as output:
    output.writestr(name,result);output.writestr('auditoria_orcamento.json',json.dumps(audit,ensure_ascii=False,indent=2));output.writestr('grupos_retificados.csv',csv_bytes(mapped))
   st.download_button('Baixar pacote de retificação do orçamento (.zip)',package.getvalue(),file_name=f'{code}_orcamento_{suffix}.zip',mime='application/zip',key='package_'+scopekey)
  else:st.info('A exportação exige as quatro confirmações e, se informada supervisão medida, sua fonte documental.')
 except Exception as e:st.error('Não foi possível preparar/exportar o orçamento: '+str(e))
