"""Perfis de expansão v1.7.6, baseados nos seis pares de inspeção recebidos.
Planejamento condicionado; nenhuma inferência de custo de obra a partir de consultoria.
"""
from pathlib import Path
from decimal import Decimal as D, ROUND_HALF_UP
import json,re,math,copy
from core import norm,sha,canonical
from arvoredo import db_fingerprint
from improvements import rows,inspect_links,require,scale_hint,schedule_values,SLOTS
from mdb_writer import PKEY,DKEY,VKEY,bykey,balanced_comp
PROFILES=json.loads(Path(__file__).with_name('expansion_profiles.json').read_text())
CLASSES={'0':'VC2','1':'VC1','2':'ON','3':'VL'}
ALIASES={'B3_SC-120':{'instalacoes e trabalhos':'instalacoes e trabalhos preliminares'},'B3_SC-305':{'instalacoes e trabalhos':'infraestrutura'},'B2_SC-465':{'instalacoes e trabalhos':'instalacoes e trabalhos preliminares'},'B3_SC-492':{'obras de contencao':'contencao','instalacoes e trabalhos':'trabalhos preliminares','administracao local':'administracao'}}
# Correct an observed spelling error only in the specific profile.
ALIASES['B3_SC-492']['servicos diversos']=canonical('Serviçõs diversos')
def need(ok,msg):
 if not ok:raise ValueError(msg)
def contract(s):
 m=re.search(r'ct\s*-?\s*(\d+)\s*/\s*(\d{4})',str(s),re.I)
 return f'CT-{int(m[1]):05d}/{m[2]}' if m else None

def budget_profile(code,w,m,wbhash):
 p=PROFILES[code];b=w['orcamento'];expected=p['contract'];actual=contract(m['contract'])
 need(actual==expected,f'Medição de obra esperada {expected}; recebida {actual}. Não usar medição de consultoria como custo da obra.')
 need(not any(norm(r['grupo'])=='consultoria' for r in m['rows']),'Medição de consultoria: anexar execução da obra.')
 c=contract(b.get(p['contract_cell']));h=contract(b.get(p['header_cell']))
 # SC-156 has contradictory labels; correction/confirmation of scope is required, not a guessed contract.
 need(c==expected and h==expected,f'Contrato divergente na planilha: {p["header_cell"]}={h}, {p["contract_cell"]}={c}, medição={actual}. Corrija a identificação no Excel original ou obtenha confirmação documental antes de prosseguir.')
 total=p['total'];sup=p['sup'];summ=p['summary'];length=p['budget_length'];gr=[]
 for r,name in p['rows'].items():
  need(norm(b.get('B'+r,''))==norm(name),'Layout do grupo B'+r+' diferente da inspeção.')
  val,f,fin=map(float,(b['C'+r],b['E'+r],b['F'+r]));need(all(math.isfinite(v) for v in (val,f,fin)) and val>=0 and f>0 and abs(val*f-fin)<.021,'Valores/fatores inválidos na linha '+r)
  gr.append(dict(celula='C'+r,grupo=name,original=val,fator=f))
 need(norm(b['B'+str(total)])=='total','Linha total incompatível.')
 need(abs(sum(x['original'] for x in gr)-float(b['C'+str(total)]))<.03,'Total dos grupos originais não concilia.')
 need(abs(sum(float(b['F'+r]) for r in p['rows'])-float(b['C'+str(summ[0])]))<.03,'Total financeiro da obra original não concilia.')
 need(abs(float(b['C'+str(summ[2])])-float(b['C'+str(summ[0])])-float(b['C'+str(summ[1])]))<.03,'Total financeiro global original não concilia.')
 need(abs(float(b['C'+str(summ[-1])])-.8*float(b['C'+str(summ[2])]))<.03,'Fator econômico original não é 80%.')
 need(abs(float(b['C'+str(summ[2])])/float(b['D'+str(summ[2])])-length)<.0001,'Denominador original diferente da inspeção.')
 return dict(project=p['name'],length=length,hashes={'workbook':wbhash},budget=gr,supervision_original=b['C'+str(sup)],supervision_factor=b['E'+str(sup)],supervision_cell='C'+str(sup),budget_layout={'total':total,'sup':sup,'summary':summ},group_aliases=ALIASES.get(code,{}))

