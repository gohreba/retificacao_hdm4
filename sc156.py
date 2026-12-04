"""SC-156 Mariópolis: explicit, inspected topology; no synthetic BASE records."""
from decimal import Decimal as D, ROUND_HALF_UP
import math, re, unicodedata
from itertools import product
EXISTING={"S1'":10.45,"S1''":1.,"S1'''":4.65,'S3':13.35,'S4':14.25,'S5':5.3,'S6':38.4,'S7':17.74,'S8':4.38,'S9':12.42}
NEW={"S2'":2.91,"S2''":2.10}
LENGTHS={**EXISTING,**NEW}
TARGETS=("S1'","S1''","S1'''","S2'","S2''")
STUDY='Pavimentação SC-156, Divisa SC/PR - São Domingos - c/ Mariópolis'
EXTRA=('Prj_newSectOpt','Prj_newSectOptDesc','Prj_newSectOptImp','Prj_newSectOptMaint','Prj_sectAnalOptions','Prj_secSecVehGrthSet')
SLOTS=tuple('YEAR'+str(i)+'COST' for i in range(1,6))
def norm(s):return ' '.join(''.join(c for c in unicodedata.normalize('NFD',str(s).lower()) if not unicodedata.combining(c)).split())
def is_study(s):return norm(s).removesuffix(' old')==norm(STUDY)
def need(ok,msg):
 if not ok:raise ValueError(msg)
def pairs(study,lengths,kind='agency'):
 if is_study(study):
  need(set(lengths)==set(LENGTHS) and all(math.isclose(float(lengths[s]),v,abs_tol=.00001) for s,v in LENGTHS.items()),'SC-156: topologia/extensões da variante com Mariópolis incompatíveis.')
  return set(product(LENGTHS,('PROJETO',))) | (set(product(EXISTING,('BASE',))) if kind!='comparison' else set())
 return set(product(lengths,('PROJETO',) if kind=='comparison' else ('BASE','PROJETO')))
def expected_pairs(c,kind='agency'):
 return pairs(c['study'],c['sections'],kind)
def validate_extra(dbs):
 from arvoredo import db_fingerprint
 from improvements import rows
 from expansion import PROFILES
 p=PROFILES['B2_SC-156'];extra=dbs.get('projeto_complementar')
 need(extra is not None,'New Construction: execute a inspeção complementar da aba 01.')
 need(db_fingerprint(extra)==p['extra_fingerprint'],'New Construction: vínculos complementares diferentes da inspeção de referência.')
 need(not any(rows(extra,t) for t in ('Prj_newSectOptDesc','Prj_newSectOptImp','Prj_newSectOptMaint')),'New Construction: dependências adicionais não mapeadas.')
 defs=rows(dbs['padroes'],'NewSectionDef');details=rows(dbs['padroes'],'NewSectionDetails');links=rows(extra,'Prj_newSectOpt');out=[]
 for s,secid,nsid in [("S2'",'11','1'),("S2''",'10','2')]:
  d=[r for r in details if r['SECT_ID']==s];n=[r for r in defs if r['NEWSECT_ID']==nsid];l=[r for r in links if r['SEC_ID']==secid]
  need(len(d)==len(n)==len(l)==1,'New Construction: vínculo ausente/duplicado.')
  d,n,l=d[0],n[0],l[0];need(l['NEWSECTION']==n['NEWSECNAME']==d['SECT_NAME'] and l['ALTTIVE_ID']=='1' and l['START_YEAR']=='2023','New Construction: nome, alternativa ou início divergente.')
  need(abs(float(d['LENGTH'])-NEW[s])<.00001 and n['DURATION']=='3' and [D(n[k]) for k in SLOTS]==[20,50,30,0,0],'New Construction: extensão ou parcelas divergentes.')
  out.append((s,n,l))
 need(len(links)==2,'New Construction: número de vínculos incompatível.')
 return out

