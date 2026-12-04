"""Shared workspace layout: one intake and tab navigation for all contracts."""
from io import BytesIO
from zipfile import ZipFile
from core import inventory, identify, PROJECTS, label, norm, cleanpath, is_rundata, sha

TAB_LABELS=['01 • Inventário','02 • Orçamento','03 • Tráfego','04 • Cronograma','05 • Auditoria','06 • Retificar orçamento','07 • Retificar tráfego','08 • Retificar Improvements','09 • Gerar MDBs','10 • Comparar resultados','11 • Quadros Lógicos']
ROLES=[('project','projeto','MDB do projeto','mdb'),('network','rede','MDB da rede rodoviária','mdb'),('workbook','planilha','Planilha Dados de Projeto HDM','xlsx'),('standards','padroes','MDB dos padrões de intervenção','mdb')]

def empty_zip():
 b=BytesIO()
 with ZipFile(b,'w'):pass
 return b.getvalue()

def candidates_for(data,code,inv):
 """Only known unambiguous names may be suggested; selection is not validation."""
 if code in PROJECTS:
  c=identify(data,code)
 else:
  c={r:[] for r in ('project','network','workbook')}
  if code=='B2_SC-283':
   exact={'project':'restauracao sc-283, chapeco - entr. arvoredo.mdb','network':'sc-283, chapeco - entr. arvoredo.mdb'}
   for role,name in exact.items():c[role]=[n for n in inv['mdb'] if norm(label(n).rsplit('/',1)[-1])==name]
 target='improvstds.mdb' if code in PROJECTS else 'workstds.mdb'
 c['standards']=[n for n in inv['mdb'] if norm(label(n).rsplit('/',1)[-1])==target]
 # WorkStds is not automatically selected for unmapped profiles; manual inspection is required.
 if code not in PROJECTS and code!='B2_SC-283':
  from expansion import PROFILES
  if code in PROFILES:
   for role,internal in [('project','projeto'),('network','rede'),('workbook','planilha')]:
    ext='xlsx' if role=='workbook' else 'mdb';profile=PROFILES[code]
    c[role]=[n for n in inv[ext] if norm(label(n).rsplit('/',1)[-1])==norm(profile['names'][internal])]
    if not c[role] and internal in profile.get('legacy_names',{}):
     c[role]=[n for n in inv[ext] if norm(label(n).rsplit('/',1)[-1])==norm(profile['legacy_names'][internal])]
  else:c['standards']=[]
 return c

