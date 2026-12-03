"""Inspeção MDB somente leitura e plano de retificação v1.3.0.
A gravação Jet e a importação no HDM-4 são etapas posteriores.
"""
from io import BytesIO, StringIO
from zipfile import ZipFile, ZIP_DEFLATED
from pathlib import Path
from tempfile import TemporaryDirectory
from decimal import Decimal, ROUND_HALF_UP
import csv, json, math, os, shutil, subprocess
from core import norm, sha, cleanpath, xlsx_read
from budget import export_budget
from traffic import export_traffic, MODES
from catalog import effective_start

VERSION='1.3.0'
PROJECT_TABLES=('Project','Prj_alternatives','Prj_selSections','Prj_sectOptDesc','Prj_sectOptImp','Prj_sectOptMaint','Prj_divPeriods','Prj_sectPeriodsDiv','Prj_sectPeriodsDivVals','Prj_growthPeriods','Prj_vehGrowths','Prj_generatedTraffic','Prj_secGrowths')
STANDARD_TABLES=('Improves','NewSectionDef','NewSectionDetails','NewSectionTraffic','MaintStds','Works','WorksCurrency')
NETWORK_TABLES=('ROADNET','SECTIONS','TRAFFIC')
SLOTS=tuple(f'COSTST_{i}' for i in range(5))
FIELDS=('STARTYEAR','FIN_COST','ECON_COST','COST_UNITS','DURATION',*SLOTS)

def num(v, field):
 try: d=Decimal(str(v).strip())
 except Exception: raise ValueError(f'{field}: valor numérico inválido: {v!r}')
 if not d.is_finite(): raise ValueError(f'{field}: valor não finito.')
 return d

def integer(v, field):
 d=num(v,field)
 if d!=d.to_integral_value(): raise ValueError(f'{field}: valor não inteiro.')
 return int(d)

def get_blob(data,p,uploads,role):
 name=p[role+'_mdb']
 if role in uploads: actual,b=uploads[role]
 else:
  with ZipFile(BytesIO(data)) as z:b=z.read(name)
  actual=name
 if sha(b)!=p['hashes'][role]: raise ValueError(f'MDB {role} não coincide com diagnóstico.')
 return actual,b

def standards_candidates(data):
 with ZipFile(BytesIO(data)) as z:
  return [n for n in z.namelist() if norm(cleanpath(n).rsplit('/',1)[-1])=='improvstds.mdb']

def check_mdb(b):
 if len(b)<4096 or b[4:19] not in (b'Standard Jet DB',b'Standard ACE DB'):
  raise ValueError('Arquivo não parece um MDB Access válido.')

def read_mdb(blob, wanted):
 """mdbtools executado sem shell, em diretório temporário; nunca escreve no MDB original."""
 check_mdb(blob)
 if not all(shutil.which(x) for x in ('mdb-tables','mdb-export')):
  raise RuntimeError('Leitor MDB indisponível. Inclua packages.txt (mdbtools) na raiz do GitHub e faça reboot/redeploy no Streamlit. Para execução local Linux instale mdbtools.')
 env=dict(os.environ, MDBICONV='UTF-8', LC_ALL='C.UTF-8')
 def run(*args):
  try: r=subprocess.run(args,check=True,capture_output=True,timeout=45,env=env)
  except subprocess.CalledProcessError as e:raise ValueError('Falha do leitor MDB: '+e.stderr.decode('utf-8','replace')[:600]) from e
  return r.stdout.decode('utf-8-sig',errors='strict')
 with TemporaryDirectory(prefix='hdm4_read_') as d:
  path=Path(d)/'source.mdb';path.write_bytes(blob)
  names=[x.strip() for x in run('mdb-tables','-1',str(path)).splitlines() if x.strip()]
  lookup={n.casefold():n for n in names}; tables={}
  for name in wanted:
   if name.casefold() not in lookup:continue
   actual=lookup[name.casefold()]
   reader=csv.DictReader(StringIO(run('mdb-export',str(path),actual),newline=''))
   headers=reader.fieldnames or []
   if not headers or len(set(h.upper() for h in headers))!=len(headers):raise ValueError('Cabeçalho inválido: '+actual)
   rows=[]
   for row in reader:
    if None in row or any(v is None for v in row.values()):raise ValueError('CSV MDB irregular: '+actual)
    rows.append({k.upper():v for k,v in row.items()})
   tables[name]={'columns':[h.upper() for h in headers],'rows':rows,'actual':actual}
  if sha(path.read_bytes())!=sha(blob):raise ValueError('Leitura alterou cópia temporária inesperadamente.')
 return {'sha256':sha(blob),'catalog':names,'tables':tables}

