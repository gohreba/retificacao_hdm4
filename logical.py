"""Quadros Lógicos Individuais: draft only, preserve source workbook and formula cells.
No MDB writes. Explicit period, traffic provenance, and dimensional conventions.
"""
import csv, io, json, math, re, posixpath, zipfile, calendar
from itertools import product
from core import norm, sha, xlsx_read
from catalog import CATALOG
from dashboard import load_package, base_checks
from budget import xml, dump, Q, R
from lxml import etree as E

VERSION='1.6.5'
# Exact individual sheet names, normalized as in core.xlsx_read. No general sheets.
PROFILES={
 'SC-110':('sc-110, pomerode - pe da serra',('pomerode','pe da serra','variacao'),2021),
 'SC-283':('sc-283, aguas de chapeco - palm',('aguas de chapeco','palmitos','sem recape'),2021),
 'B2_SC-283':('227_sc-283_arvoredo-chapeco',('chapeco','arvoredo'),2023),
 'B2_SC-150_SC-390':('144_sc-150_capinzal-piratuba',('capinzal','piratuba'),2023),
 'B2_SC-465':('463_sc-465_macieira-arroio30',('macieira','arroio'),2023),
 'B2_SC-156':('365_sc-156_div.sc-pr-s.domingos',('domingos',),2023),
 'B3_SC-305':('s. l. oeste - campo ere',('campo ere','lourenco'),2024),
 'B3_SC-492':('s. m. boa vista - romelandia',('romelandia','boa vista'),2024),
 'B3_SC-120':('lebon regis - curitibanos',('lebon regis','curitibanos'),2024),
}
CLASSES=('VL','ON','VC1','VC2')
ROW_LABELS={'volume':'volume de trafego','speed':'velocidade media','time':'tempo de viagem','cost':'custos','maintenance':'custo de manutencao','iri':'indice de irregularidade','co2':'emissao de co2','los':'nivel de servico'}

def require(ok,msg):
 if not ok: raise ValueError(msg)

def finite(v):
 x=float(v);require(math.isfinite(x),'Valor não finito.');return x

def csv_read(raw):
 require(len(raw)<15_000_000,'CSV acima de 15 MB.')
 return list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig')),delimiter=';'))

def csv_out(rows):
 f=io.StringIO(); w=csv.DictWriter(f,fieldnames=list(rows[0]),delimiter=';');w.writeheader();w.writerows(rows);return f.getvalue().encode('utf-8-sig')

def safe_zip(raw):
 require(len(raw)<50_000_000,'Arquivo acima de 50 MB.')
 z=zipfile.ZipFile(io.BytesIO(raw)); names=z.namelist()
 require(len(names)==len(set(names)) and sum(i.file_size for i in z.infolist())<180_000_000,'ZIP duplicado ou muito grande.')
 return z

def check_study(c,code):
 name=norm(c['study']);
 if code=='B2_SC-156':
  from sc156 import is_study
  require(is_study(c['study']),'Variante SC-156 com Mariópolis obrigatória.');return
 known_alias=code=='B3_SC-305' and name in {norm('Restauração SC-350, S. L. Oeste - Campo Erê'),norm('Restauração SC-305, S. L. Oeste - Campo Erê')};require(known_alias or all(t in name for t in PROFILES[code][1]),'Nome/variante do estudo não corresponde ao projeto selecionado: '+c['study'])
 # SC-283 must not conflate the two projects. All others also verify road identifier when available.
 road=code.split('_')[1] if code.startswith(('B2_','B3_')) else code
 require(known_alias or norm(road) in name or (code=='B2_SC-150_SC-390' and 'sc-390' in name),'Rodovia do estudo não corresponde ao cadastro.')

