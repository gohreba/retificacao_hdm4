import unittest,copy,math,zipfile,io
from pathlib import Path
from logical import *
P=Path(__file__).resolve().parent.parent
B1='Quadros Lógicos - Individuais e Geral - BNDES1.xlsx'
CP='HDM4_comparacao_resultados (1).zip'
TR='aba07_retiftrafego.zip'

def actual(name):
 p=P/name
 if not p.exists():raise unittest.SkipTest('Fixture privada não distribuída: '+name)
 return p.read_bytes()

def b1(code='SC-110'):
 names=(CP,TR) if code=='SC-110' else ('aba10_HDM4_comparacao_resultados_v154.zip','aba7_SC-283_orcamento_trafego_PRELIMINAR.zip')
 c=load_package(actual(names[0]));return actual(B1),c,traffic_data(actual(names[1]),c,code,True)

class LogicalTests(unittest.TestCase):
 def test_layout_all(self):
  for code in PROFILES:
   pattern='Quadros*BNDES 2*' if code.startswith('B2') else 'Quadros*BNDES 3*' if code.startswith('B3') else B1
   f=next(P.glob(pattern),None)
   if f is None:self.skipTest('Modelo privado não distribuído')
   sheet,d,h,rows=layout(f.read_bytes(),code)
   self.assertEqual(h,1 if code in ('SC-110','SC-283') else 2)
   self.assertEqual(rows['volume'],4 if h==1 else 5)
   self.assertEqual(rows['maintenance'],10)
 def test_weighting(self):
  # Two sections with different lengths and volumes: independent expected identities.
  c={'years':[2027],'sections':{'S1':2.,'S2':3.},'matched':{'speed':[],'ruc':[]}}
  t={}
  for s in c['sections']:
   for k in CLASSES:
    n=100 if s=='S1' else 200;v=40 if s=='S1' else 60;u=2 if s=='S1' else 3
    t[s,k,2027]={'BASE':n,'PROJETO':n}
    for kind,metric,val in [('speed','velocidade',v),('ruc','voc_unit',u)]:c['matched'][kind].append({'secao':s,'alternativa':'PROJETO','ano':2027,'classe':k,'indicador':metric,'retificado':val})
  r=traffic_metrics(c,t,'PROJETO',2027)
  self.assertAlmostEqual(r['vkt_dia'],3200);self.assertAlmostEqual(r['vht_dia'],60)
  self.assertAlmostEqual(r['speed'],3200/60);self.assertAlmostEqual(r['volume'],640*365)
  self.assertAlmostEqual(r['cost_km'],2.75);self.assertAlmostEqual(r['cost_route'],13.75)
  self.assertAlmostEqual(r['time'],60*5/(3200/60))
 def test_real_exports(self):
  for code in ('SC-110','SC-283'):
   raw,c,t=b1(code);pr=build_preview(raw,c,code,t,'Projeção',None,2027,(2022,2033),'voc_unit','365','total/km');rr=pr[-1]
   chosen=[r['celula'] for r in rr if r['proposto'] is not None];self.assertEqual(set(chosen),{'G4','G7','G8','G9','G10'})
   result,bundle,name=export_logical(raw,c,code,pr,chosen,2027,None,{'teste':True});self.assertTrue(name.startswith('aba11_'))
   with safe_zip(raw) as z,safe_zip(result) as n:
    _,path,root=sheet_xml(n,pr[0]);self.assertEqual(set(z.namelist()),set(n.namelist()));self.assertEqual([x for x in z.namelist() if z.read(x)!=n.read(x)], [x for x in z.namelist() if x in (path,'xl/workbook.xml')]);cells={x.get('r'):x for x in root.iter(Q('c'))};self.assertTrue(cells['G4'].findtext(Q('f')).endswith('*365'));self.assertEqual(cells['F4'].findtext(Q('f')),sheet_xml(z,pr[0])[2].find('.//'+Q('c')+'[@r="F4"]').findtext(Q('f')))
   self.assertEqual(xlsx_read(result)[pr[0]]['F4'],pr[1]['F4'])
   with safe_zip(bundle) as z:self.assertEqual(json.loads(z.read('auditoria_quadro_logico.json'))['status'],'PRELIMINAR_PARCIAL_NAO_APROVADO')
 def test_missing_traffic(self):
  raw,c,t=b1();pr=build_preview(raw,c,'SC-110',None,'',None,2027)
  self.assertTrue(all(r['proposto'] is None for r in pr[-1]))
  with self.assertRaises(ValueError):export_logical(raw,c,'SC-110',pr,[],2027,None,{})
 def test_wrong_project_and_traffic(self):
  raw,c,t=b1()
  with self.assertRaises(ValueError):build_preview(raw,c,'SC-283',t)
  with self.assertRaises(ValueError):traffic_data(actual('aba7_SC-283_orcamento_trafego_PRELIMINAR.zip'),c,'SC-110',True)
  t.pop(next(k for k in t if k[2]==2027))
  with self.assertRaises(ValueError):traffic_metrics(c,t,'PROJETO',2027)
 def test_maintenance_units_and_period(self):
  raw,c,t=b1();v=maintenance(c,'PROJETO',2022,2033,'R$ x milhões',None);self.assertAlmostEqual(v*1e6/11,maintenance(c,'PROJETO',2022,2033,'R$/km','total/km'))
  with self.assertRaises(ValueError):maintenance(c,'PROJETO',2027,2046,'R$ x milhões',None)
  with self.assertRaises(ValueError):maintenance(c,'PROJETO',2027,2033,'R$/(veíc.dia)','total/veiculos_equivalentes',t)
 def test_supplement(self):
  raw,c,t=b1();pr=build_preview(raw,c,'SC-110',t,'Projeção',None,2027,supplement=[{'celula':'G6','valor':'3.1','unidade':'m/km','referencia':'2027','fonte':'Teste — valor hipotético'}]);self.assertEqual(next(r['proposto'] for r in pr[-1] if r['celula']=='G6'),3.1)
  with self.assertRaises(ValueError):build_preview(raw,c,'SC-110',t,'Projeção',None,2027,supplement=[{'celula':'G4','valor':'1','unidade':'Veículos','referencia':'2027','fonte':'Teste'}])
 def test_b2_b3_layout_simulated_values(self):
  # Layout and output regression only; synthetic relabeling is NOT actual B2/B3 validation.
  _,c,t=b1()
  for code,pattern,study,by in [('B2_SC-283','Quadros*BNDES 2*','SC-283 Chapecó - Arvoredo',2023),('B3_SC-492','Quadros*BNDES 3*','SC-492 Romelândia - São Miguel da Boa Vista',2024)]:
   file=next(P.glob(pattern),None)
   if file is None:self.skipTest('Modelo privado não distribuído')
   raw=file.read_bytes();cc=copy.deepcopy(c);cc['study']=study
   pr=build_preview(raw,cc,code,t,'Teste sintético',by,2027,(2022,2033),'voc_unit','365','total/veiculos_equivalentes');valid=[r['celula'] for r in pr[-1] if r['proposto'] is not None]
   self.assertTrue({'F5','G5','F6','G6','F7','G7','F8','G8','F10','G10'}<=set(valid))
   a,b,n=export_logical(raw,cc,code,pr,valid,2027,by,{'teste_sintetico':True});self.assertEqual(xlsx_read(a)[pr[0]].get('H5'),pr[1].get('H5'))