def rows(db,table):
 return db.get('tables',{}).get(table,{}).get('rows',[])

def require(db,table,columns):
 t=db.get('tables',{}).get(table)
 if not t or not set(columns)<=set(t['columns']):raise ValueError('Tabela ou campos obrigatórios ausentes: '+table+' / '+', '.join(columns))
 return t['rows']

def unique_match(records,keys,source):
 matches=[r for r in records if all(k in r and str(r[k]).strip()==str(source.get(k,'')).strip() for k in keys)]
 return matches[0] if len(matches)==1 else None

def inspect_links(project,standards,network):
 projects=require(project,'Project',('START_YEAR','END_YEAR','NAME'))
 links=require(project,'Prj_sectOptImp',('ANALYSISID','ALTTIVE_ID','SEC_ID','IMPIT_ID','IMP_DESC','EFF_YEAR'))
 std=require(standards,'Improves',('IMPSTD_ID','IMP_NAME',*FIELDS))
 section_records=rows(project,'Prj_selSections'); network_records=rows(network,'SECTIONS')
 alt_sections=rows(project,'Prj_sectOptDesc'); alt_project=rows(project,'Prj_alternatives')
 result=[]; seen=set()
 for r in links:
  key=tuple(r[k] for k in ('ANALYSISID','ALTTIVE_ID','SEC_ID','IMPIT_ID'))
  if key in seen:raise ValueError('Chave de Improvement duplicada: '+str(key))
  seen.add(key)
  sec=unique_match(section_records,('ANALYSISID','SEC_ID'),r)
  sect_name=sec.get('SECTION_ID','') if sec else ''
  # Prefer exact identifiers; SECT_NAME in road network may equal SECTION_ID in project.
  net_matches=[n for n in network_records if sect_name and norm(n.get('SECT_NAME',''))==norm(sect_name)]
  alt_s=unique_match(alt_sections,('ANALYSISID','ALTTIVE_ID','SEC_ID'),r)
  alt_p=unique_match(alt_project,('ANALYSISID','ALTTIVE_ID'),r)
  a_s=alt_s.get('OPT_DESC','') if alt_s else '';a_p=alt_p.get('DESC','') if alt_p else ''
  # Project-level and section-level option names can differ. Never silently resolve conflicts.
  known=[norm(x) for x in (a_s,a_p) if norm(x) in ('base','projeto')]
  alt=('PROJETO' if known[0]=='projeto' else 'BASE') if known and len(set(known))==1 else 'A CONFIRMAR'
  ss=[s for s in std if norm(s['IMP_NAME'])==norm(r['IMP_DESC']) and norm(r['IMP_DESC'])]
  result.append({'chave':list(key),'secao':sect_name or r['SEC_ID'],'descricao_secao':sec.get('DESC','') if sec else '', 'alternativa':alt,'opcao_secao':a_s,'alternativa_projeto':a_p,'improvement':r['IMP_DESC'],'eff_year_original':r['EFF_YEAR'],'padroes':[s['IMPSTD_ID'] for s in ss],'extensao_mdb':net_matches[0].get('LENGTH') if len(net_matches)==1 else None})
 return projects,result,std

