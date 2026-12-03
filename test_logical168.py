import unittest,copy,math,zipfile
from logical168 import *
from test_logical import b1
from test_workspace_ui import FakeUI,Upload,make_zip
from workspace_ui import show_workspace,attach_schedule_report

class Logical168Tests(unittest.TestCase):
 def test_validated_cargo_and_voc(self):
  for code,cargo,voc in [('SC-110',33.39,35.55),('SC-283',25.24,48.90)]:
   raw,c,t=b1(code);rr={r['indicador']:r for r in make_rows(c,code,t,'projeção')};self.assertAlmostEqual(rr['cargo']['valor'],cargo,places=2);self.assertAlmostEqual(rr['cost']['valor'],voc,places=2);self.assertTrue(rr['cargo']['status'].startswith('COINCIDE'))
 def test_consolidated_preserves_history(self):
  raw,c,t=b1();before=xlsx_read(raw);a=export_sheet(raw,'SC-110',make_rows(c,'SC-110',t,'projeção'));_,c,t=b1('SC-283');b=export_sheet(a,'SC-283',make_rows(c,'SC-283',t,'projeção'));after=xlsx_read(b)
  for sheet,data in before.items():
   self.assertTrue(all(after[sheet].get(k)==v for k,v in data.items()))
  for code in ('SC-110','SC-283'):self.assertIn('Indicadores retificados — 2027 (v1.6.8)',after[PROFILES[code][0]].values())
  b2=export_sheet(b,'SC-283',make_rows(c,'SC-283',t,'projeção'));self.assertEqual(after,xlsx_read(b2))
 def test_maintenance_period_and_denominator(self):
  self.assertEqual(maintenance_period('SC-110'),(2027,2036));self.assertEqual(maintenance_period('B2_SC-465'),(2027,2046));ys=list(range(2027,2037));r={'years':ys,'lengths':{'S1':2,'S2':3},'records':[dict(secao=s,ano=y,alternativa='PROJETO',recurrent=36500,special=0,capital=1e8) for s,y in product(['S1','S2'],ys)]};t={(s,k,y):{'PROJETO':100 if s=='S1' else 200} for s,k,y in product(r['lengths'],CLASSES,ys)}
  v,rr=maintenance_actual(r,t,list(r['lengths']),2027,2036);self.assertAlmostEqual(v,73000/(640*365));self.assertEqual(len(rr),10)
  with self.assertRaises(ValueError):maintenance_actual(r,t,list(r['lengths']),2027,2046)
  t.pop(('S1','VL',2036));with_error=lambda:maintenance_actual(r,t,list(r['lengths']),2027,2036);self.assertRaises(ValueError,with_error)
 def test_horizon_operation(self):
  db={'tables':{'Project':{'rows':[{'NAME':'Restauração SC-110, Pomerode - Pé da Serra - VARIAÇÃO VMD','START_YEAR':'2022','END_YEAR':'2033'}]}}};op=horizon_operation(db,'SC-110',2036);self.assertEqual((op['field'],op['old'],op['new']),('END_YEAR','2033','2036'));self.assertEqual(db['tables']['Project']['rows'][0]['END_YEAR'],'2033');self.assertRaises(ValueError,horizon_operation,db,'SC-283',2036)
 def test_report_not_required_at_intake(self):
  ui=FakeUI(Upload('workspace.zip',make_zip()));ctx=show_workspace(ui,'BNDES 2','B2_SC-283','Arvoredo');self.assertIsNone(ctx['report']);self.assertNotIn('relatorio_original',ctx['blobs']);self.assertFalse(any('Relatório ORIGINAL' in str(a[1]) for a in ui.calls));old=ctx['token'];ui.overrides['Relatório original de custos anuais (.xls) — conferência do cronograma']=Upload('orig.xls',b'fake');ctx=attach_schedule_report(ui,ctx,ui,'B2_SC-283');self.assertEqual(ctx['token'],old);self.assertEqual(ctx['blobs']['relatorio_original'],b'fake')
