"""Perfil preliminar SC-283 BNDES 2, limitado aos insumos inspecionados.
Nenhuma gravação em original; divergências de fontes são decisões explícitas.
"""
from decimal import Decimal as D, ROUND_HALF_UP
import json, math
from core import canonical
from core import sha, norm, xlsx_read
from budget import prepare_budget, export_budget
from improvements import rows, require, inspect_links, schedule_values, SLOTS
from mdb_writer import PKEY,DKEY,VKEY,balanced_comp,apply_expected,verify_database,bykey
CODE='B2_SC-283'
NAME='SC-283 | Chapecó – Arvoredo'
HASHES={'projeto':'629e29b72cf0ddd4f5ffb22306ce973d80534332aa587c84ef147d01e0dc2b40','rede':'1ee66a6b3553b427838fe43202dedbf09fbb604b1921b6c9b42ba581830e607f','padroes':'a1cdf87d6debf134bb30fc3c0fe7b6e109cdf2e03fd374c632749f17785e0772','planilha':'6539c454c2b3473fb12d138764f5981a6803022f980aceee65fc2837e5a2c093','medicao':'2c200820248b4d6fe5668b5ce292115c92bb73ee2f4db1c20bc46b15cf400f1e','relatorio_original':'25fae6892442f5c1026858212484b45581422be749a47f83cbd6043ef2550a29'}
CLASSES={'0':'VC2','1':'VC1','2':'ON','3':'VL'}
LENGTHS={'S1':D('5.24'),'S2':D('3.04'),"S2'":D('4.60')}

def need(v,msg):
 if not v:raise ValueError(msg)

def profile(blobs):
 """Inventory only. Hashes establish identity, not a global compatibility gate."""
 return {k: {'sha256_atual':sha(blobs[k]) if k in blobs else None,'sha256_inspecao':h,'identico':k in blobs and sha(blobs[k])==h} for k,h in HASHES.items()}

def db_fingerprint(db):
 # Stable across record ordering; compares all inspected table contents and catalog.
 data={'catalog':sorted(db['catalog']), 'tables':{}}
 for name,t in db['tables'].items():
  data['tables'][name]={'columns':sorted(t['columns']), 'rows':sorted(json.dumps(r,sort_keys=True,ensure_ascii=False) for r in t['rows'])}
 return sha(json.dumps(data,sort_keys=True,ensure_ascii=False).encode())

# Fingerprints of the inspection CSVs; no private table contents distributed.
DB_FINGERPRINTS = {'projeto': '4a0cf41287c7eb1a5bcf09f140941d98687b31632098c32b0ab004caf72b6b35', 'rede': '760eaea04d55f40e2a5dc32de22acd135d73f257a2f400dcc325afc86806d66f', 'padroes': '5c1a4f9a8cbcd738d2ee5ccf01a4ee2fd88bcbcf74e8b6ceebfad1ddb32acff7'}

def check_db_identity(dbs):
 for k in ('projeto','rede','padroes'):
  need(k in dbs,'MDB ausente: '+k)
  db=dbs[k]
  need(db['sha256']==HASHES[k] or db_fingerprint(db)==DB_FINGERPRINTS[k], 'MDB '+k+': conteúdo/catalogo diferente da inspeção de referência. Exporte a nova inspeção na aba 08 para remapeamento antes de gravar.')

