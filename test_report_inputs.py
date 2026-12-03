import unittest,copy
from itertools import product
from report_inputs import parse_complement, aggregate, CLASSES
from onboarding import original_schedule

def fixture():
 c={'study':'SC-283 Chapecó - Arvoredo','dates':['01/12/2026','03/12/2026'],'sensitivity':'base sensitivity scenario','sections':{'S1':2.,'S2':3.},'years':[2026,2027]}
 g=[['Study Name:',c['study']],['Run Date:',c['dates'][1]]]
 for s,a in product(c['sections'],('BASE','PROJETO')):
  g += [['Section:',s],['Sect ID:',s],['Alternative:',a],['Length:',str(c['sections'][s])+' km'],['Sensitivity:',c['sensitivity']],['Year',*CLASSES],*[ [y,100,20,30,40] for y in c['years'] ]]
 return c,g
class ReportInputTests(unittest.TestCase):
 def test_aadt(self):
  c,g=fixture();t=parse_complement(g,c,'aadt',[2,3,4,5],'veic/dia');self.assertEqual(len(t),16);self.assertEqual(t['S1','VL',2027],{'BASE':100,'PROJETO':100})
 def test_metadata(self):
  c,g=fixture();g[1][1]='02/12/2026'
  with self.assertRaises(ValueError):parse_complement(g,c,'aadt',[2,3,4,5],'veic/dia')
 def test_wrong_class(self):
  c,g=fixture()
  with self.assertRaises(ValueError):parse_complement(g,c,'aadt',[3,2,4,5],'veic/dia')
 def test_missing_year(self):
  c,g=fixture();g.pop()
  with self.assertRaises(ValueError):parse_complement(g,c,'iri',[2],'m/km')
 def test_duplicate(self):
  c,g=fixture();g.append(g[-1])
  with self.assertRaises(ValueError):parse_complement(g,c,'iri',[2],'m/km')
 def test_iri(self):
  c,g=fixture();t=parse_complement(g,c,'iri',[2],'m/km');t['S2','BASE',2027]=200
  self.assertEqual(aggregate(t,c,'iri','m/km','BASE',[2027],'m/km'),160)
 def test_co2(self):
  c,g=fixture();t=parse_complement(g,c,'co2',[2],'kg/ano');self.assertAlmostEqual(aggregate(t,c,'co2','kg/ano','PROJETO',[2026,2027],'Toneladas'),0.4)
  with self.assertRaises(ValueError):aggregate(t,c,'co2','kg/ano','PROJETO',[2027],'Toneladas CO2 Equivalente')
 def test_schedule(self):
  r={'study':'SC-283 Chapecó - Arvoredo','lengths':{'S1':2,'S2':3},'records':[{'secao':s,'alternativa':'PROJETO','ano':y,'capital':1 if y>=start else 0} for s,start in [('S1',2023),('S2',2024)] for y in (2023,2024,2025)]}
  self.assertEqual([x['duracao_proposta_ate_2026'] for x in original_schedule(r,'B2_SC-283')],[4,3])
  with self.assertRaises(ValueError):original_schedule(r,'SC-283')