def load_integrated(package,original,p,m,code):
 """Valida ZIP v1.2 por hashes, auditoria e reprodução das duas abas."""
 with ZipFile(BytesIO(package)) as z:
  names=z.namelist(); books=[n for n in names if n.lower().endswith('.xlsx')]
  needed=('auditoria_orcamento.json','auditoria_trafego.json','grupos_retificados.csv','trafego_2027_por_classe.csv','trafego_anual_base_projeto.csv')
  if len(names)!=len(set(names)) or len(books)!=1 or not all(n in names for n in needed):raise ValueError('ZIP integrado incompleto ou ambíguo; utilize a exportação original da aba 07.')
  b=z.read(books[0]); ba=json.loads(z.read(needed[0])); ta=json.loads(z.read(needed[1]))
  if ba.get('projeto')!=p['project'] or ba.get('contrato')!=m['contract'] or ba.get('sha_original')!=sha(original) or ba.get('sha_medicao')!=m['sha256']:raise ValueError('Auditoria de orçamento não corresponde aos insumos ativos.')
  if ta.get('projeto')!=p['project'] or ta.get('contrato')!=m['contract'] or ta.get('sha_original')!=sha(original) or ta.get('sha_exportado')!=sha(b) or ta.get('sha_orcamento')!=ba.get('sha_exportado') or ta.get('orcamento')!=ba or ta.get('conclusao')!=2026 or ta.get('efeitos')!=2027 or ta.get('metodo') not in MODES:raise ValueError('Auditoria de tráfego não corresponde ao ZIP integrado ou ao orçamento.')
  sup=None if ba['resultado']['supervisao_provisoria'] else ba['resultado']['supervisao_entrada']
  bc, rebuilt=export_budget(original,p,m,code,sup,ba['confirmacoes'])
  if rebuilt['resultado']!=ba['resultado']:raise ValueError('Custos do orçamento não coincidem com o recálculo.')
  # ZIP metadados podem diferir da exportação anterior; reproduzir o tráfego com hash do orçamento reconstruído.
  rebuilt['sha_exportado']=sha(bc)
  expected,_,detail,series=export_traffic(original,bc,rebuilt,p,code,ta['metodo'],ta['confirmacoes'])
  with ZipFile(BytesIO(b)) as actual,ZipFile(BytesIO(expected)) as exp:
   sheets=[n for n in exp.namelist() if n.startswith('xl/worksheets/sheet') and n.endswith('.xml')]
   if any(actual.read(n)!=exp.read(n) for n in sheets):raise ValueError('Planilha integrada não coincide com a reconstrução. Use o ZIP original da aba 07.')
  return ba,ta,{'sha256':sha(package),'sha_planilha':sha(b),'metodo':ta['metodo'],'arquivo':books[0]}

def schedule_values(start,end,slots,scale):
 n=end-start+1
 if n<1 or n>slots:raise ValueError(f'Duração de {n} anos fora dos {slots} campos disponíveis. Não truncar cronograma.')
 total=Decimal(str(scale)); q=Decimal('0.000001'); annual=(total/n).quantize(q,rounding=ROUND_HALF_UP)
 values=[annual]*(n-1)+[total-annual*(n-1)]+[Decimal(0)]*(slots-n)
 return values

def scale_hint(std):
 try: total=sum(num(std[k],k) for k in SLOTS)
 except ValueError:return None
 if abs(total-1)<=Decimal('.0001'):return 1
 if abs(total-100)<=Decimal('.01'):return 100
 return None