def budget_profile(w,m,workbook_hash=None):
 b=w['orcamento'];g=w['caracteristicas das rodovias'];need(m['contract']=='CT-00124/2021' and norm(b['C2'])=='ct-124/2021','Contrato da medição/planilha incompatível com CT-00124/2021.')
 need(all(abs(float(g[c])-float(v))<1e-5 for c,v in zip(('C6','H6','M6'),LENGTHS.values())),'Extensões diferentes do perfil de Chapecó–Arvoredo.')
 need(norm(b['B20'])=='total' and norm(b['B27'])=='servicos de supervisao' and norm(b['B42'])=='custo economico global','Layout do orçamento incompatível (B20/B27/B42).')
 groups=['terraplanagem','oae','pavimentacao','drenagem','oac','servicos auxiliares','sinalizacao','ligantes betuminosos','mobilizacao e desmobilizacao','obras complementares','servicos diversos','meio ambiente','servicos de iluminacao','obras de contencao']
 need([canonical(b[f'B{r}']) for r in range(6,20)]==groups,'Grupos/células C6:C19 diferentes do layout de referência.')
 need(all(math.isfinite(float(b[f'{c}{r}'])) and float(b[f'{c}{r}'])>=0 for r in [*range(6,20),27] for c in ('C','E')),'Valores ou fatores orçamentários inválidos.')
 need(all(float(b[f'E{r}'])>0 for r in [*range(6,20),27]),'Fator monetário nulo ou negativo.')
 need(abs(sum(float(b[f'C{r}']) for r in range(6,20))-float(b['C20']))<.02,'Total original C20 não concilia com os grupos.')
 need(abs(float(b['C42'])-.8*float(b['C35']))<.02,'Fator econômico cacheado diferente de 80%.')
 for r in [*range(6,20),27]:
  c,e,f,d,g0=(float(b[f'{k}{r}']) for k in 'CEFDG')
  need(abs(d-c/12.88)<.02 and abs(f-c*e)<.02 and abs(g0-f/12.88)<.02,f'Referência monetária ou extensão não conciliada na linha {r}. Confira recálculo do Excel.')
 need(abs(sum(float(b[f'F{r}']) for r in range(6,20))-float(b['C31']))<.03 and abs(float(b['F27'])-float(b['C33']))<.02 and abs(float(b['C31'])+float(b['C33'])-float(b['C35']))<.03,'Totais financeiros cacheados não conciliam.')
 return {'project':NAME,'length':12.88,'hashes':{'workbook':workbook_hash or HASHES['planilha']},'budget':[{'celula':f'C{r}','grupo':b[f'B{r}'],'original':b[f'C{r}'],'fator':b[f'E{r}']} for r in range(6,20)],'supervision_original':b['C27'],'supervision_factor':b['E27'],'supervision_cell':'C27'}

def validate_budget_inputs(blobs,wb,measurement,confirmed):
 need(confirmed,'Confirme a correspondência dos insumos no painel de identificação.')
 need(wb is not None and 'planilha' in blobs,'Anexe a planilha original Dados de Projeto HDM.')
 need(measurement is not None and 'medicao' in blobs,'Anexe a medição SICOP válida.')
 p=budget_profile(wb,measurement,sha(blobs['planilha']))
 prepare_budget(p,measurement,CODE)
 return p

def validate_schedule(report,schedule):
 need(report.get('sensitivity')=='base sensitivity scenario','Relatório original: cenário de sensibilidade diferente da referência.')
 need(report['years']==list(range(2023,2036)),'Relatório original: horizonte esperado 2023–2035.')
 need(set(report['lengths'])==set(LENGTHS) and all(abs(D(str(v))-LENGTHS[k])<D('.00001') for k,v in report['lengths'].items()),'Relatório original: seções/extensões diferentes do perfil.')
 need({r['secao']:(r['inicio_capital'],r['fim_capital']) for r in schedule}=={'S1':(2024,2025),'S2':(2023,2025),"S2'":(2023,2025)},'Cronograma original diferente da inspeção. Exporte diagnóstico da aba 05 para remapeamento.')

def checked_dbs(dbs):
 check_db_identity(dbs)
 pj,net,std=(dbs[k] for k in ('projeto','rede','padroes'));pr,links,standards=inspect_links(pj,std,net)
 need(len(pr)==1 and 'arvoredo' in norm(pr[0]['NAME']) and (pr[0]['START_YEAR'],pr[0]['END_YEAR'])==('2023','2035'),'Projeto ou horizonte incompatível.')
 need(sorted((l['secao'],l['padroes'][0],l['eff_year_original']) for l in links if l['alternativa']=='PROJETO' and len(l['padroes'])==1)==sorted([('S1','0','2023'),('S2','1','2023'),("S2'",'2','2023'),("S2'",'3','2025')]) and len(links)==4,'Vínculos diferentes dos inspecionados.')
 lengths={r['SECT_ID']:D(r['LENGTH']) for r in require(net,'SECTIONS',('SECT_ID','LENGTH'))};need(set(lengths)==set(LENGTHS) and all(abs(lengths[k]-v)<D('.00001') for k,v in LENGTHS.items()),'Extensão da rede incompatível.')
 return pj,net,std,links,standards

