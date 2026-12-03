import io,json,unittest,zipfile,copy
from pathlib import Path
from dashboard import *
from test_results import batch

def sample(cap,net,tag):
 a=batch(3,1,'01-01-2021');b=batch(cap,net,'01-01-2026')
 for v,lot in [('a',a),(tag,b)]:
  for k in KINDS:lot[k]['sha256']=hashlib.sha256((v+k).encode()).hexdigest()
 return compare(a,b)

class DashboardTests(unittest.TestCase):
 def test_reopen(self):
  c=sample(2,2,'b');d=load_package(export_comparison(c));self.assertEqual(total(d,'retificado','net'),2e6)
 def test_history(self):
  c=sample(2,2,'b');h=sample(2,-1,'c');self.assertIs(compatible_history(c,h),h);self.assertEqual(len(scenarios(c,h)),3)
  with self.assertRaises(ValueError):compatible_history(c,c)
  h['sources']['original']['speed']['sha256']='0'*64
  with self.assertRaises(ValueError):compatible_history(c,h)
 def test_changed_csv_blocked(self):
  c=sample(2,2,'b');c['summary'][0]['retificado']+=1e6
  with self.assertRaises(ValueError):load_package(export_comparison(c))
 def test_waterfall(self):
  c=sample(2,2,'b');d=vpl_components(c,'retificado');self.assertAlmostEqual(sum(d.values()),2e6);self.assertEqual(waterfall(c).data[0].measure[-1],'total')
 def test_figures(self):
  c=sample(2,2,'b');h=sample(2,-1,'c')
  for f in (group_chart(c,h,['net','vpl_estimado'],'test'),annual_chart(c,h,'net'),section_chart(c,h),base_chart(c,h),waterfall(c),unit_chart(c,h,'S1','Média simples','velocidade'),unit_chart(c,h,'S1','VL','ruc_unit')):self.assertTrue(f.to_json())
  self.assertEqual(sum(x.name.startswith('Base') for x in unit_chart(c,h,'S1','VL','velocidade').data),1)
 def test_real_packages(self):
  p=Path(__file__).parent.parent;new=p/'HDM4_comparacao_resultados (1).zip';old=p/'HDM4_comparacao_resultados.zip'
  if not(new.exists() and old.exists()):self.skipTest('Pacotes privados não distribuídos')
  c=load_package(new.read_bytes());h=compatible_history(c,load_package(old.read_bytes()))
  self.assertAlmostEqual(total(c,'retificado','vpl_estimado'),4947573.82,places=2);self.assertAlmostEqual(total(h,'retificado','net'),-64302270.63,places=2)
  self.assertEqual(sum(r['Registros divergentes'] for r in base_checks(c)),0)
  self.assertIn('Plotly.newPlot',html_report(c,h))
if __name__=='__main__':unittest.main()