def prepare_plan(project,standards,network,chosen,settings,budget,package_info,end=2026):
 """Plano de alteração por padrão compartilhado. Não executa SQL nem altera MDB."""
 pr,links,std=inspect_links(project,standards,network)
 if len(pr)!=1:raise ValueError('Projeto MDB deve conter uma única linha Project.')
 if not chosen:raise ValueError('Selecione ao menos um vínculo de intervenção.')
 original_start=integer(pr[0]['START_YEAR'],'Project.START_YEAR'); original_end=integer(pr[0]['END_YEAR'],'Project.END_YEAR')
 ids=[str(s['IMPSTD_ID']) for s in std]
 if len(ids)!=len(set(ids)):raise ValueError('IMPSTD_ID duplicado; revisão manual necessária.')
 bykey={tuple(x['chave']):x for x in links}; byid={s['IMPSTD_ID']:s for s in std}; chosen_set={tuple(x) for x in chosen}
 if not chosen_set<=set(bykey):raise ValueError('Vínculo selecionado não existe.')
 plans=[]; changes=[]; used=set()
 for sid,cfg in settings.items():
  s=byid.get(sid)
  if not s:raise ValueError('Padrão não encontrado: '+sid)
  matching=[l for l in links if sid in l['padroes']]
  selected=[l for l in matching if tuple(l['chave']) in chosen_set]
  if not selected:raise ValueError('Padrão sem vínculo selecionado: '+sid)
  if any(len(l['padroes'])!=1 for l in selected):raise ValueError('Vínculo com nome de padrão ambíguo; não gerar alteração automática.')
  if any(l['alternativa']=='BASE' for l in selected):raise ValueError('Intervenção vinculada à Base; seleção bloqueada.')
  if any(tuple(l['chave']) not in chosen_set for l in matching):raise ValueError('Padrão também referenciado em vínculo não selecionado. Duplicação/isolamento necessário antes de gravar.')
  used.update(tuple(l['chave']) for l in selected)
  start=integer(cfg['start'],'Ano de início confirmado')
  if not (1900<=start<=end<=2100):raise ValueError('Ano de início inválido.')
  if 1900<=original_start<=2100 and start<original_start:raise ValueError('Ano de início anterior à análise original; confira o MDB.')
  if 1900<=original_end<=2100 and end+1>original_end:raise ValueError('Abertura fora do horizonte original da análise.')
  if not cfg.get('source','').strip():raise ValueError('Informe a fonte da confirmação do início e unidade.')
  duration=end-start+1; scale=cfg['scale']; hint=scale_hint(s)
  if scale not in (1,100) or (hint is not None and hint!=scale):raise ValueError('Escala de parcelas incompatível com os registros originais.')
  vals=schedule_values(start,end,len(SLOTS),scale)
  finance=num(cfg['finance'],'Custo financeiro novo'); econ=num(cfg['economic'],'Custo econômico novo')
  if finance<=0 or econ<0:raise ValueError('Custos inválidos.')
  if not cfg.get('cost_reason','').strip():raise ValueError('Informe critério de aplicação dos custos.')
  # Preserve raw start fields; EFF_YEAR may not mean opening year; no proposal without confirmed semantics.
  updates={'DURATION':str(duration),'FIN_COST':str(finance),'ECON_COST':str(econ),**dict(zip(SLOTS,map(str,vals)))}
  for field,new in updates.items():
   old=s[field]
   if num(old,field)!=num(new,field):changes.append({'arquivo':'ImprovStds.mdb','tabela':'Improves','chave_campo':'IMPSTD_ID','chave_valor':sid,'campo':field,'original':old,'proposto':new})
  plans.append({'id':sid,'nome':s['IMP_NAME'],'vinculos':selected,'inicio_confirmado':start,'conclusao':end,'efeitos':end+1,'duracao_original':s['DURATION'],'duracao_proposta':duration,'startyear_original':s['STARTYEAR'],'unidade_original':s['COST_UNITS'],'custo_financeiro_original':s['FIN_COST'],'custo_economico_original':s['ECON_COST'],'custo_financeiro_proposto':str(finance),'custo_economico_proposto':str(econ),'escala_parcelas':scale,'parcelas_anuais':[{'ano':start+i,'percentual':float(v/Decimal(scale)*100)} for i,v in enumerate(vals[:duration])],'fonte_confirmacao':cfg['source'],'criterio_custo':cfg['cost_reason']})
 if used!=chosen_set:raise ValueError('Há vínculos sem padrão único e configuração correspondente.')
 return {'versao':VERSION,'status':'PLANO_PRELIMINAR_SEM_GRAVACAO','sha_mdb_projeto':project['sha256'],'sha_mdb_rede':network['sha256'],'sha_mdb_improvements':standards['sha256'],'pacote_integrado':package_info,'analise_original':pr[0],'conclusao':end,'efeitos':end+1,'custos_orcamento':budget['resultado'],'padroes':plans,'alteracoes_propostas':changes,'pendencias':['Confirmar hipóteses de tráfego e escopo/custos de supervisão com fiscal','Confirmar semântica de STARTYEAR e EFF_YEAR; ambos preservados neste plano','ImprovStds pode ser compartilhado por outros projetos; isolar os padrões na v1.4 antes da gravação','Retificar períodos de variação de tráfego nos MDBs na v1.4','Validar unidade de custos, escopo dos padrões e importação no HDM-4']}

def csv_data(records, fields=None):
 if not records and not fields:return b''
 f=StringIO(newline=''); w=csv.DictWriter(f,fieldnames=fields or list(records[0]),delimiter=';',extrasaction='ignore');w.writeheader();w.writerows(records);return f.getvalue().encode('utf-8-sig')