def sc305_identity(dbs,p):
 # Only the two exact, coherent naming schemes are permitted. Compare every other
 # inspected attribute against the original reference; never approve by road number alone.
 pr=rows(dbs.get('projeto',{}),'Project');net=rows(dbs.get('rede',{}),'ROADNET')
 need(len(pr)==len(net)==1,'SC-305: Project ou ROADNET ausente/ambíguo.')
 current=pr[0];network=net[0]['NAME']
 need(norm(current['NETWORK'])==norm(network),f"Rede incompatível: Project.NETWORK exige {current['NETWORK']}; ROADNET.NAME recebido: {network}. Selecione São Lourenço–Campo Erê, não Abelardo Luz–Passos Maia.")
 legacy_network='BNDES 2024 - SC-350, S. L. Oeste - Campo Erê'
 new_network='SC-305, S. L. Oeste - Campo Erê'
 pair=(current['NAME'],network)
 if pair==(p['legacy_study'],legacy_network):return dbs
 need(pair==(p['study'],new_network),'SC-305: combinação de nomes não reconhecida; exporte nova inspeção.')
 # This is a comparison copy only: no writes or changes to source MDBs.
 normalized=copy.deepcopy(dbs)
 rows(normalized['projeto'],'Project')[0].update(NAME=p['legacy_study'],NETWORK=legacy_network)
 rows(normalized['rede'],'ROADNET')[0]['NAME']=legacy_network
 return normalized

def checked_dbs(code,dbs):
 p=PROFILES[code]
 compared=sc305_identity(dbs,p) if code=='B3_SC-305' else dbs
 for role,expected in p['fingerprints'].items():
  need(role in compared and db_fingerprint(compared[role])==expected,'MDB '+role+': conteúdo diferente da referência deste projeto. Exporte nova inspeção (aba 08).')
 pr,links,std=inspect_links(dbs['projeto'],dbs['padroes'],dbs['rede']);need(len(pr)==1 and norm(pr[0]['NAME']) in {norm(p['study']),norm(p.get('legacy_study',p['study']))},'Projeto incorreto.')
 need({l['secao'] for l in links}==set(p['targets']) and all(l['alternativa']=='PROJETO' and len(l['padroes'])==1 for l in links),'Vínculos não reconhecidos.')
 return pr,links,std

def check_schedule(code,report,schedule):
 p=PROFILES[code];need(norm(report['study']) in {norm(p['study']),norm(p.get('legacy_study',p['study']))},'Nome do relatório não corresponde ao MDB inspecionado.')
 need(report['years']==list(range(p['years'][0],p['years'][1]+1)),'Horizonte diferente do original.')
 expected=p['lengths']
 if code=='B2_SC-156':
  from sc156 import LENGTHS,TARGETS,pairs
  expected=LENGTHS;need({(r['secao'],r['alternativa']) for r in report['records']}==pairs(report['study'],expected),'Topologia BASE/PROJETO incompatível.')
  for sec in TARGETS:
   cap={r['ano']:r['capital'] for r in report['records'] if r['secao']==sec and r['alternativa']=='PROJETO'}
   need(set(y for y,v in cap.items() if v>.01)=={2023,2024,2025},'SC-156: cronograma original incompatível em '+sec)
   total=sum(cap.values());need(abs(total-expected[sec]*3876150.25)<=max(5, total*1e-6),'SC-156: custo original/km incompatível em '+sec)
   need(all(abs(cap[y]-total*f)<=max(2,total*1e-6) for y,f in [(2023,.2),(2024,.5),(2025,.3)]),'SC-156: parcelas originais incompatíveis em '+sec)
 need(set(report['lengths'])==set(expected) and all(abs(report['lengths'][k]-expected[k])<.011 for k in expected),'Seções/extensões divergentes; confira relatório e variante.')
 for r in schedule:
  if r['secao'] in p['targets']:need(r['inicio_capital'] is not None and r['inicio_capital']<=2026,'Sem início de capital válido para '+r['secao'])

