import unittest, copy, zipfile, io
from results import parse_grid,compare,export_comparison,KINDS

def fixture(kind,capital,net,date):
 rows=[]
 def add(*v):rows.append(list(v)+['']*(14-len(v)))
 add(KINDS[kind]);add('Study Name:','Projeto exemplo');add('Run Date:',date)
 if kind in ('agency','comparison'):add('Currency:','Real (millions)')
 elif kind=='ruc':add('Currency:','Real')
 for alt in (['PROJETO'] if kind=='comparison' else ['BASE','PROJETO']):
  add('Section:','Seção exemplo');add('Alternative:',alt);add('Sect ID:','S1');add('Length:','1,00 km');add('Sensitivity:','No Sensitivity Analysis Conducted')
  if kind=='agency':
   add('Year','Capital','Recurrent','Special','Total RAC','MT Vehicle Operation','MT Travel Time','NMT','Accidents','Total RUC','Social','Total')
   x=capital if alt=='PROJETO' else 0;add(2022,x,0,0,x,1,1,0,0,2,0,x+2)
  elif kind=='comparison':
   add('Year','Capital','Recurrent','Special','MT VOC','MT Time','NMT','Generated MT VOC','MT Time','NMT','Accidents','Social','Net Benefits')
   add(2022,capital,0,0,net+capital,0,0,0,0,0,0,0,net)
  else:
   add('','VL','ON','VC1','VC2','Average')
   if kind=='speed':add('2022',50,45,40,35,42.5)
   else:add('2022',1,2,3,4);add('',.5,.5,.5,.5);add('',1.5,2.5,3.5,4.5)
 return rows

def batch(cap,net,date):return {k:parse_grid(fixture(k,cap,net,date),k) for k in KINDS}
class ResultsTests(unittest.TestCase):
 def test_comparison(self):
  c=compare(batch(3,1,'01-01-2021'),batch(2,-1,'01-01-2026'));self.assertEqual(next(r for r in c['summary'] if r['secao']=='TOTAL' and r['indicador']=='net')['delta'],-2e6);self.assertTrue(c['flags'])
  with zipfile.ZipFile(io.BytesIO(export_comparison(c))) as z:self.assertIsNone(z.testzip());self.assertEqual(len(z.namelist()),8)
 def test_mixed_lot(self):
  a=batch(3,1,'01-01-2021');b=batch(2,-1,'01-01-2026');b['ruc']['date']='01-01-2021'
  with self.assertRaises(ValueError):compare(a,b)
 def test_incomplete(self):
  rows=fixture('speed',3,1,'01-01-2021');rows.pop()
  with self.assertRaises(ValueError):parse_grid(rows,'speed')
 def test_invalid_units(self):
  rows=fixture('agency',3,1,'01-01-2021');rows[3][1]='USD'
  with self.assertRaises(ValueError):parse_grid(rows,'agency')
if __name__=='__main__':unittest.main()
