"""Regression tests on the six inspection pairs, when supplied alongside source."""
import unittest,zipfile,json,csv,io,copy
from pathlib import Path
from expansion import PROFILES, budget_profile,checked_dbs,traffic_plan,improvement_plan
from budget import prepare_budget
from improvements import rows
from mdb_writer import apply_expected,verify_database
ROOT=Path(__file__).resolve().parent.parent

def inputs(code):
 fixture='B3_SC-350' if code=='B3_SC-305' else code
 d=ROOT/f'aba5_{fixture}_diagnostico.zip';a=ROOT/f'aba8_{fixture}_inspecao_mdb.zip'
 if not d.exists() or not a.exists():raise unittest.SkipTest('Insumos contratuais não distribuídos.')
 with zipfile.ZipFile(d) as z:info=json.loads(z.read('diagnostico.json'));w=json.loads(z.read('planilha_valores_cache.json'))
 dbs={}
 with zipfile.ZipFile(a) as z:
  for role in ('projeto','rede','padroes'):
   tables={}
   for n in z.namelist():
    if n.startswith('inspecao/'+role+'/') and n.endswith('.csv'):
     r=csv.DictReader(io.StringIO(z.read(n).decode('utf-8-sig')),delimiter=';');tables[Path(n).stem]={'columns':r.fieldnames,'rows':list(r)}
   dbs[role]={'catalog':json.loads(z.read('inspecao/'+role+'_catalogo.json')),'tables':tables}
 return info,w,dbs
class ExpansionTests(unittest.TestCase):
 def test_profiles(self):
  self.assertEqual(len(PROFILES),6)
  self.assertEqual(sum(PROFILES['B3_SC-492']['lengths'][s] for s in PROFILES['B3_SC-492']['targets']),8.6)
 def test_reference_dbs(self):
  for c in PROFILES:
   with self.subTest(code=c):
    _,_,db=inputs(c);checked_dbs(c,db)
 def test_budget_capinzal(self):
  c='B2_SC-150_SC-390';i,w,_=inputs(c);p=budget_profile(c,w,i['medicao'],'x');_,s=prepare_budget(p,i['medicao'],c);self.assertAlmostEqual(s['global_economico'],73276051.83221184,places=5)
 def test_budget_sao_lourenco(self):
  c='B3_SC-305';i,w,_=inputs(c);p=budget_profile(c,w,i['medicao'],'x');_,s=prepare_budget(p,i['medicao'],c);self.assertAlmostEqual(s['global_economico'],128530374.04385468,places=5)
 def test_reject_consulting(self):
  for c in ('B2_SC-465','B2_SC-156'):
   i,w,_=inputs(c)
   with self.assertRaisesRegex(ValueError,'Medição de obra esperada'):budget_profile(c,w,i['medicao'],'x')
 def test_contract_mismatch(self):
  c='B3_SC-120';i,w,_=inputs(c)
  with self.assertRaisesRegex(ValueError,'Contrato divergente'):budget_profile(c,w,i['medicao'],'x')
  w['orcamento']['C3']='CT-346/2022';p=budget_profile(c,w,i['medicao'],'x');prepare_budget(p,i['medicao'],c)
 def test_missing_acquisitions(self):
  c='B3_SC-492';i,w,_=inputs(c);p=budget_profile(c,w,i['medicao'],'x')
  with self.assertRaisesRegex(ValueError,'Grupo original sem medição'):prepare_budget(p,i['medicao'],c)
 def test_unconfirmed_growth(self):
  c='B2_SC-150_SC-390';_,_,db=inputs(c)
  with self.assertRaisesRegex(ValueError,'Annual % increase'):traffic_plan(c,db)
 def test_capinzal_traffic(self):
  c='B2_SC-150_SC-390';_,_,db=inputs(c);ops,detail,series=traffic_plan(c,db,True);old=db['projeto'];new=apply_expected(old,ops);self.assertTrue(verify_database(old,new,ops));self.assertEqual(len(series),400)
  for t in ('Prj_divPeriods','Prj_sectPeriodsDiv','Prj_sectPeriodsDivVals'):
   self.assertEqual([r for r in rows(old,t) if r['ALTTIVE_ID']=='0'],[r for r in rows(new,t) if r['ALTTIVE_ID']=='0']);self.assertEqual([r for r in rows(old,t) if r['ALTTIVE_ID']=='1' and r['DIVPD_ID']=='1'],[{**r,'DIVPD_ID':'1'} for r in rows(new,t) if r['ALTTIVE_ID']=='1' and r['DIVPD_ID']=='2'])
  self.assertTrue(all(r['vmd_base']==r['vmd_projeto'] for r in series if r['ano']==2026))
 def test_no_active_traffic(self):
  for c in ('B3_SC-120','B3_SC-305'):
   _,_,db=inputs(c);self.assertEqual(traffic_plan(c,db)[0],[])
 def test_project_only_traffic(self):
  for c in ('B2_SC-465','B3_SC-492'):
   _,_,db=inputs(c);ops,_,_=traffic_plan(c,db,True);old=db['projeto'];new=apply_expected(old,ops);self.assertTrue(verify_database(old,new,ops));self.assertTrue(all(o['key']['ALTTIVE_ID']=='1' for o in ops));self.assertEqual([r['START_YEAR'] for r in rows(new,'Prj_divPeriods')],[('2027' if r['START_YEAR']=='2026' else r['START_YEAR']) for r in rows(old,'Prj_divPeriods')])
 def test_new_sections_block(self):
  c='B2_SC-156';_,_,db=inputs(c)
  with self.assertRaisesRegex(ValueError,'New Construction'):traffic_plan(c,db,True)
 def test_scope_and_cost_conservation(self):
  for c in ('B2_SC-150_SC-390','B2_SC-465','B3_SC-492','B3_SC-120'):
   i,w,db=inputs(c);s={'global_economico':80_000_000,'global_financeiro':100_000_000};ops,plan=improvement_plan(c,db,s,i['cronograma_capital_original'],'postergar');self.assertAlmostEqual(sum(r['economico_total'] for r in plan),s['global_economico'],places=5);self.assertAlmostEqual(sum(r['extensao_km']*r['financeiro_km'] for r in plan),s['global_financeiro'],places=5)
   for role in ('projeto','padroes'):
    sub=[o for o in ops if o['role']==role];self.assertTrue(verify_database(db[role],apply_expected(db[role],sub),sub))
 def test_modified_mdb(self):
  c='B2_SC-150_SC-390';_,_,db=inputs(c);db['projeto']['tables']['Prj_divPeriods']['rows'][0]['START_YEAR']='2025'
  with self.assertRaisesRegex(ValueError,'conteúdo diferente'):checked_dbs(c,db)
 def test_study_alias(self):
  from logical import check_study
  check_study({'study':PROFILES['B3_SC-305']['study']},'B3_SC-305')
  with self.assertRaises(ValueError):check_study({'study':'SC-350 Abelardo Luz'},'B3_SC-305')