def normal_traffic_diagnostic(dbs):
 """Read-only inventory; do not infer correspondence between different MDB ID domains."""
 sections=[{'secao':r.get('SECT_ID'),'descricao':r.get('SECT_NAME'),'extensao_km':r.get('LENGTH'),'ano_base':r.get('AADT_YEAR'),'MT_AADT_cadastrado':r.get('MT_AADT')} for r in rows(dbs['rede'],'SECTIONS')]
 groups={}
 for r in rows(dbs['rede'],'TRAFFIC'):
  if str(r.get('VEH_CAT'))!='0':continue
  k=(str(r.get('SEC_ID')),str(r.get('YEAR_IDX')),str(r.get('YEAR')))
  g=groups.setdefault(k,{'SEC_ID_TRAFFIC':k[0],'YEAR_IDX':k[1],'ano':k[2],'AADT_classificado_total':0.0})
  v=float(r['AADT']);col='VEH_ID_'+str(r['VEH_ID']);g[col]=g.get(col,0.0)+v;g['AADT_classificado_total']+=v
 return {'sections':sections,'traffic':list(groups.values())}

def traffic_plan(code,dbs,annual_confirmed=False):
 p=PROFILES[code];checked_dbs(code,dbs);pj=dbs['projeto'];per=rows(pj,'Prj_divPeriods');div=rows(pj,'Prj_sectPeriodsDiv');val=rows(pj,'Prj_sectPeriodsDivVals');ops=[];details=[];series=[]
 if code=='B2_SC-156':
  from sc156 import traffic
  return traffic(dbs,annual_confirmed)
 need(not rows(pj,'Prj_generatedTraffic'),'Tráfego gerado exige tratamento específico.')
 if not per:
  # Placeholder rows may exist but no active diversion period; retain exactly.
  need(all(D(r['NEW_AADT'])==0 for r in div),'Há volumes em períodos não ativos: revisar.')
  return [],[{'criterio':'Sem período de desvio ativo. Preservar integralmente a rede, frota e taxas de crescimento.'}],[]
 need(annual_confirmed,'Confirme no HDM-4 que o tipo de crescimento dos períodos de desvio é Annual % increase e confira os IDs das categorias da frota.')
 sec={r['SEC_ID']:r['SECTION_ID'] for r in rows(pj,'Prj_selSections')};end=p['years'][1]
 def one(rs,**kw):
  a=[r for r in rs if all(r.get(k)==v for k,v in kw.items())];need(len(a)==1,'Registro ausente/duplicado: '+str(kw));return a[0]
 def update(table,key,r,f,new):
  if str(new)!=r[f]:ops.append(dict(role='projeto',table=table,key=bykey(r,key),action='UPDATE',field=f,old=r[f],new=str(new)))
 def insert(table,key,r):ops.append(dict(role='projeto',table=table,key=bykey(r,key),action='INSERT',field='',old='',new='',row=r))
 def event(a,pid,s):
  r=one(div,ALTTIVE_ID=a,DIVPD_ID=pid,SEC_ID=s);need(r['GROWTHTYPE'] in ('0','3'),'Tipo de crescimento não previsto.');v={k:one(val,ALTTIVE_ID=a,DIVPD_ID=pid,SEC_ID=s,VEH_ID=k) for k in CLASSES};comp={k:D(x['COMP']) for k,x in v.items()};tot=sum(comp.values());q=D(r['NEW_AADT']);need(q>=0 and abs(tot-100)<D('.11'),'Composição original não fecha 100% para '+s)
  return r,v,{k:q*comp[k]/tot for k in v},{k:D(x['GROWTH'])/100 for k,x in v.items()}
 pp=sorted([r for r in per if r['ALTTIVE_ID']=='1'],key=lambda r:int(r['START_YEAR']));bb=sorted([r for r in per if r['ALTTIVE_ID']=='0'],key=lambda r:int(r['START_YEAR']));need(pp and pp[0]['START_YEAR']=='2026','Primeira abertura Projeto não é 2026.')
 first=pp[0];pid=first['DIVPD_ID'];shared=bool(bb)
 if shared:
  need(code=='B2_SC-150_SC-390' and len(pp)==2 and len(bb)==2 and bb[0]['START_YEAR']=='2026','Perfil de períodos compartilhados não reconhecido.')
  future=pp[1];fid=future['DIVPD_ID'];newid=str(max(int(r['DIVPD_ID']) for r in pp)+1)
  insert('Prj_divPeriods',PKEY,{**future,'DIVPD_ID':newid});update('Prj_divPeriods',PKEY,future,'START_YEAR',2027);update('Prj_divPeriods',PKEY,future,'DESC','Obra retificada 2027');update('Prj_divPeriods',PKEY,first,'DESC','Outras obras 2026')
 else:
  update('Prj_divPeriods',PKEY,first,'START_YEAR',2027)
 for sid,name in sec.items():
  r,v,q,g=event('1',pid,sid);new={k:q[k]*(1+g[k]) for k in CLASSES};need(all(x>=0 for x in new.values()),'Volume projetado negativo.');total=sum(new.values()).quantize(D('1'),rounding=ROUND_HALF_UP);need(total>0,'AADT zero requer revisão.');comp=balanced_comp(new)
  if shared:
   b,bv,bq,bg=event('0',bb[0]['DIVPD_ID'],sid);f,fv,fq,fg=event('1',fid,sid);b1,bv1,bq1,bg1=event('0',bb[1]['DIVPD_ID'],sid)
   for col in ('NEW_AADT','GROWTHTYPE'):update('Prj_sectPeriodsDiv',DKEY,r,col,b[col])
   insert('Prj_sectPeriodsDiv',DKEY,{**f,'DIVPD_ID':newid});update('Prj_sectPeriodsDiv',DKEY,f,'NEW_AADT',total);update('Prj_sectPeriodsDiv',DKEY,f,'GROWTHTYPE',r['GROWTHTYPE'])
   for k in CLASSES:
    for col in ('COMP','GROWTH'):update('Prj_sectPeriodsDivVals',VKEY,v[k],col,bv[k][col])
    insert('Prj_sectPeriodsDivVals',VKEY,{**fv[k],'DIVPD_ID':newid});update('Prj_sectPeriodsDivVals',VKEY,fv[k],'COMP',comp[k]);update('Prj_sectPeriodsDivVals',VKEY,fv[k],'GROWTH',v[k]['GROWTH'])
    for y in range(2026,end+1):
     base=bq[k]*(1+bg[k])**(y-2026) if y<2031 else bq1[k]*(1+bg1[k])**(y-2031);proj=base if y==2026 else total*comp[k]/100*(1+g[k])**(y-2027) if y<2031 else fq[k]*(1+fg[k])**(y-2031)
     series.append(dict(secao=name,classe=CLASSES[k],ano=y,vmd_base=float(base),vmd_projeto=float(proj)))
  else:
   update('Prj_sectPeriodsDiv',DKEY,r,'NEW_AADT',total)
   for k in CLASSES:update('Prj_sectPeriodsDivVals',VKEY,v[k],'COMP',comp[k])
  for k in CLASSES:details.append(dict(secao=name,classe=CLASSES[k],mdb_projeto_2026=float(q[k]),projeto_2027=float(total*comp[k]/100)))
 return ops,details,series