def sheet_xml(z,sheet):
 wb=xml(z.read('xl/workbook.xml'));rel=xml(z.read('xl/_rels/workbook.xml.rels'))
 target=next(s for s in wb.find(Q('sheets')) if norm(s.get('name'))==sheet)
 path=next(r.get('Target') for r in rel if r.get('Id')==target.get(f'{{{R}}}id'));path=path.lstrip('/') if path.startswith('/') else posixpath.normpath(posixpath.join('xl',path))
 return wb,path,xml(z.read(path))

def layout(template,code):
 with safe_zip(template): pass
 sheets=xlsx_read(template); target=PROFILES[code][0];require(target in sheets,'Aba individual não localizada no modelo: '+target)
 d=sheets[target]; b1=not code.startswith(('B2_','B3_')); h=1 if b1 else 2
 require(norm(d.get('C'+str(h),''))=='indicadores','Cabeçalho incompatível.')
 require(('situacao atual' if b1 else 'base') in norm(d.get('F'+str(h),'')) and ('alvo' if b1 else 'projeto') in norm(d.get('G'+str(h),'')),'Colunas F/G incompatíveis.')
 rows={}
 for r in range(h+1,13 if b1 else 17):
  label=norm(d.get('C'+str(r),''))
  for k,prefix in ROW_LABELS.items():
   if label.startswith(prefix):
    require(k not in rows,'Indicador duplicado.');rows[k]=r
 require({'volume','speed','time','cost','maintenance','iri'}<=set(rows),'Layout incompleto.')
 return target,d,h,rows

def traffic_data(raw,c,code,planned=False):
 """CSV standardized from actual reports, or existing tab 07 plan, never inferred from costs."""
 check_study(c,code)
 if planned:
  with safe_zip(raw) as z:
   a=json.loads(z.read('auditoria_trafego.json')); require(a.get('efeitos')==2027,'Ano de efeitos incompatível no pacote da aba 07.')
   if code in ('SC-110','SC-283'):
    from core import PROJECTS
    require(norm(a.get('projeto',''))==norm(PROJECTS[code]['name']) and a.get('contrato')==PROJECTS[code]['contract'],'Pacote de tráfego de outro projeto.')
   else: require(all(t in norm(a.get('projeto','')) for t in PROFILES[code][1]),'Pacote de tráfego de outro projeto.')
   require('trafego_anual_base_projeto.csv' in z.namelist(),'ZIP da aba 07 não contém série anual completa. O plano de tráfego não equivale a AADT efetivo; importe o relatório MT AADT (by Vehicle).')
   rr=csv_read(z.read('trafego_anual_base_projeto.csv'))
 else:rr=csv_read(raw)
 result={}
 for r in rr:
  s=r['secao'].strip()
  if planned:s=re.split(r'\s+-\s+',s,maxsplit=1)[0].strip()
  y=int(r['ano']);k=(s,r['classe'].strip().upper(),y)
  require(s in c['sections'] and k[1] in CLASSES,'Seção ou classe do tráfego incompatível: '+str(k))
  require(k not in result,'Tráfego duplicado: '+str(k))
  from sc156 import expected_pairs
  allowed={alt for sec,alt in expected_pairs(c) if sec==s}
  require(all(not str(r.get('vmd_'+alt.lower(),'')).strip() for alt in {'BASE','PROJETO'}-allowed),'Seção inexistente na alternativa deve ficar vazia.')
  result[k]={alt:finite(r['vmd_'+alt.lower()]) for alt in allowed}
  require(min(result[k].values())>=0,'VMD negativo.')
 return result

def index(c,kind):return {(r['secao'],r['alternativa'],r['ano'],r['classe'],r['indicador']):r['retificado'] for r in c['matched'][kind]}