def traffic(dbs,confirmed):
 from improvements import rows
 from mdb_writer import PKEY,DKEY,VKEY,bykey,balanced_comp
 validate_extra(dbs);need(confirmed,'Confirme Annual % increase, categorias e postergação da redistribuição de tráfego.')
 pj=dbs['projeto'];per=rows(pj,'Prj_divPeriods');div=rows(pj,'Prj_sectPeriodsDiv');val=rows(pj,'Prj_sectPeriodsDivVals');need(not rows(pj,'Prj_generatedTraffic'),'Tráfego gerado não mapeado.')
 need(len(per)==2 and all(r['START_YEAR']=='2026' and r['DIVPD_ID']=='0' for r in per),'Períodos SC-156 divergentes.')
 def one(rs,**kw):
  a=[r for r in rs if all(r.get(k)==v for k,v in kw.items())];need(len(a)==1,'Registro ausente/duplicado: '+str(kw));return a[0]
 ops=[];detail=[]
 def upd(t,key,r,f,v):
  if r[f]!=str(v):ops.append(dict(role='projeto',table=t,key=bykey(r,key),action='UPDATE',field=f,old=r[f],new=str(v)))
 def ins(t,key,r):ops.append(dict(role='projeto',table=t,key=bykey(r,key),action='INSERT',field='',old='',new='',row=r))
 p=one(per,ALTTIVE_ID='1');ins('Prj_divPeriods',PKEY,{**p,'DIVPD_ID':'1','START_YEAR':'2027','DESC':'Obra 2027'});upd('Prj_divPeriods',PKEY,p,'DESC','Sem obra 2026')
 names={r['SEC_ID']:r['SECTION_ID'] for r in rows(pj,'Prj_selSections')};need(set(names.values())==set(EXISTING),'Seções existentes divergentes.')
 for sid,s in names.items():
  b=one(div,SEC_ID=sid,ALTTIVE_ID='0',DIVPD_ID='0');p=one(div,SEC_ID=sid,ALTTIVE_ID='1',DIVPD_ID='0');need(b['GROWTHTYPE']==p['GROWTHTYPE']=='0','Modo de crescimento não reconhecido.')
  pv={k:one(val,SEC_ID=sid,ALTTIVE_ID='1',DIVPD_ID='0',VEH_ID=k) for k in ('0','1','2','3')};bv={k:one(val,SEC_ID=sid,ALTTIVE_ID='0',DIVPD_ID='0',VEH_ID=k) for k in pv}
  total=sum(D(r['COMP']) for r in pv.values());need(abs(total-100)<D('.11'),'Composição não fecha 100%.')
  q={k:D(p['NEW_AADT'])*D(r['COMP'])/total*(1+D(r['GROWTH'])/100) for k,r in pv.items()};n=sum(q.values()).quantize(D('1'),rounding=ROUND_HALF_UP);comp=balanced_comp(q);need(n>0,'AADT inválido.')
  ins('Prj_sectPeriodsDiv',DKEY,{**p,'DIVPD_ID':'1','NEW_AADT':str(n)});upd('Prj_sectPeriodsDiv',DKEY,p,'NEW_AADT',b['NEW_AADT'])
  for k,r in pv.items():
   ins('Prj_sectPeriodsDivVals',VKEY,{**r,'DIVPD_ID':'1','COMP':str(comp[k])})
   for f in ('COMP','GROWTH'):upd('Prj_sectPeriodsDivVals',VKEY,r,f,bv[k][f])
   detail.append(dict(secao=s,classe={'0':'VC2','1':'VC1','2':'ON','3':'VL'}[k],base_2026=float(D(b['NEW_AADT'])*D(bv[k]['COMP'])/100),projeto_2027=float(n*comp[k]/100)))
 for s in NEW:detail.append(dict(secao=s,criterio='Preservar NewSectionTraffic; duração 4 anos deve postergar abertura para 2027. Validar AADT após simulação.'))
 return ops,detail,[]

