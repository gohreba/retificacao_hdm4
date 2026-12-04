import unittest
from catalog import CATALOG
from expansion import PROFILES,normal_traffic_diagnostic,traffic_plan
from test_expansion import inputs
class DiagnosticTests(unittest.TestCase):
 def test_name_only(self):
  c='B3_SC-305';self.assertTrue(CATALOG['BNDES 3'][c].startswith('SC-305'));self.assertTrue(PROFILES[c]['name'].startswith('SC-305'));self.assertIn('SC-305',PROFILES[c]['study']);self.assertIn('SC-305',PROFILES[c]['names']['rede']);self.assertIn('SC-350',PROFILES[c]['legacy_study'])
 def test_real_sc305(self):
  _,_,db=inputs('B3_SC-305');a=normal_traffic_diagnostic(db);self.assertEqual(len(a['sections']),7);self.assertEqual(len(a['traffic']),7);self.assertEqual([g['AADT_classificado_total'] for g in a['traffic']],[3626]*4+[4082]*3);self.assertEqual(traffic_plan('B3_SC-305',db)[0],[])
 def test_empty(self):
  self.assertEqual(normal_traffic_diagnostic({'rede':{'tables':{}}}),{'sections':[],'traffic':[]})