def traffic_metrics(c,t,alt,y,cost='voc_unit',days_mode='365'):
 require(y in c['years'],'Ano não disponível na simulação.')
 sections=c['sections']; keys=list(product(sections,CLASSES,[y]));require(all(k in t for k in keys),'Tráfego incompleto por seção/classe em '+str(y))
 speed=index(c,'speed');ruc=index(c,'ruc'); L=sum(sections.values()); km=hours=costs=0.
 for s,k,yy in keys:
  n=t[s,k,yy][alt];v=speed[s,alt,yy,k,'velocidade'];u=ruc[s,alt,yy,k,cost]
  require(n==0 or v>0,'Velocidade não positiva com tráfego.');require(u>=0,'Custo unitário negativo.')
  w=n*sections[s];km+=w;hours+=w/v if n else 0;costs+=w*u
 require(km>0 and hours>0,'Sem demanda positiva no ano selecionado.')
 days=366 if days_mode=='calendario' and calendar.isleap(y) else 365
 n=km/L; v=km/hours
 return {'volume':n*days,'speed':v,'time':60*L/v,'cost_km':costs/km,'cost_route':costs/n,'vkt_dia':km,'vht_dia':hours,'voc_ou_ruc_dia':costs,'dias':days,'vmd_equiv':n}

def traffic_cost_check(c,t,alt,y,days_mode='365'):
 # Diagnostic: compare reconstructed yearly VOC against reported aggregate VOC.
 # Small differences may reflect rounding / annualization / report convention.
 tm=traffic_metrics(c,t,alt,y,'voc_unit',days_mode)
 reconstructed=tm['voc_ou_ruc_dia']*tm['dias']; idx=index(c,'agency')
 reported=sum(idx[s,alt,y,'','voc'] for s in c['sections'])
 return {'alternativa':alt,'ano':y,'VOC reconstruído (R$)':reconstructed,'VOC relatório (R$)':reported,'diferença (%)':100*(reconstructed/reported-1) if reported else None}

def maintenance(c,alt,a,b,unit,rule,t=None,days_mode='365'):
 require(a<=b and set(range(a,b+1))<=set(c['years']),'Período de manutenção fora dos relatórios.')
 L=sum(c['sections'].values()); idx=index(c,'agency')
 total=sum(idx[s,alt,y,'',m] for s in c['sections'] for y in range(a,b+1) for m in ('recurrent','special'))
 u=norm(unit).replace(' ','')
 if u=='r$/km':
  require(rule in ('total/km','media anual/km'),'Confirme custo acumulado ou médio anual por km.')
  return total/L/(b-a+1 if rule=='media anual/km' else 1)
 if u=='r$xmilhoes':return total/1e6
 if u in ('r$/veiculo','r$/(veic.dia)'):
  require(rule=='total/veiculos_equivalentes' and u=='r$/veiculo','Unidade de manutenção exige definição expressa; use complemento validado.')
  require(t is not None,'Tráfego anual necessário para o denominador.')
  n=sum(traffic_metrics(c,t,alt,y,days_mode=days_mode)['volume'] for y in range(a,b+1));require(n>0,'Denominador nulo.')
  return total/n
 raise ValueError('Unidade de manutenção não mapeada: '+unit)