def expansion_cost_scale(code,r):
 """Recognize only the inspected SC-305 inactive-slot residue; do not relax other profiles."""
 sid=r['IMPSTD_ID'];scale=scale_hint(r)
 need(r['COST_UNITS']=='0','Unidade de custo não reconhecida: '+sid)
 if scale in (1,100):return scale,False
 if code=='B3_SC-305' and sid in ('14','15') and r['DURATION']=='2':
  # Exact original fingerprint is already verified by checked_dbs. These two
  # patterns contain an inactive third slot; the two active percentages sum to 100.
  if tuple(D(r[k]) for k in SLOTS)==(D(40),D(60),D(30),D(0),D(0)):
   return 100,True
 raise ValueError('Unidade de custo/parcelas não reconhecida: '+sid)

def improvement_plan(code,dbs,summary,schedule,maintenance,approved=False):
 p=PROFILES[code];pr,links,std=checked_dbs(code,dbs)
 if code=='B2_SC-156':
  from sc156 import improvements_plan
  return improvements_plan(dbs,links,std,summary,schedule,maintenance,approved)
 starts={r['secao']:r['inicio_capital'] for r in schedule};length=sum(D(str(p['lengths'][s])) for s in p['targets']);need(length>0,'Extensão da obra nula.')
 ops=[];plans=[];pj=dbs['projeto'];stdmap={r['IMPSTD_ID']:r for r in std}
 # Preserve original relative cost allocation across the physical scope.
 def weighted(f):return sum(D(str(p['lengths'][l['secao']]))*D(stdmap[l['padroes'][0]][f]) for l in links)
 wf,we=weighted('FIN_COST'),weighted('ECON_COST');need(wf>0 and we>0,'Pesos originais inválidos.')
 def upd(role,t,key,r,f,new):
  if str(new)!=r[f]:ops.append(dict(role=role,table=t,key=key,action='UPDATE',field=f,old=r[f],new=str(new)))
 for sid in sorted({l['padroes'][0] for l in links}):
  ll=[l for l in links if l['padroes']==[sid]];r=stdmap[sid];ss={l['secao'] for l in ll};need(len(ss)==len(ll),'Mais de uma intervenção por seção não suportada.')
  years={starts.get(s) for s in ss};need(len(years)==1 and None not in years,'Padrão compartilhado com inícios diferentes: '+sid);start=years.pop();need(start<=2026 and all(int(l['eff_year_original'])<=start for l in ll),'Início efetivo incompatível.')
  scale,residual=expansion_cost_scale(code,r)
  # Effective start may differ from EFF_YEAR; preserve original link, require HDM operational confirmation.
  vals=schedule_values(start,2026,len(SLOTS),scale);km=sum(D(str(p['lengths'][s])) for s in ss)
  fin=D(str(summary['global_financeiro']))*D(r['FIN_COST'])/wf;eco=D(str(summary['global_economico']))*D(r['ECON_COST'])/we
  for f,v in {'DURATION':2027-start,'FIN_COST':fin,'ECON_COST':eco,**dict(zip(SLOTS,vals))}.items():upd('padroes','Improves',{'IMPSTD_ID':sid},r,f,v)
  plans.append(dict(id=sid,secoes=', '.join(sorted(ss)),inicio=start,conclusao=2026,duracao=2027-start,extensao_km=float(km),economico_km=float(eco),financeiro_km=float(fin),economico_total=float(eco*km),parcelas_originais=[str(r[k]) for k in SLOTS],duracao_original=int(r['DURATION']),escala_parcelas=scale,parcelas_propostas=[str(v) for v in vals],residuo_fora_duracao_original=residual,criterio_parcelas='40+60=100 nos dois anos ativos; terceiro campo residual substituído pelo cronograma retificado' if residual else 'Escala original reconhecida; cronograma retificado integral'))
 need(len({l['secao'] for l in links})==len(links),'Sobreposição de padrões por seção; revisar alocação.')
 if maintenance=='postergar':
  ids={l['chave'][2] for l in links}
  for r in rows(pj,'Prj_sectOptMaint'):
   if r['ALTTIVE_ID']=='1' and r['SEC_ID'] in ids and r['EFF_YEAR']=='2026':upd('projeto','Prj_sectOptMaint',bykey(r,('ANALYSISID','ALTTIVE_ID','SEC_ID','MAINTIT_ID')),r,'EFF_YEAR',2027)
 need(abs(sum(D(str(r['economico_total'])) for r in plans)-D(str(summary['global_economico'])))<D('.01'),'Investimento não conciliado.')
 return ops,plans