def traffic_plan(dbs,w,source):
 pj,net,std,links,standards=checked_dbs(dbs);need(source in ('mdb','excel'),'Escolha expressamente a fonte de tráfego.')
 per=require(pj,'Prj_divPeriods',(*PKEY,'START_YEAR','DESC'));div=require(pj,'Prj_sectPeriodsDiv',(*DKEY,'NEW_AADT','GROWTHTYPE'));val=require(pj,'Prj_sectPeriodsDivVals',(*VKEY,'COMP','GROWTH'))
 need({(r['ALTTIVE_ID'],r['DIVPD_ID'],r['START_YEAR']) for r in per}=={('0','0','2026'),('0','1','2030'),('1','0','2026'),('1','1','2031')} and len(per)==4 and len(div)==12 and len(val)==48,'Períodos divergentes da inspeção.')
 sec={r['SEC_ID']:r['SECTION_ID'] for r in rows(pj,'Prj_selSections')};need(set(sec.values())==set(LENGTHS),'Seções não reconhecidas.')
 def one(rs,**kw):
  matches=[r for r in rs if all(r[k]==v for k,v in kw.items())];need(len(matches)==1,'Registro ausente ou duplicado: '+str(kw));return matches[0]
 def event(a,p,s):
  r=one(div,ALTTIVE_ID=a,DIVPD_ID=p,SEC_ID=s);need(r['GROWTHTYPE']=='0','Crescimento diferente de percentual anual.')
  v={k:one(val,ALTTIVE_ID=a,DIVPD_ID=p,SEC_ID=s,VEH_ID=k) for k in CLASSES}; comp={k:D(x['COMP']) for k,x in v.items()};need(abs(sum(comp.values())-100)<D('.001'),'Composição original não fecha 100%.')
  return r,v,{k:D(r['NEW_AADT'])*comp[k]/sum(comp.values()) for k in v},{k:D(x['GROWTH'])/100 for k,x in v.items()}
 ops=[];details=[];series=[]
 def update(table,key,r,f,new):
  if str(r[f])!=str(new):ops.append(dict(role='projeto',table=table,key=bykey(r,key),action='UPDATE',field=f,old=r[f],new=str(new)))
 def insert(table,key,r):ops.append(dict(role='projeto',table=table,key=bykey(r,key),action='INSERT',field='',old='',new='',row=r))
 # Preserve original future event at 2031 under ID 2; put the new 2027 event at ID 1.
 pp=one(per,ALTTIVE_ID='1',DIVPD_ID='1');insert('Prj_divPeriods',PKEY,{**pp,'DIVPD_ID':'2'});update('Prj_divPeriods',PKEY,pp,'START_YEAR',2027);update('Prj_divPeriods',PKEY,pp,'DESC','Obra retificada 2027')
 pp0=one(per,ALTTIVE_ID='1',DIVPD_ID='0');update('Prj_divPeriods',PKEY,pp0,'DESC','Outras obras')
 t=w['taxas de crescimento e vmd']
 need(norm(t['H20'])=='2026 novo' and norm(t['H28'])=='2026 novo','Layout de abertura 2026 na planilha não reconhecido.')
 for s,name in sec.items():
  b,bv,bvol,bg=event('0','0',s);p,pv,pvol,pg=event('1','0',s);b1,bv1,bvol1,bg1=event('0','1',s);p1,pv1,pvol1,pg1=event('1','1',s)
  h=20 if name=='S1' else 28; excel={k:D(str(t['H'+str(h+1+('VL','ON','VC1','VC2').index(cl))])) for k,cl in CLASSES.items()}
  need(all(x.is_finite() and x>=0 for x in excel.values()) and sum(excel.values())>0,'Volume de abertura Excel inválido.')
  # Project 2026 exactly matches original BASE, not a new forecast.
  for f in ('NEW_AADT','GROWTHTYPE'):update('Prj_sectPeriodsDiv',DKEY,p,f,b[f])
  for k in CLASSES:
   for f in ('COMP','GROWTH'):update('Prj_sectPeriodsDivVals',VKEY,pv[k],f,bv[k][f])
  newvol={k:(pvol[k] if source=='mdb' else excel[k])*(1+pg[k]) for k in CLASSES};newtotal=sum(newvol.values()).quantize(D('1'),rounding=ROUND_HALF_UP);comp=balanced_comp(newvol)
  insert('Prj_sectPeriodsDiv',DKEY,{**p1,'DIVPD_ID':'2'});update('Prj_sectPeriodsDiv',DKEY,p1,'NEW_AADT',newtotal);update('Prj_sectPeriodsDiv',DKEY,p1,'GROWTHTYPE',p['GROWTHTYPE'])
  for k in CLASSES:
   insert('Prj_sectPeriodsDivVals',VKEY,{**pv1[k],'DIVPD_ID':'2'});update('Prj_sectPeriodsDivVals',VKEY,pv1[k],'COMP',comp[k]);update('Prj_sectPeriodsDivVals',VKEY,pv1[k],'GROWTH',pv[k]['GROWTH'])
   details.append(dict(secao=name,classe=CLASSES[k],mdb_projeto_2026=float(pvol[k]),excel_projeto_2026=float(excel[k]),base_2026=float(bvol[k]),projeto_2027=float(newtotal*comp[k]/100)))
   for year in range(2026,2036):
    base=bvol[k]*(1+bg[k])**(year-2026) if year<2030 else bvol1[k]*(1+bg1[k])**(year-2030)
    proj=base if year==2026 else newtotal*comp[k]/100*(1+pg[k])**(year-2027) if year<2031 else pvol1[k]*(1+pg1[k])**(year-2031)
    series.append(dict(secao=name,classe=CLASSES[k],ano=year,vmd_base=float(base),vmd_projeto=float(proj)))
 return ops,details,series

