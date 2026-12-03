import unittest
from results import parse_grid,compare,capital_schedule,KINDS
from test_results import fixture,batch

def scenario_grid(kind,scenario):
 rows=fixture(kind,3,1,'01-01-2021')
 for r in rows:
  if r[0]=='Sensitivity:':r[1]=scenario
 return rows

def scenario_batch(scenario):return {k:parse_grid(scenario_grid(k,scenario),k) for k in KINDS}

class SensitivityTests(unittest.TestCase):
 def test_accept_reference(self):
  a=scenario_batch('Base Sensitivity Scenario');c=compare(a,a);self.assertEqual(c['sensitivity'],'base sensitivity scenario');self.assertTrue(all(x['sensitivity']==c['sensitivity'] for lot in c['sources'].values() for x in lot.values()))
 def test_reject_variant(self):
  with self.assertRaises(ValueError):parse_grid(scenario_grid('speed','Increase costs 20%'),'speed')
 def test_reject_mixed_report(self):
  rows=scenario_grid('speed','Base Sensitivity Scenario');next(r for r in rows if r[0]=='Sensitivity:')[1]='No Sensitivity Analysis Conducted'
  with self.assertRaises(ValueError):parse_grid(rows,'speed')
 def test_reject_mixed_batch(self):
  a=scenario_batch('Base Sensitivity Scenario');a['ruc']=batch(3,1,'01-01-2021')['ruc']
  with self.assertRaises(ValueError):compare(a,a)
 def test_reject_different_scenarios(self):
  with self.assertRaises(ValueError):compare(scenario_batch('Base Sensitivity Scenario'),batch(3,1,'01-01-2021'))
 def test_capital_schedule(self):
  c={'sections':{'S1':2.4},'annual':[{'secao':'S1','versao':v,'ano':y,'capital_projeto':1} for v,ys in [('original',[2023]),('retificado',range(2023,2028))] for y in ys]};r=capital_schedule(c)[0];self.assertEqual((r['retificado_inicio'],r['retificado_fim'],r['retificado_anos']),(2023,2027,5))
