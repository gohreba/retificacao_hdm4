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
 st.info('Cadastro disponível para diagnóstico. Retificação e gravação bloqueadas até validar layout, contrato, variante, tráfego e vínculos deste projeto. O comparador de resultados continua disponível.')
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
 t1,t4,t5,t8,t9,t11=st.tabs(['01 • Inventário','04 • Cronograma original','05 • Auditoria','08 • Inspeção MDB','09 • Gerar MDBs','11 • Quadros Lógicos'])
 info={'versao':'1.6.1','contrato_bndes':contract,'projeto_codigo':code,'projeto':CATALOG[contract][code],'status':'DIAGNOSTICO_SEM_RETIFICACAO','arquivos':{r:{'nome':names[r],'sha256':sha(b)} for r,b in blobs.items()},'inventario':inv}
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
 with t4:
  st.caption('Anos com capital positivo observado por seção. Não confundir com EFF_YEAR ou início efetivo de cada padrão; revisar os vínculos e intervenções intermediárias.')
  if report:
   try:
    r=parse_xls(blobs['relatorio_original'],'agency');schedule=original_schedule(r,code)
    info['relatorio_original']={k:r[k] for k in ('study','date','sensitivity','years','lengths','sha256')};info['cronograma_capital_original']=schedule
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
 with t8:
  if not all(r in blobs for r in ('projeto','rede','padroes')):st.info('Selecione os três MDBs originais para inspeção.');
  elif st.checkbox('Confirmo que os três MDBs correspondem à variante original selecionada; inspecionar somente leitura',key='new_inspect_'+token+'_'+''.join(sha(blobs[r]) for r in ('projeto','rede','padroes'))):
   try:
    dbs=inspect_inputs(blobs)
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
   except Exception as e:st.error('Inspeção bloqueada: '+str(e))
 with t9:st.warning('A gravação deste projeto será habilitada após inspeção específica dos MDBs e planilhas. Nenhum MDB é alterado neste modo.')

 with t11:
  from logical import show_logical
  show_logical(st,"onboard11",contract,code,ql.getvalue() if ql else None)