def improvement_plan(dbs,summary,starts,maintenance):
 pj,net,std,links,standards=checked_dbs(dbs);need(set(starts)=={'0','1','2','3'} and starts['0']==2024 and starts['1']==2023 and starts['2']==2023 and starts['3'] in (2025,2026),'Confirme os inícios; terceira faixa exige verificação individual.')
 need(maintenance in ('preservar','postergar'),'Defina a manutenção.')
 costs={k:D(str(summary[k]))/D('12.88') for k in ('global_financeiro','global_economico')};ops=[];plan=[]
 original={r['IMPSTD_ID']:r for r in standards};need(all(original[k]['COST_UNITS']=='0' for k in starts),'Unidade de custo diferente da inspecionada.')
 def upd(role,table,key,r,f,new):
  if str(r[f])!=str(new):ops.append(dict(role=role,table=table,key=key,action='UPDATE',field=f,old=r[f],new=str(new)))
 for sid,start in starts.items():
  r=original[sid];s=next(l['secao'] for l in links if sid in l['padroes']);values=schedule_values(start,2026,len(SLOTS),100);fin=costs['global_financeiro'];eco=costs['global_economico']
  if sid in ('2','3'):
   fin*=D(r['FIN_COST'])/sum(D(original[k]['FIN_COST']) for k in ('2','3'));eco*=D(r['ECON_COST'])/sum(D(original[k]['ECON_COST']) for k in ('2','3'))
  for f,new in {'DURATION':2027-start,'FIN_COST':fin,'ECON_COST':eco,**dict(zip(SLOTS,values))}.items():upd('padroes','Improves',{'IMPSTD_ID':sid},r,f,new)
  plan.append(dict(id=sid,secao=s,improvement=r['IMP_NAME'],inicio=start,duracao=2027-start,conclusao=2026,parcelas=[float(x) for x in values],financeiro_km=float(fin),economico_km=float(eco),economico_total=float(eco*LENGTHS[s])))
 if maintenance=='postergar':
  for r in rows(pj,'Prj_sectOptMaint'):
   if r['ALTTIVE_ID']=='1' and r['EFF_YEAR']=='2026' and norm(r['MAINT_DESC'])=='manutencao restauracao - 2023':upd('projeto','Prj_sectOptMaint',bykey(r,('ANALYSISID','ALTTIVE_ID','SEC_ID','MAINTIT_ID')),r,'EFF_YEAR',2027)
 need(abs(sum(D(str(r['economico_total'])) for r in plan)-D(str(summary['global_economico'])))<D('.01'),'Custos não conciliam.')
 return ops,plan