def improvements_plan(dbs,links,std,summary,schedule,maintenance,approved):
 from improvements import rows,schedule_values,SLOTS as IMP_SLOTS
 from mdb_writer import bykey
 from expansion import expansion_cost_scale
 new=validate_extra(dbs);need(approved,'SC-156: confirme escopo 21,11 km × 23,47 km, ligantes e orçamento preliminar antes da geração.')
 need(maintenance=='postergar','SC-156: manutenção pós-obra das três seções existentes deve passar a 2027.')
 starts={r['secao']:r for r in schedule};need(all(starts.get(s,{}).get('anos_capital')==[2023,2024,2025] for s in TARGETS),'SC-156: cronograma observado das cinco intervenções incompatível.')
 entries=[];stdmap={r['IMPSTD_ID']:r for r in std}
 for sid in sorted({l['padroes'][0] for l in links}):
  r=stdmap[sid];ss=[l['secao'] for l in links if l['padroes']==[sid]];scale,_=expansion_cost_scale('B2_SC-156',r);need(r['DURATION']=='3' and [D(r[k]) for k in IMP_SLOTS]==[D(scale)*D(x)/100 for x in (20,50,30,0,0)],'Parcelas originais dos Improvements divergentes.');entries.append(('Improves','IMPSTD_ID',sid,r,ss,IMP_SLOTS,scale))
 for s,r,l in new:entries.append(('NewSectionDef','NEWSECT_ID',r['NEWSECT_ID'],r,[s],SLOTS,100))
 need(sorted(s for e in entries for s in e[4])==sorted(TARGETS),'Escopo de investimento não fecha.')
 km=lambda ss:sum(D(str(LENGTHS[s])) for s in ss)
 den={f:sum(km(e[4])*D(e[3][f]) for e in entries) for f in ('FIN_COST','ECON_COST')}
 totals={'FIN_COST':D(str(summary['global_financeiro'])),'ECON_COST':D(str(summary['global_economico']))};need(all(v>0 and v.is_finite() for v in totals.values()) and all(v>0 for v in den.values()),'Custos inválidos.')
 ops=[];plans=[]
 def upd(role,t,key,r,f,v):
  if r[f]!=str(v):ops.append(dict(role=role,table=t,key=key,action='UPDATE',field=f,old=r[f],new=str(v)))
 for t,key,sid,r,ss,slots,scale in entries:
  costs={f:totals[f]*D(r[f])/den[f] for f in totals};vals=schedule_values(2023,2026,5,scale)
  for f,v in {'DURATION':4,**costs,**dict(zip(slots,vals))}.items():upd('padroes',t,{key:sid},r,f,v)
  plans.append(dict(tabela=t,id=sid,secoes=', '.join(ss),inicio=2023,conclusao=2026,duracao=4,extensao_km=float(km(ss)),financeiro_km=float(costs['FIN_COST']),economico_km=float(costs['ECON_COST']),economico_total=float(costs['ECON_COST']*km(ss)),parcelas_propostas=[str(v) for v in vals]))
 ids={l['chave'][2] for l in links}
 for r in rows(dbs['projeto'],'Prj_sectOptMaint'):
  if r['ALTTIVE_ID']=='1' and r['SEC_ID'] in ids and r['EFF_YEAR']=='2026':upd('projeto','Prj_sectOptMaint',bykey(r,('ANALYSISID','ALTTIVE_ID','SEC_ID','MAINTIT_ID')),r,'EFF_YEAR',2027)
 for f,key in [('ECON_COST','economico_km'),('FIN_COST','financeiro_km')]:need(abs(sum(D(str(p[key]))*D(str(p['extensao_km'])) for p in plans)-totals[f])<D('.01'),'Custos não conciliam.')
 return ops,plans

def verify_opening(t):
 """Expected opening of new road in 2027; reject a still-original traffic report."""
 for s in NEW:
  for y in (2026,2027):
   keys=[(s,k,y) for k in ('VL','ON','VC1','VC2')]
   need(all(k in t and 'PROJETO' in t[k] and 'BASE' not in t[k] for k in keys),'SC-156: AADT das novas seções incompleto ou BASE indevida.')
   q=sum(t[k]['PROJETO'] for k in keys)
   need((abs(q)<=.031 if y==2026 else q>0),'SC-156: '+s+' deve estar sem circulação em 2026 e em operação em 2027; confira duração e execução retificada.')
 return True

def validate_retified_capital(c):
 """Guard QL against an original/unretified simulation; check actual capital profile."""
 for s in TARGETS:
  vals={r['ano']:float(r['capital_projeto']) for r in c['annual'] if r['versao']=='retificado' and r['secao']==s}
  need(all(y in vals and vals[y]>0 for y in range(2023,2027)),'SC-156: investimentos retificados de '+s+' não cobrem 2023–2026. Confira os padrões importados.')
  mean=sum(vals[y] for y in range(2023,2027))/4
  need(all(math.isclose(vals[y],mean,rel_tol=1e-5,abs_tol=2) for y in range(2023,2027)),'SC-156: parcelas de capital não uniformes em '+s+'; confira simulação.')
 return True