def build_preview(template,c,code,traffic=None,traffic_source='',base_year=None,project_year=2027,period=None,cost='voc_unit',days_mode='365',maintenance_rule=None,supplement=None):
 check_study(c,code);sheet,d,h,rows=layout(template,code)
 require(cost in ('voc_unit','ruc_unit'),'Escolha VOC ou RUC.');require(days_mode in ('365','calendario'),'Convenção de dias inválida.')
 require(base_year is None or base_year in c['years'],'Ano BASE fora do horizonte.')
 require(project_year in c['years'] and project_year>=2027,'Ano de Projeto fora do horizonte ou anterior aos efeitos.')
 b1=h==1; out=[]
 with safe_zip(template) as z:
  _,_,root=sheet_xml(z,sheet);cells={x.get('r'):x for x in root.iter(Q('c'))}
 formulas={a:x.findtext(Q('f')) for a,x in cells.items() if x.find(Q('f')) is not None}
 for col,alt,y in [('F','BASE',base_year),('G','PROJETO',project_year)]:
  tm=None;err='Tráfego por classe e seção não informado.'
  if y is None:err='Referência histórica preservada; não substituir por ano diferente sem autorização.'
  elif traffic is not None:
   try:tm=traffic_metrics(c,traffic,alt,y,cost,days_mode)
   except (KeyError,ValueError) as e:err=str(e)
  for metric,r in rows.items():
   addr=col+str(r);unit=str(d.get('D'+str(r),''));val=None;source='';method='';reason='Exige relatório específico/valor validado.';ref=str(y) if y else str(PROFILES[code][2])
   if metric in ('volume','speed','time','cost'):
    reason=err
    if tm:
     if metric=='cost':
      u=norm(unit).replace(' ','');require(u in ('r$/veic.km','r$/veic'),'Unidade de custo não reconhecida: '+unit)
      val=tm['cost_km' if u=='r$/veic.km' else 'cost_route'];method=cost+' ponderado por veículo-km'+(' × extensão total' if u=='r$/veic' else '')
     else:
      val=tm[metric];method={'volume':'Σ(VMD×km)/Σkm × dias (veículos equivalentes; não é soma de fluxos)','speed':'Σ(VMD×km)/Σ(VMD×km/velocidade)','time':'60×extensão/velocidade equivalente'}[metric]
     source='Aba 10 retificada + '+traffic_source;reason=''
   elif metric=='maintenance' and period is not None and (col!='F' or y is not None):
    a,b=period;ref=f'{a}–{b}'
    try:val=maintenance(c,alt,a,b,unit,maintenance_rule,traffic,days_mode);source='Aba 10 — recurrent + special, sem capital';method='Soma do período; unidade '+unit+'; '+str(maintenance_rule or 'total');reason=''
    except (ValueError,KeyError) as e:reason=str(e)
   if y is None:val=None;reason='Referência histórica preservada; não substituir por ano diferente sem autorização.'
   formula=formulas.get(addr,'');new_formula=''
   if formula and val is not None:
    if metric=='volume' and re.fullmatch(r'\s*[0-9]+(?:\.[0-9]+)?\s*\*\s*(?:365|366)\s*',formula) and tm:
     new_formula=f"{tm['vmd_equiv']:.15g}*{tm['dias']}"
    else:val=None;reason='Fórmula original protegida; revisão manual necessária.'
   if addr not in cells:val=None;reason='Célula não existente no modelo.'
   out.append(dict(celula=addr,formula_original=formula,formula_nova=new_formula,indicador=str(d.get('C'+str(r),'')),unidade=unit,alternativa=alt,referencia=ref,original=d.get(addr,''),proposto=val,fonte=source,metodo=method,pendencia=reason,status='CALCULADO_PRELIMINAR' if val is not None else 'PENDENTE'))
 if supplement:
  allowed={r['celula']:r for r in out}; seen=set()
  for s in supplement:
   addr=s['celula'].upper().strip();require(addr in allowed and addr not in seen,'Complemento fora dos indicadores permitidos ou duplicado: '+addr);seen.add(addr)
   r=allowed[addr];require(r['proposto'] is None and not r['formula_original'] and addr in cells,'Complemento não pode sobrescrever cálculo, fórmula ou célula ausente: '+addr)
   require(norm(s['unidade'])==norm(r['unidade']) and s['fonte'].strip() and s['referencia'].strip(),'Complemento exige unidade, referência e fonte: '+addr)
   v=s['valor'].strip();require(bool(v),'Complemento vazio.')
   if addr[1:]==str(rows.get('los')):require(v.upper() in 'ABCDEF' and len(v)==1,'Classe de serviço inválida.');v=v.upper()
   else:v=finite(v);require(v>=0,'Indicador negativo.')
   r.update(proposto=v,fonte=s['fonte'],referencia=s['referencia'],metodo='Valor conferido externamente; não calculado pelo app',pendencia='',status='COMPLEMENTO_INFORMADO')
 return sheet,d,h,out