def export_plan(plan,dbs):
 out=BytesIO()
 with ZipFile(out,'w',ZIP_DEFLATED) as z:
  z.writestr('auditoria_improvements.json',json.dumps(plan,ensure_ascii=False,indent=2))
  z.writestr('alteracoes_propostas.csv',csv_data(plan['alteracoes_propostas']))
  schedule=[{'id':s['id'],'nome':s['nome'],**r} for s in plan['padroes'] for r in s['parcelas_anuais']]
  z.writestr('cronograma_improvements.csv',csv_data(schedule))
  for role,db in dbs.items():
   z.writestr(f'inspecao/{role}_catalogo.json',json.dumps(db['catalog'],ensure_ascii=False,indent=2))
   for name,t in db['tables'].items():z.writestr(f'inspecao/{role}/{name}.csv',csv_data(t['rows'],t['columns']))
  z.writestr('LEIA-ME.txt','PLANO PRELIMINAR. Nenhum MDB foi modificado. Não importar este ZIP no HDM-4. Os CSVs são cópias de leitura; preservar os arquivos originais e revisar a semântica dos campos antes da v1.4.')
 return out.getvalue()

def show_improvements(st,data,p,m,code,uploads,scopekey,standards=None):
 from budget import get_workbook
 st.subheader('08 — Retificar Improvements | '+p['project'])
 st.info('Inspeção dos MDBs e plano de retificação. Esta aba não grava MDB, não muda objects.dat e não executa HDM-4.')
 st.caption('Os custos e o cronograma ficam no padrão de intervenção; o Project MDB contém os vínculos por seção/alternativa. Um padrão pode ser compartilhado entre vários projetos.')
 try:
  original=get_workbook(data,p,uploads)
  pkg=st.file_uploader('Pacote integrado da aba 07 (.zip)',type=['zip'],key='imp_pkg_'+scopekey)
  if standards:
   std_name,std_blob=standards
   st.caption('MDB dos padrões selecionado na identificação dos insumos: '+std_name)
  else:
   candidates=standards_candidates(data)
   chosen_std=st.selectbox('ImprovStds.mdb dentro do ZIP',[None]+candidates,index=1 if len(candidates)==1 else 0,format_func=lambda v:v or 'Não selecionado',key='imp_std_'+scopekey)
   std_upload=st.file_uploader('Ou anexar a exportação original de Improvement Standards (.mdb)',type=['mdb'],key='imp_std_upload_'+scopekey)
   if std_upload: std_name,std_blob=std_upload.name,std_upload.getvalue()
   elif chosen_std:
    with ZipFile(BytesIO(data)) as z:std_blob=z.read(chosen_std)
    std_name=chosen_std
   else:
    st.warning('Exporte Improvement Standards pelo HDM-4 e anexe ImprovStds.mdb. Não utilize RunData.mdb ou WorkStds.mdb neste campo.');return
  project_name,project_blob=get_blob(data,p,uploads,'project');network_name,network_blob=get_blob(data,p,uploads,'network')
  st.write('Projeto:',project_name,'| Rede:',network_name,'| Padrões:',std_name)
  # Cache apenas na sessão do usuário; dados contratuais não ficam em cache global.
  def cached_read(blob,wanted):
   cache=st.session_state.setdefault('_imp_read_cache',{})
   k=(sha(blob),tuple(wanted))
   if k not in cache:
    if len(cache)>=12:cache.clear()
    cache[k]=read_mdb(blob,wanted)
   return cache[k]
  if not st.checkbox('Inspecionar tabelas dos três MDBs (somente leitura)',key='imp_read_'+scopekey+'_'+sha(project_blob)+'_'+sha(std_blob)+'_'+sha(network_blob)):
   return
  with st.spinner('Lendo tabelas MDB…'):
   dbs={'projeto':cached_read(project_blob,PROJECT_TABLES),'rede':cached_read(network_blob,NETWORK_TABLES),'padroes':cached_read(std_blob,STANDARD_TABLES)}
  pj,net,std=dbs['projeto'],dbs['rede'],dbs['padroes']
  with st.expander('Inventário de tabelas e campos',expanded=False):
   for role,db in dbs.items():
    st.write(role,db['catalog']);st.write('SHA-256:',db['sha256'])
    for table,t in db['tables'].items():
     st.write(f'{table} — {len(t["rows"])} registros');st.dataframe(t['rows'],hide_index=True,use_container_width=True)
  # Always offer read-only inventory even if mapping or cost semantics require validation.
  empty={'versao':VERSION,'status':'INSPECAO_SOMENTE_LEITURA','sha_mdb_projeto':pj['sha256'],'sha_mdb_rede':net['sha256'],'sha_mdb_improvements':std['sha256'],'padroes':[],'alteracoes_propostas':[]}
  st.download_button('Baixar inspeção dos MDBs (.zip)',export_plan(empty,dbs),file_name=f'aba8_{code}_inspecao_mdb.zip',mime='application/zip',key='imp_inspection_'+scopekey)
  projects,links,standards=inspect_links(pj,std,net)
  st.markdown('#### 1. Análise original e vínculos')
  st.dataframe(projects,hide_index=True,use_container_width=True)
  st.dataframe(links,hide_index=True,use_container_width=True)
  st.caption('A alternativa é identificada pelos nomes Base/Projeto quando inequívocos; os demais vínculos ficam a confirmar. O ano EFF_YEAR é exibido tal como consta no MDB, sem assumir sua semântica.')
  st.markdown('#### 2. Padrões de intervenção e custos')
  linked_ids={x for l in links for x in l['padroes']}
  st.dataframe([{k:s[k] for k in ('IMPSTD_ID','IMP_NAME',*FIELDS)} for s in standards if s['IMPSTD_ID'] in linked_ids],hide_index=True,use_container_width=True)
  if not pkg:st.info('Anexe o ZIP integrado original da aba 07 para obter os custos financeiros e econômicos retificados. A inspeção acima pode ser baixada mesmo sem esse pacote.');return
  ba,ta,pinfo=load_integrated(pkg.getvalue(),original,p,m,code)
  b=ba['resultado'];st.success('Pacote integrado validado contra a planilha original e a medição.')
  st.write('Custo financeiro global por km (R$):',round(b['global_financeiro_km'],2),'| econômico global por km (R$):',round(b['global_economico_km'],2))
  st.write('Hipótese de tráfego:',ta['descricao_metodo'])
  st.warning('Custos e tráfego ainda preliminares. Não aplicar custo global integral a cada intervenção. Confirme a unidade monetária do MDB, abrangência, extensão e eventual necessidade de distribuir os custos entre padrões.')
  st.markdown('#### 3. Selecionar vínculos efetivamente associados à obra')
  options={tuple(l['chave']):l for l in links if l['alternativa']!='BASE' and len(l['padroes'])==1}
  token=scopekey+'_'+pj['sha256']+'_'+std['sha256']+'_'+pinfo['sha256']
  selected=st.multiselect('Vínculos a retificar (confirme cada seção; nenhum selecionado automaticamente)',list(options),format_func=lambda k:f"{options[k]['alternativa']} | {options[k]['secao']} | {options[k]['improvement']} | EFF_YEAR={options[k]['eff_year_original']}",key='imp_select_'+token)
  if not selected:st.info('Selecione apenas os Improvements de execução da obra. Manutenções rotineiras e intervenções da Base devem permanecer intactas.');return
  st.caption('Se um padrão também estiver em vínculos não selecionados, a geração do plano será bloqueada até que o escopo seja esclarecido.')
  configs={}
  for sid in dict.fromkeys(options[k]['padroes'][0] for k in selected):
   s=next(x for x in standards if x['IMPSTD_ID']==sid); sub=token+'_'+sid
   st.markdown('##### '+s['IMP_NAME']+' — ID '+sid)
   st.write('STARTYEAR:',s['STARTYEAR'],'| DURATION:',s['DURATION'],'| COST_UNITS:',s['COST_UNITS'],'| FIN_COST:',s['FIN_COST'],'| ECON_COST:',s['ECON_COST'])
   st.write('Distribuição original:',{k:s[k] for k in SLOTS})
   possible=[]
   for value in [s['STARTYEAR']]+[options[k]['eff_year_original'] for k in selected if options[k]['padroes'][0]==sid]:
    try:
     yy=integer(value,'Ano')
     if 1900<=yy<=2026:possible.append(yy)
    except ValueError:pass
   hint_year=str(possible[0]) if possible and len(set(possible))==1 else ''
   if hint_year:st.caption('Ano-calendário candidato encontrado no MDB: '+hint_year+'; confirme no HDM-4, pois STARTYEAR/EFF_YEAR podem ter semânticas distintas.')
   observed=effective_start(code,sid)
   if observed is not None:
    hint_year=str(observed)
    st.info(f'Início efetivo observado no relatório de capital original: {observed}. Não confundir com EFF_YEAR. Confirme para calcular a duração individual até 2026.')
   start=st.text_input('Ano-calendário EFETIVO de início (confirmar no HDM-4/relatório original)',value=hint_year,key='imp_start_v154_'+sub)
   if observed is not None and start.strip()!=str(observed):st.warning('Início diferente do perfil verificado; a aba 09 bloqueará a gravação até revisão.')
   hint=scale_hint(s)
   scale=st.selectbox('Escala das parcelas armazenadas no MDB',[None,1,100],index=[None,1,100].index(hint),format_func=lambda x:'Confirme a escala' if x is None else ('0–1 (fração)' if x==1 else '0–100 (percentual)'),key='imp_scale_'+sub)
   if hint:st.caption(f'Soma original indica escala {hint}; confira antes de aprovar.')
   mode=st.selectbox('Critério de custo',[None,'R$/km — custo global unitário','Manual — unidade e alocação verificadas'],format_func=lambda x:x or 'Selecione após conferir COST_UNITS',key='imp_cost_'+sub)
   if mode and mode.startswith('R$/km'):
    fin=str(b['global_financeiro_km']);eco=str(b['global_economico_km']);st.write('Financeiro proposto:',fin,'| Econômico proposto:',eco)
   elif mode:
    fin=st.text_input('FIN_COST proposto (unidade original; ponto decimal)',key='imp_fin_'+sub);eco=st.text_input('ECON_COST proposto (unidade original; ponto decimal)',key='imp_eco_'+sub)
   else:fin=eco=''
   source=st.text_input('Fonte da conferência do início, EFF_YEAR e unidade (tela HDM-4 / referência)',key='imp_src_'+sub)
   reason=st.text_input('Justificativa da alocação do custo por padrão/seção',key='imp_reason_'+sub)
   if start and scale:
    try:
     sy=integer(start,'Início'); vals=schedule_values(sy,2026,len(SLOTS),scale)
     st.dataframe([{'ano':sy+i,'percentual':float(v/Decimal(scale)*100)} for i,v in enumerate(vals[:2026-sy+1])],hide_index=True)
    except ValueError as e:st.warning(str(e))
   configs[sid]={'start':start,'scale':scale,'finance':fin,'economic':eco,'source':source,'cost_reason':reason}
  approve=st.checkbox('Conferi os vínculos, início original, unidade e alocação dos custos. Autorizo apenas a geração do plano preliminar; nenhum MDB será gravado.',key='imp_approve_'+token)
  if approve:
   for sid,cfg in configs.items():
    observed=effective_start(code,sid)
    if observed is not None and integer(cfg['start'],'Início efetivo')!=observed:raise ValueError(f'Padrão {sid}: início efetivo observado {observed}; confira os relatórios originais.')
   plan=prepare_plan(pj,std,net,selected,configs,ba,pinfo)
   st.dataframe(plan['alteracoes_propostas'],hide_index=True,use_container_width=True)
   st.warning('Plano não executável no HDM-4. STARTYEAR, EFF_YEAR, ano-base da análise e campos não autorizados permanecem intactos. A aba 09 reconstrói e valida o plano antes de gravar cópias isoladas.')
   st.download_button('Baixar pacote de retificação dos Improvements (.zip)',export_plan(plan,dbs),file_name=f'aba8_{code}_improvements_PRELIMINAR.zip',mime='application/zip',key='imp_export_'+token)
  else:st.info('Após preencher e conferir os campos, marque a autorização para gerar o pacote de auditoria.')
 except Exception as e:st.error('Não foi possível preparar a retificação dos Improvements: '+str(e))
