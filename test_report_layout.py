import unittest
from results import parse_grid, compare
from test_results import batch, fixture

class ReportLayoutTests(unittest.TestCase):
 def split(self,value):
  rows=fixture('speed',3,1,'01-01-2023')
  for i in reversed(range(len(rows))):
   if rows[i][0]=='Sensitivity:':
    rows[i][1]=''; rows.insert(i+1,['',value]+['']*12)
  return rows
 def test_split_reference(self):
  self.assertEqual(parse_grid(self.split('Base Sensitivity Scenario'),'speed')['sensitivity'],'base sensitivity scenario')
 def test_split_nonreference(self):
  with self.assertRaises(ValueError):parse_grid(self.split('Increase costs 20%'),'speed')
 def test_split_missing(self):
  with self.assertRaises(ValueError):parse_grid(self.split(''),'speed')
 def test_split_mixed(self):
  g=self.split('Base Sensitivity Scenario');i=next(i for i,r in enumerate(g) if r[0]=='Sensitivity:');g[i+1][1]='No Sensitivity Analysis Conducted'
  with self.assertRaises(ValueError):parse_grid(g,'speed')
 def test_missing_label(self):
  g=self.split('Base Sensitivity Scenario');g=[r for r in g if r[0]!='Sensitivity:']
  with self.assertRaises(ValueError):parse_grid(g,'speed')
 def test_encoding(self):
  a=batch(3,1,'01-01-2023');b=batch(2,1,'01-01-2026')
  for r in a.values():r['descriptions']['S1']='A – B'
  for r in b.values():r['descriptions']['S1']='A \x96 B'
  self.assertTrue(compare(a,b)['flags'])
 def test_different_section(self):
  a=batch(3,1,'01-01-2023');b=batch(2,1,'01-01-2026')
  for r in b.values():r['descriptions']['S1']='Trecho distinto'
  with self.assertRaises(ValueError):compare(a,b)