def patch_template(template,sheet,h,updates,project_year,base_year=None):
 """Preserve other sheets, style IDs, formulas and external relationships byte-for-byte.
 Only write existing literal cells and explicitly audited constant-only VMD annualization formulas. Full recalc on Excel open; general not validated.
 """
 with safe_zip(template) as z:
  wb,path,root=sheet_xml(z,sheet);cells={c.get('r'):c for c in root.iter(Q('c'))}
  def write(addr,v,new_formula='',old_formula=''):
   require(addr in cells,'Célula ausente no modelo: '+addr);c=cells[addr];f=c.find(Q('f'))
   if f is not None:
    require(new_formula and f.text==old_formula and re.fullmatch(r'\s*[0-9]+(?:\.[0-9]+)?\s*\*\s*(?:365|366)\s*',f.text or '') and not f.attrib,'Célula de fórmula protegida: '+addr)
    f.text=new_formula
   for node in list(c):
    if node.tag in (Q('v'),Q('is')):c.remove(node)
   if isinstance(v,str):c.set('t','inlineStr');E.SubElement(E.SubElement(c,Q('is')),Q('t')).text=v
   else:c.attrib.pop('t',None);E.SubElement(c,Q('v')).text=str(finite(v))
  for r in updates:write(r['celula'],r['proposto'],r.get('formula_nova',''),r.get('formula_original',''))
  # Never label retained values as if they all refer to the newly simulated year.
  if any(r['celula'].startswith('G') for r in updates):write('G'+str(h),'Situação Alvo — prévia parcial' if h==1 else 'Situação PROJETO — prévia parcial')
  if any(r['celula'].startswith('F') for r in updates):write('F'+str(h),'Situação Atual/BASE — prévia parcial' if h==1 else 'Situação BASE — prévia parcial')
  # Keep existing descriptions verbatim: any old reference year is flagged in the audit.
  cp=wb.find(Q('calcPr'))
  if cp is None:cp=E.SubElement(wb,Q('calcPr'))
  cp.set('fullCalcOnLoad','1');cp.set('forceFullCalc','1');cp.set('calcMode','auto')
  out=io.BytesIO()
  with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as dest:
   for info in z.infolist():dest.writestr(info,dump(root) if info.filename==path else dump(wb) if info.filename=='xl/workbook.xml' else z.read(info.filename))
  return out.getvalue()