def show_workspace(st,contract,code,project_name):
 end=st.sidebar.number_input('Novo ano de conclusão',2026,2026,2026,disabled=True)
 st.sidebar.markdown('**Primeiro ano de efeitos: 2027**')
 suffix=' | Contrato: '+PROJECTS[code]['contract'] if code in PROJECTS else (' | Contrato: CT-00124/2021' if code=='B2_SC-283' else '')
 st.info('Projeto ativo: '+project_name+suffix)
 a,b=st.columns(2)
 z=a.file_uploader('Workspace '+contract+' (.zip)',type='zip',key='common_workspace_'+contract)
 pdf=b.file_uploader('Resumo de medição da obra (.pdf)',type='pdf',key='common_pdf_'+code)
 ql=st.file_uploader('Quadro Lógico (modelo de saída, opcional)',type='xlsx',key='common_ql_'+contract)
 separate=st.checkbox('Anexar insumos separadamente (sem ZIP)',key='common_manual_'+code)
 if not z and not separate:
  st.info('Carregue o ZIP original (ou um ZIP com os arquivos exportados).');return None
 try:
  data=z.getvalue() if z else empty_zip();inv=inventory(data);candidates=candidates_for(data,code,inv)
 except Exception as e:
  st.error('Não foi possível ler o ZIP: '+str(e));return None
 token=code+'_'+sha(data);selection={};uploads={};names={};blobs={};manual=False
 with st.expander('Diagnóstico do ZIP — arquivos encontrados',expanded=False):
  st.write(f"MDBs: {len(inv['mdb'])} | Planilhas XLSX: {len(inv['xlsx'])} | Arquivos internos DAT/IDX: {len(inv['workspace'])}")
  st.dataframe([{'arquivo':label(n),'tipo':n.rsplit('.',1)[-1]} for n in inv['mdb']+inv['xlsx']+inv['workspace']],hide_index=True,use_container_width=True)
  if inv['workspace'] and not inv['mdb']:st.warning('O ZIP contém a base interna do HDM-4. Exporte Project e Road Network em MDB; não utilize objects.dat.')
  if not inv['xlsx']:st.warning('Nenhuma planilha XLSX encontrada. Anexe a planilha original Dados de Projeto HDM abaixo.')
 with st.expander('Identificação dos insumos — seleção ou importação manual',expanded=True):
  for role,internal,title,ext in ROLES:
   opts=[n for n in inv[ext] if not is_rundata(n)]
   if role=='standards' and code in PROJECTS:opts=[n for n in opts if norm(label(n).rsplit('/',1)[-1])=='improvstds.mdb']
   matches=[n for n in candidates[role] if n in opts];default=opts.index(matches[0])+1 if len(matches)==1 else 0
   chosen=st.selectbox(title+' dentro do ZIP',[None]+opts,index=default,format_func=lambda n:label(n) if n else 'Não selecionado',key='common_select_'+role+'_'+token)
   upload=st.file_uploader('Ou anexar '+title,type=ext,key='common_upload_'+role+'_'+token)
   if upload:
    if is_rundata(upload.name):st.error('RunData.mdb não é exportação de projeto, rede ou padrões.');continue
    if chosen:st.caption('O anexo manual tem prioridade sobre a seleção do ZIP.')
    names[internal]=upload.name;blobs[internal]=upload.getvalue();uploads[role]=(upload.name,blobs[internal]);manual=True
   elif chosen:
    with ZipFile(BytesIO(data)) as zz:blobs[internal]=zz.read(chosen)
    names[internal]=chosen;selection[role]=chosen;manual=manual or len(matches)!=1 or chosen!=matches[0]
   elif role!='standards':st.warning(title+': selecione um arquivo ou anexe separadamente.')
  report=None
  if pdf:names['medicao']=pdf.name;blobs['medicao']=pdf.getvalue()
  if ql:names['quadro_logico']=ql.name;blobs['quadro_logico']=ql.getvalue()
  binding=''.join(sha(blobs[k]) for k in sorted(blobs) if k!='quadro_logico')
  confirmed=st.checkbox('Confirmo que os arquivos selecionados correspondem ao projeto e à variante original indicada.',key='common_confirm_'+token+'_'+binding)
  if not confirmed:st.info('Confirme a correspondência dos insumos antes de preparar a retificação.')
 with st.expander('Situação dos insumos',expanded=False):
  required=('projeto','rede','padroes','planilha','medicao')
  st.dataframe([{'insumo':r,'situacao':'Recebido (a validar)' if r in blobs else 'Não anexado'} for r in required],hide_index=True,use_container_width=True)
  st.caption('Recebimento não equivale a validação do conteúdo.')
 # Include hashes of actual selected contents so confirmations cannot be reused with different inputs.
 context_token=token+'_'+sha(''.join(sha(blobs[k]) for k in sorted(blobs) if k!='quadro_logico').encode())
 return dict(data=data,inv=inv,selection=selection,uploads=uploads,names=names,blobs=blobs,pdf=pdf,ql=ql,report=report,confirmed=confirmed,end=end,token=context_token)


def attach_schedule_report(st,ctx,tab,code):
 """Optional at intake; only schedule-dependent profiles block later stages."""
 with tab:
  report=st.file_uploader('Relatório original de custos anuais (.xls) — conferência do cronograma',type='xls',key='schedule_report_'+code)
  st.caption('Opcional para o BNDES 1. Nos perfis BNDES 2/3 que dependem do início efetivo, necessário antes da geração de MDBs. Não é requisito para diagnóstico ou orçamento.')
 if report:
  ctx['report']=report;ctx['names']['relatorio_original']=report.name;ctx['blobs']['relatorio_original']=report.getvalue()
  # Do not reset budget/traffic confirmations on report replacement. Schedule approval uses report hash separately.
 return ctx
