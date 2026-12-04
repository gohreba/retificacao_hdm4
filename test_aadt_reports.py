import unittest,copy
from itertools import product
from report_inputs import parse_mt_aadt

def fixture():
 c={'study':'SC-110 teste','dates':[None,'04-12-2026'],'sensitivity':'no sensitivity analysis conducted','sections':{'S1':7.7,'S2':3.3},'descriptions':{'S1':'S1 - Pé da Serra','S2':'S2 - Pomerode'},'years':[2027,2028]}
 g=[['H D M - 4','MT AADT (by Vehicle)'],['Study Name:',c['study']],['Run Date:',c['dates'][1]],['Key','in each cell:','1st row','= Normal (& Diverted) traffic'],['','2nd row','= Generated traffic'],['','3rd row','= Total traffic']]
 for s,a in product(c['sections'],('BASE','PROJETO')):
  g += [['Section:',c['descriptions'][s]],['Alternative:',a],['Sensitivity:',c['sensitivity']],['','ON','VC1','VC2','VL','Total']]
  for y in c['years']:g += [[y,10,20,30,100,160],['',1,2,3,4,10],['',11,22,33,104,170]]
 return c,g
class AADTTests(unittest.TestCase):
 def test_actual_layout(self):
  c,g=fixture();t=parse_mt_aadt(g,c);self.assertEqual(len(t),16);self.assertEqual(t['S1','VL',2027],{'BASE':104,'PROJETO':104});self.assertEqual(t['S2','VC2',2028]['PROJETO'],33)
 def test_wrong_section(self):
  c,g=fixture();g[6][1]='S1 - outra estrada';self.assertRaises(ValueError,parse_mt_aadt,g,c)
 def test_wrong_date(self):
  c,g=fixture();g[2][1]='03-12-2026';self.assertRaises(ValueError,parse_mt_aadt,g,c)
 def test_wrong_scenario(self):
  c,g=fixture();g[8][1]='other';self.assertRaises(ValueError,parse_mt_aadt,g,c)
 def test_total_mismatch(self):
  c,g=fixture();g[12][5]=171;self.assertRaises(ValueError,parse_mt_aadt,g,c)
 def test_component_mismatch(self):
  c,g=fixture();g[12][1]=12;g[12][5]=171;self.assertRaises(ValueError,parse_mt_aadt,g,c)
 def test_missing_year(self):
  c,g=fixture();del g[-3:];self.assertRaises(ValueError,parse_mt_aadt,g,c)
 def test_duplicate(self):
  c,g=fixture();g+=copy.deepcopy(g[6:16]);self.assertRaises(ValueError,parse_mt_aadt,g,c)
 def test_conflicting_id(self):
  c,g=fixture();g.insert(9,['Sect ID:','S2']);self.assertRaises(ValueError,parse_mt_aadt,g,c)
 def test_reordered_classes(self):
  c,g=fixture();g=[r[:1]+list(reversed(r[1:5]))+r[5:] if len(r)==6 else r for r in g];self.assertEqual(parse_mt_aadt(g,c)['S1','VL',2027]['PROJETO'],104)