def export_logical(template,c,code,preview,chosen,project_year,base_year,settings):
 sheet,d,h,rows=preview; selected=[r for r in rows if r['celula'] in chosen and r['proposto'] is not None]
 require(selected and len(selected)==len(set(chosen)),'Selecione somente células calculadas/complementadas.')
 result=patch_template(template,sheet,h,selected,project_year,base_year)
 # Verify that numeric/string values were written and other workbook parts are preserved.
 new=xlsx_read(result)[sheet]
 for r in selected:
  v=r['proposto'];got=new[r['celula']];require(got==v if isinstance(v,str) else math.isclose(float(got),v,rel_tol=1e-12,abs_tol=1e-10),'Releitura divergente: '+r['celula'])
 auditrows=[{**r,'status_exportacao':'ATUALIZADO_PRELIMINAR' if r['celula'] in chosen else 'PRESERVADO_NAO_REVALIDADO'} for r in rows]
 # Explicit inventory of non-model indicators and ATUAL, not silently validated.
 for r in range(h+1,13 if h==1 else 17):
  if not d.get('C'+str(r)) and r!=12:continue
  for col in ('FG' if h==1 else 'FGH'):
   addr=col+str(r)
   if any(x['celula']==addr for x in auditrows) or addr not in d:continue
   auditrows.append(dict(celula=addr,formula_original='',formula_nova='',indicador=str(d.get('C'+str(r),'Variação ISS')),unidade=str(d.get('D'+str(r),'')),alternativa={'F':'BASE/ATUAL histórico','G':'PROJETO/ALVO','H':'ATUAL'}[col],referencia='Modelo original',original=d[addr],proposto=None,fonte='',metodo='',pendencia='Indicador fora do cálculo automático; conferir atualização e fonte.',status='PENDENTE',status_exportacao='PRESERVADO_NAO_REVALIDADO'))
 audit={'versao':VERSION,'status':'PRELIMINAR_PARCIAL_NAO_APROVADO','projeto_codigo':code,'estudo':c['study'],'datas':c['dates'],'aba':sheet,'sha_modelo':sha(template),'sha_saida':sha(result),'sha_comparacao':c.get('package_sha256'),'fontes_hdm':c['sources'],'cabecalhos_originais':{col:d.get(col+str(h),'') for col in ('FG' if h==1 else 'FGH')},'settings':settings,'base_checks':base_checks(c),'alertas_comparador':c['flags'],'celulas':auditrows,'ressalvas':['Somente a aba individual selecionada foi modificada. QL Geral e outros projetos não foram validados.','Células não atualizadas, inclusive empregos, população, ISS, extensão e situação ATUAL, foram preservadas sem revalidação.','Descrições originais e células preservadas podem mencionar datas antigas: revisar antes de entregar. Os anos dos valores atualizados estão na auditoria, não se aplicam a toda a coluna.','Tráfego da aba 07 é projeção, não resultado efetivo do HDM-4.','Confirme ponderação, períodos, unidade monetária e custos finais com o fiscal.']}
 name=f'aba11_{code}_Quadro_Logico_Individual_PRELIMINAR.xlsx';out=io.BytesIO()
 with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
  z.writestr(name,result);z.writestr('auditoria_quadro_logico.json',json.dumps(audit,ensure_ascii=False,indent=2));z.writestr('indicadores_celulas.csv',csv_out(auditrows));z.writestr('LEIA-ME.txt','\n'.join(audit['ressalvas']))
 return result,out.getvalue(),name


