import unittest,copy
from iri_reports import parse_iri_grid,merge_iri_reports

def context():
 return {'study':'SC-110 test','dates':['old','03-12-2026'],'sensitivity':'no sensitivity analysis conducted','years':[2026,2027],'sections':{'S1':7.7,'S2':3.3},'sources':{'retificado':{'agency':{'descriptions':{'S1':'S1 - Teste A','S2':'S2 - Teste B'}}}}}

def grid(sections=('S1','S2'),header=True):
 c=context();rows=[['H D M - 4','Pavement Condition (Bituminous Pavements)'],['Study Name:',c['study']],['Run Date:',c['dates'][1]]] if header else []
 for s in sections:
  for alt in ('BASE','PROJETO'):
   rows.extend([['Section:',c['sources']['retificado']['agency']['descriptions'][s]],['Alternative:',alt],['Sensitivity:','No Sensitivity Analysis Conducted'],['Length:',str(c['sections'][s])+'km'],['End of Year Condition'],['Year','','','', '','', 'Roughness'],['','','','','','','IRI'],['','','','','','','(m/km)']])
   for y in c['years']:
    val=5 if alt=='BASE' else (2.16 if s=='S1' else 2.17)
    rows.extend([[y,'','','Before works','','',val+0.3],[],['','','','After works','','',val]])
 return rows

def report(g,name='test.xls'):return name,'0'*64,parse_iri_grid(g,context())

class IriTests(unittest.TestCase):
 def test_after_works_and_weights(self):
  v,m=merge_iri_reports([report(grid())],context(),['S1','S2']);self.assertAlmostEqual(v,2.163);self.assertEqual(m['secoes'][0]['coluna_iri'],7);self.assertAlmostEqual(m['secoes'][0]['iri_antes'],2.46)
 def test_duplicate_page(self):
  v,m=merge_iri_reports([report(grid()),report(grid(('S2',),False),'page.xls')],context(),['S1','S2']);self.assertAlmostEqual(v,2.163);self.assertEqual(m['secoes'][1]['duplicidades_identicas'],1)
 def test_conflicting_duplicate(self):
  g=grid(('S2',),False);g[-1][-1]=2.9
  with self.assertRaisesRegex(ValueError,'divergente'):merge_iri_reports([report(grid()),report(g)],context(),['S1','S2'])
 def test_missing_section(self):
  with self.assertRaisesRegex(ValueError,'S2'):merge_iri_reports([report(grid(('S1',)))],context(),['S1','S2'])
 def test_headerless(self):
  rr=[report(grid(('S1',))),report(grid(('S2',),False))]
  with self.assertRaisesRegex(ValueError,'páginas avulsas'):merge_iri_reports(rr,context(),['S1','S2'])
  self.assertAlmostEqual(merge_iri_reports(rr,context(),['S1','S2'],True)[0],2.163)
 def test_wrong_identity(self):
  for i,v in [(1,'outro projeto'),(2,'01-12-2026')]:
   g=grid();g[i][1]=v
   with self.assertRaises(ValueError):report(g)
 def test_wrong_sensitivity(self):
  g=grid();next(r for r in g if r and r[0]=='Sensitivity:')[1]='High Costs'
  with self.assertRaisesRegex(ValueError,'sensibilidade'):report(g)
 def test_missing_after_works(self):
  g=grid();g.pop()
  with self.assertRaisesRegex(ValueError,'incompleta'):report(g)
 def test_graph(self):
  with self.assertRaisesRegex(ValueError,'gráfico'):report([['Average Roughness by Section (Graph)']])
 def test_scope(self):
  self.assertAlmostEqual(merge_iri_reports([report(grid())],context(),['S2'])[0],2.17)
