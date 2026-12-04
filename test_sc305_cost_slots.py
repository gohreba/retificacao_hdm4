import copy, unittest
from decimal import Decimal as D
from expansion import expansion_cost_scale, improvement_plan, PROFILES
from improvements import SLOTS, rows
from mdb_writer import apply_expected, verify_database
from test_expansion import inputs
CODE='B3_SC-305'

def sample():
 return dict(IMPSTD_ID='14',COST_UNITS='0',DURATION='2',**dict(zip(SLOTS,['40','60','30','0','0'])))

class Sc305CostSlots(unittest.TestCase):
 def test_known_residue_only(self):
  for sid in ('14','15'):
   self.assertEqual(expansion_cost_scale(CODE,{**sample(),'IMPSTD_ID':sid}),(100,True))
 def test_strict_other_profiles(self):
  for code in ('B3_SC-120','B2_SC-465'):
   with self.assertRaises(ValueError):expansion_cost_scale(code,sample())
 def test_invalid_active_or_unknown_residue(self):
  for change in ({'COSTST_0':'41'},{'COSTST_2':'31'},{'DURATION':'3'},{'IMPSTD_ID':'16'},{'COST_UNITS':'1'}):
   with self.subTest(change=change),self.assertRaises(ValueError):expansion_cost_scale(CODE,{**sample(),**change})
 def test_reference_plan(self):
  _,_,db=inputs(CODE);before=copy.deepcopy(db);p=PROFILES[CODE]
  # Real original inspection, illustrative confirmed starts (actual new report not supplied).
  schedule=[{'secao':s,'inicio_capital':2024} for s in p['targets']]
  summary={'global_financeiro':160662967.55481835,'global_economico':128530374.04385468}
  ops,plans=improvement_plan(CODE,db,summary,schedule,'preservar')
  self.assertEqual(db,before);self.assertEqual(len(plans),3)
  self.assertEqual({r['id'] for r in plans if r['residuo_fora_duracao_original']},{'14','15'})
  self.assertAlmostEqual(sum(r['economico_total'] for r in plans),summary['global_economico'],places=5)
  self.assertAlmostEqual(sum(r['financeiro_km']*r['extensao_km'] for r in plans),summary['global_financeiro'],places=5)
  self.assertAlmostEqual(sum(r['extensao_km'] for r in plans),28,places=6)
  self.assertTrue(all(o['role']=='padroes' for o in ops))
  new=apply_expected(db['padroes'],ops);self.assertTrue(verify_database(db['padroes'],new,ops))
  for r in rows(new,'Improves'):
   if r['IMPSTD_ID'] in ('13','14','15'):
    self.assertEqual(r['DURATION'],'3');self.assertEqual(sum(D(r[k]) for k in SLOTS),D(100));self.assertEqual([D(r[k]) for k in SLOTS[3:]],[D(0),D(0)])
