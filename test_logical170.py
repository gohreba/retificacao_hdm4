import io,unittest,copy
from pathlib import Path
from lxml import etree as E
from logical170 import *
from logical168 import make_rows
from test_logical import b1,actual,B1

class InstitutionalTests(unittest.TestCase):
 def test_pomerode_real(self):
  raw,c,t=b1();rr=make_rows(c,'SC-110',t,'projeção',iri=2.163);now=current_rows(c,t,'projeção',list(c['sections']));out=export_integrated(raw,'SC-110',rr,now);d=xlsx_read(out);s=d[PROFILES['SC-110'][0]]
  self.assertEqual((s['H1'],s['I1'],s['J1'],s['K1']),(F2026,F2027,'Fontes','Descrição do Indicador de Desempenho'))
  self.assertAlmostEqual(s['H4'],1951219.39148,places=4);self.assertAlmostEqual(s['H10'],.32450910936,places=9);self.assertAlmostEqual(s['I10'],.33394561769,places=9);self.assertEqual(s['I6'],2.163);self.assertAlmostEqual(s['I7'],35.54881323,places=7);self.assertEqual(s['I11'],'Pendente');self.assertEqual(s['D7'],'R$/veíc');self.assertEqual(s['D11'],'R$/veículo')
  self.assertEqual(s['I13'],'-');self.assertTrue(all(norm(n) in d for n in AUDIT_NAMES))
  with safe_zip(out) as z:
   _,_,r=sheet_xml(z,PROFILES['SC-110'][0]);cc=map_cells(r);styles=E.fromstring(z.read('xl/styles.xml'));self.assertEqual(cc['F4'].findtext(Q('f')),'4326*365');self.assertNotEqual(styles.find(Q('cellXfs'))[int(cc['I11'].get('s'))].get('fillId'),'0');self.assertIn('F13',sheet_xml(z,'ql geral')[2].find('.//'+Q('c')+'[@r="F11"]').findtext(Q('f')))
  self.assertEqual(s['J4'],'SIE ');self.assertEqual(s['G13'],11.04)
 def test_all_nine_models_layout(self):
  _,c,t=b1();rr=make_rows(c,'SC-110',t,'projeção',iri=2.163)
  for code in PROFILES:
   with self.subTest(code=code):
    p=next(Path('/mnt/data').glob('Quadros*BNDES 2*' if code.startswith('B2') else 'Quadros*BNDES 3*' if code.startswith('B3') else B1),None)
    if p is None:self.skipTest('Modelo privado ausente')
    raw=p.read_bytes();before=xlsx_read(raw);out=export_integrated(raw,code,rr,current_rows(c,t,'projeção',list(c['sections'])));after=xlsx_read(out);sheet=PROFILES[code][0];d=after[sheet];h=1 if code in ('SC-110','SC-283') else 2
    self.assertIn(F2026,d.values());self.assertIn(F2027,d.values());self.assertEqual(d['F'+str(h+1)],before[sheet]['F'+str(h+1)])
    if h==2:self.assertEqual(d['H2'],'Situação Atual original (ano não confirmado)');self.assertEqual(d['H3'],before[sheet]['H3']);self.assertEqual(d['I2'],F2026);self.assertEqual(d['J2'],F2027)
    # Non-target sheets retain cell values, including cached values of shifted references.
    for s in before:
     if s!=sheet:self.assertEqual(before[s],after[s])
    again=export_integrated(out,code,rr,current_rows(c,t,'projeção',list(c['sections'])));a=xlsx_read(again);self.assertEqual(after[sheet],a[sheet]);self.assertEqual(after[norm(AUDIT_NAMES[0])],a[norm(AUDIT_NAMES[0])])
 def test_consolidation_real(self):
  raw,c,t=b1();a=export_integrated(raw,'SC-110',make_rows(c,'SC-110',t,'projeção',iri=2.163),current_rows(c,t,'projeção',list(c['sections'])));_,c,t=b1('SC-283');b=export_integrated(a,'SC-283',make_rows(c,'SC-283',t,'projeção'),current_rows(c,t,'projeção',list(c['sections'])));d=xlsx_read(b);self.assertEqual(d[PROFILES['SC-110'][0]],xlsx_read(a)[PROFILES['SC-110'][0]]);self.assertAlmostEqual(d[PROFILES['SC-283'][0]]['I10'],.2524,places=4);self.assertEqual(sum(v=='SC-110' for v in d[norm(AUDIT_NAMES[0])].values()),10);self.assertEqual(sum(v=='SC-283' for v in d[norm(AUDIT_NAMES[0])].values()),10)
 def test_missing_2026_traffic(self):
  _,c,t=b1();t.pop(next(k for k in t if k[2]==2026));r=current_rows(c,t,'projeção',list(c['sections']));self.assertTrue(all(x['valor'] is None and x['status']=='PENDENTE' for x in r))
 def test_formula_movement(self):
  self.assertEqual(shift_formula("SUM($H$10:J12)+'Outra'!H10+\"H10\"",'alvo','alvo',8,2,10,1),"SUM($J$11:L13)+'Outra'!H10+\"H10\"")
  self.assertEqual(shift_formula("'Alvo'!F11+'Outra'!F11",'outra','alvo',8,2,10,1),"'Alvo'!F12+'Outra'!F11")
 def test_legacy_migration(self):
  p=Path('/mnt/data/aba11_BNDES1_Quadros_Logicos_2027_PRELIMINAR.xlsx')
  if not p.exists():self.skipTest('Modelo privado ausente')
  _,c,t=b1();a=export_integrated(p.read_bytes(),'SC-110',make_rows(c,'SC-110',t,'projeção',iri=2.163),current_rows(c,t,'projeção',list(c['sections'])));d=xlsx_read(a)[PROFILES['SC-110'][0]];self.assertFalse(any(str(v).startswith('Indicadores retificados — 2027 (v1.6.') for v in d.values()));self.assertEqual(d['I6'],2.163)