def show_logical(st,scope='standalone11',contract=None,code=None,template=None):
 st.subheader('11 — Quadros Lógicos Individuais')
 st.warning('Saída preliminar parcial. Não altera os originais, não consolida o QL Geral e não substitui validação do fiscal. Campos sem fonte permanecem como no modelo, explicitamente não revalidados na auditoria.')
 if contract is None:contract=st.selectbox('Contrato BNDES',list(CATALOG),key=scope+'_contract')
 if code is None:code=st.selectbox('Projeto',list(CATALOG[contract]),format_func=lambda k:CATALOG[contract][k],key=scope+'_code_'+contract)
 st.caption(CATALOG[contract][code]);key=scope+'_'+code
 uploaded=st.file_uploader('Modelo original de Quadros Lógicos (.xlsx)',type=['xlsx'],key=key+'_template')
 raw=uploaded.getvalue() if uploaded else template
 cmp=st.file_uploader('ZIP da aba 10 — comparação original × retificado',type=['zip'],key=key+'_cmp')
 if not raw or not cmp:return
 try:
  c=load_package(cmp.getvalue());check_study(c,code);_,d,h,rows=layout(raw,code)
  st.write('Estudo:',c['study'],'| execução retificada:',c['dates'][1]);st.dataframe(base_checks(c),hide_index=True)
  if c['flags']:st.warning('Alertas da comparação: '+' | '.join(c['flags']))
  if any(r['Registros divergentes'] for r in base_checks(c)):st.warning('A Base diverge; conferir antes de utilizar os resultados.')
  token=key+'_'+sha(raw)+'_'+sha(cmp.getvalue())
  ys=c['years']; bdefault=PROFILES[code][2]; opts=[None]+ys
  by=st.selectbox('Referência BASE — ano simulado (ou preservar referência original)',opts,index=opts.index(bdefault) if bdefault in opts else 0,format_func=lambda y:str(y) if y else 'Preservar referência original',key=token+'_base')
  if by is None:st.info('Ano histórico do modelo não será substituído por outro ano automaticamente.')
  pyears=[y for y in ys if y>=2027];require(pyears,'Sem ano pós-conclusão nos resultados.')
  py=st.selectbox('Ano PROJETO — primeiro ano de efeitos ou referência aprovada',pyears,key=token+'_proj')
  typ=st.radio('Fonte dos pesos de tráfego',['Sem tráfego','CSV de AADT efetivo conferido','ZIP da aba 07 — projeção preliminar','Relatório XLS de AADT — mapeamento guiado'],key=token+'_type')
  traffic=None;source='';thash=None;report_meta=[]
  from report_inputs import guided, aggregate, show_dashboard
  if typ.startswith('Relatório XLS'):
   x=guided(st,c,'aadt',token+'_aadt')
   if x:
    traffic,meta=x;report_meta.append(meta);source='XLS AADT — '+meta['arquivo'];thash=meta['sha256']
  elif typ!='Sem tráfego':
   planned=typ.startswith('ZIP');tf=st.file_uploader('Pacote da aba 07' if planned else 'CSV normalizado de AADT',type=['zip'] if planned else ['csv'],key=token+'_traffic_'+typ)
   if not planned:
    st.download_button('Baixar modelo CSV de tráfego',csv_out([dict(secao=s,classe=k,ano=y,vmd_base='',vmd_projeto='') for s,k,y in product(c['sections'],CLASSES,ys)]),file_name=f'aba11_{code}_modelo_trafego.csv',key=token+'_traffic_model')
   if tf:
    traffic=traffic_data(tf.getvalue(),c,code,planned);source=typ+' — '+tf.name;thash=sha(tf.getvalue())
    if planned:st.warning('Os pesos são projetados, não medidos no RunData. Valide o AADT efetivo antes da entrega.')
  cost=st.radio('Custo de transporte',['voc_unit','ruc_unit'],format_func=lambda v:'VOC — custo operacional' if v=='voc_unit' else 'RUC — VOC + custo de tempo',key=token+'_cost')
  days=st.radio('Anualização do VMD',['365','calendario'],format_func=lambda v:'365 dias/ano' if v=='365' else 'Dias reais do calendário',key=token+'_days')
  checks=[]
  if traffic is not None:
   for alt,y in [('BASE',by),('PROJETO',py)]:
    if y is not None:
     try:checks.append(traffic_cost_check(c,traffic,alt,y,days))
     except (KeyError,ValueError) as e:st.warning('Conciliação de tráfego indisponível: '+str(e))
   if checks:
    st.dataframe(checks,hide_index=True);st.caption('Conciliação diagnóstica do VOC agregado; divergências podem resultar de arredondamentos, convenção anual ou volumes não efetivamente simulados.')
    if any(abs(r['diferença (%)'] or 0)>1 for r in checks):st.warning('Diferença de VOC superior a 1% (limiar de investigação, não critério de aprovação). Confira a demanda e as unidades.')
  st.caption('Volume equivalente = veículo-km/dia ÷ extensão × dias; velocidade = veículo-km/veículo-hora; tempo = extensão/velocidade; custo ponderado por veículo-km. Não somar VMD das seções.')
  period=None;rule=None
  if st.checkbox('Calcular manutenção para período expressamente definido',key=token+'_maint'):
   a,b=st.select_slider('Período de manutenção (inclusive)',options=ys,value=(ys[0],ys[-1]),key=token+'_period');period=(a,b)
   rule=st.selectbox('Critério de manutenção',['total/km','media anual/km','total/veiculos_equivalentes'],key=token+'_rule')
   st.caption('Unidade do modelo: '+str(d.get('D'+str(rows['maintenance'])))+'; R$ milhões usa soma do período/1 milhão. R$/(veíc.dia) exige complemento externo. Não extrapolar anos faltantes.')
  sup=st.file_uploader('Complementos validados — IRI, CO₂, NS ou manutenção pendente (.csv, opcional)',type=['csv'],key=token+'_sup')
  st.download_button('Baixar modelo CSV de complementos',b'celula;valor;unidade;referencia;fonte\n',file_name=f'aba11_{code}_modelo_complementos.csv',key=token+'_supmodel')
  supplements=csv_read(sup.getvalue()) if sup else []
  with st.expander('Relatórios complementares XLS — importação guiada'):
   for kind in ('iri','co2'):
    if kind not in rows:continue
    x=guided(st,c,kind,token+'_'+kind)
    if not x:continue
    data,meta=x;report_meta.append(meta);unit=str(d.get('D'+str(rows[kind])))
    target_sheet=PROFILES[code][0]
    with safe_zip(raw) as zz:
     _,_,root=sheet_xml(zz,target_sheet);target_cells={n.get('r'):n for n in root.iter(Q('c'))}
    interval=None
    if kind=='co2':
     if not st.checkbox('Definir período acumulado de emissões',key=token+'_co2period_on'):continue
     interval=st.select_slider('Período de emissões (inclusive)',options=ys,value=(py,py),key=token+'_co2period')
    for col,alt,y in [('F','BASE',by),('G','PROJETO',py)]:
     if y is None:continue
     addr=col+str(rows[kind])
     if addr not in target_cells or target_cells[addr].find(Q('f')) is not None:
      st.warning('Célula '+addr+' ausente ou com fórmula protegida; não será sobrescrita.');continue
     years=list(range(interval[0],interval[1]+1)) if interval else [y]
     val=aggregate(data,c,kind,meta['unidade'],alt,years,unit)
     supplements.append({'celula':col+str(rows[kind]),'valor':str(val),'unidade':unit,'referencia':f'{years[0]}–{years[-1]}' if len(years)>1 else str(years[0]),'fonte':meta['arquivo']+' | SHA256 '+meta['sha256']+' | '+('IRI ponderado por extensão' if kind=='iri' else 'Soma anual por seção; conversão de massa para toneladas')})
  preview=build_preview(raw,c,code,traffic,source,by,py,period,cost,days,rule,supplements)
  rr=preview[-1];valid=[r['celula'] for r in rr if r['proposto'] is not None];st.dataframe(rr,hide_index=True,use_container_width=True)
  with st.expander('Dashboard dos indicadores — comparação por unidade',expanded=False):
   show_dashboard(st,rr,token)
  st.metric('Células com proposta',len(valid));st.caption('As demais células permanecem no modelo sem validação. As descrições antigas e o QL Geral exigem revisão.')
  chosen=st.multiselect('Células a atualizar',valid,default=valid,key=token+'_selected_'+sha(json.dumps(rr,ensure_ascii=False).encode()))
  settings={'base_year':by,'project_year':py,'period':period,'maintenance_rule':rule,'cost':cost,'days':days,'traffic_source':source,'sha_traffic':thash,'sha_complementos':sha(sup.getvalue()) if sup else None,'conciliacao_voc':checks,'relatorios_complementares':report_meta}
  if st.checkbox('Conferi projeto, fonte, pesos, referências, unidade e critérios; autorizo somente exportação preliminar parcial.',key=token+'_approved_'+sha(json.dumps([settings,chosen]).encode())) and chosen:
   result,bundle,name=export_logical(raw,c,code,preview,chosen,py,by,settings)
   st.download_button('Baixar cópia do modelo com quadro individual preenchido (.xlsx)',result,file_name=name,key=token+'_xlsx')
   st.download_button('Baixar quadro individual + auditoria (.zip)',bundle,file_name=f'aba11_{code}_Quadro_Logico_Individual_PRELIMINAR.zip',key=token+'_zip')
 except Exception as e:st.error('Quadro Lógico bloqueado: '+str(e))
