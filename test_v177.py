"""Regression tests for comparison identity and complementary QL validation."""
import copy,unittest,zipfile,io,json,math
from pathlib import Path
from comparison_audit import *
from dashboard import load_package
from results import export_comparison,compare
from test_dashboard import sample
from test_results import batch
from logical168 import maintenance_period,default_scope,check_complement
from logical import traffic_data
from test_iri_reports import context,grid
from iri_reports import parse_iri_grid,merge_iri_reports

class V177(unittest.TestCase):
 def test_deterministic_export_and_identity(self):
  c=sample(2,2,'b');raw=export_comparison(c);self.assertEqual(raw,export_comparison(c));d=load_package(raw)
  self.assertEqual(comparison_id(c),comparison_id(d));self.assertEqual(d['id_comparacao'],comparison_id(d))
  require_active_reference(d,c)
 def test_stale_reference_even_same_names_dates(self):
  c=sample(2,2,'b');old=sample(3,2,'b');self.assertNotEqual(comparison_id(c),comparison_id(old))
  with self.assertRaisesRegex(ValueError,'ZIP diferente'):require_active_reference(old,c)
  require_active_reference(old,None)
 def test_id_includes_origin_and_values(self):
  c=sample(2,2,'b');a=copy.deepcopy(c);a['sources']['retificado']['agency']['sha256']='0'*64
  self.assertNotEqual(comparison_id(c),comparison_id(a))
  a=copy.deepcopy(c);a['matched']['agency'][0]['retificado']+=1
  self.assertNotEqual(comparison_id(c),comparison_id(a))
 def test_legacy_package(self):
  c=sample(2,2,'b');raw=export_comparison(c);out=io.BytesIO()
  with zipfile.ZipFile(io.BytesIO(raw)) as z,zipfile.ZipFile(out,'w') as w:
   for n in z.namelist():
    b=z.read(n)
    if n=='auditoria_resultados.json':d=json.loads(b);d.pop('id_comparacao');b=json.dumps(d).encode()
    w.writestr(n,b)
  self.assertEqual(comparison_id(load_package(out.getvalue())),comparison_id(c))
 def test_tampered_id(self):
  raw=export_comparison(sample(2,2,'b'));out=io.BytesIO()
  with zipfile.ZipFile(io.BytesIO(raw)) as z,zipfile.ZipFile(out,'w') as w:
   for n in z.namelist():
    b=z.read(n)
    if n=='auditoria_resultados.json':d=json.loads(b);d['id_comparacao']='0'*64;b=json.dumps(d).encode()
    w.writestr(n,b)
  with self.assertRaisesRegex(ValueError,'Identificador'):load_package(out.getvalue())
 def test_old_alias_strict(self):
  a=batch(3,1,'01-01-2021');b=batch(2,2,'01-01-2026')
  for r in a.values():r['study']+=' old'
  with self.assertRaises(ValueError):compare(a,b)
  c=compare(a,b,allow_old_suffix=True);self.assertEqual(c['study'],b['agency']['study']);self.assertTrue(c['study_names']['original'].endswith(' old'))
  for r in a.values():r['study']='Outro projeto old'
  with self.assertRaises(ValueError):compare(a,b,allow_old_suffix=True)
 def test_numeric_identity_distinct_hashes(self):
  a=batch(3,1,'01-01-2021');b=batch(3,1,'01-01-2026');c=compare(a,b)
  self.assertTrue(all(x['divergentes']==0 for x in numeric_identity(c)));self.assertTrue(any('resultados numéricos são idênticos' in x for x in c['flags']))
 def test_complement_all_differences(self):
  c=sample(2,2,'b');report=batch(2,2,'01-01-2026')['agency'];d=complement_differences(c,report);self.assertEqual((d['comparados'],d['divergentes']),(10,0))
  report['records'][0]['recurrent']+=500;report['records'][1]['capital']+=1000
  d=complement_differences(c,report);self.assertEqual(d['divergentes'],2);self.assertEqual(d['linhas'][0]['diferenca'],500);self.assertIsNone(d['linhas'][0]['diferenca_pct'])
  self.assertEqual(d['linhas'][1]['diferenca_abs'],1000)
 def test_complement_tolerance_and_keys(self):
  c=sample(2,2,'b');r=batch(2,2,'01-01-2026')['agency'];r['records'][0]['recurrent']=1.99
  self.assertEqual(complement_differences(c,r)['divergentes'],0);r['records'][0]['recurrent']=2.01;self.assertEqual(complement_differences(c,r)['divergentes'],1)
  r['records'].pop();self.assertRaisesRegex(ValueError,'Chaves',complement_differences,c,r)
 def test_real_legacy_capinzal_reference(self):
  p=Path(__file__).resolve().parent.parent/'aba10_Capinzal_Piratuba_comparacao_v167.zip'
  if not p.exists():self.skipTest('ZIP privado não distribuído')
  c=load_package(p.read_bytes());idx={}
  for x in c['matched']['agency']:
   k=(x['secao'],x['alternativa'],x['ano']);idx.setdefault(k,dict(zip(('secao','alternativa','ano'),k)))[x['indicador']]=x['retificado']
  r={'study':c['study'],'sensitivity':c['sensitivity'],'lengths':c['sections'],'descriptions':c['sources']['retificado']['agency']['descriptions'],'years':c['years']+[2036],'date':c['dates'][1],'records':list(idx.values())}
  # Real reference data with a synthetic extension: no claim of a new HDM-4 run.
  d=check_complement(c,r,'B2_SC-150_SC-390')['diagnostico_periodo_comum'];self.assertEqual((d['comparados'],d['divergentes']),(1300,0))
  r['records'][0]['recurrent']+=100
  with self.assertRaises(ComplementMismatch) as e:check_complement(c,r,'B2_SC-150_SC-390')
  self.assertEqual(e.exception.diagnostic['divergentes'],1)
 def test_period_and_scope(self):
  self.assertEqual(maintenance_period('B3_SC-305'),(2027,2036));self.assertEqual(maintenance_period('B3_SC-492'),(2027,2046));self.assertEqual(default_scope('B3_SC-492',{'S1':5,"S1'":3.6,'S2':10}),['S1',"S1'"]);self.assertEqual(default_scope('B3_SC-492',{'S1':5}),[])
 def test_partial_iri_only_with_target_after(self):
  g=grid(('S1',));i=next(i for i,r in enumerate(g) if r and r[0]=='Alternative:' and r[1]=='PROJETO');j=next(j for j in range(i,len(g)) if g[j] and g[j][0]==2026);del g[j:j+3]
  with self.assertRaisesRegex(ValueError,'incompleta'):parse_iri_grid(g,context())
  r=parse_iri_grid(g,context(),allow_partial=True);self.assertFalse(r['observacoes'][0]['serie_completa']);self.assertAlmostEqual(merge_iri_reports([('p.xls','0'*64,r)],context(),['S1'])[0],2.16)
  g.pop();self.assertRaisesRegex(ValueError,'After works',parse_iri_grid,g,context(),allow_partial=True)
 def test_iri_outside_scope(self):
  g=grid();g.pop();r=parse_iri_grid(g,context(),sections=['S1']);self.assertEqual([o['secao'] for o in r['observacoes']],['S1'])
 def test_missing_traffic_series_explained(self):
  out=io.BytesIO();code='B3_SC-492';c={'study':'SC-492 Romelândia Boa Vista','sections':{'S1':5}}
  with zipfile.ZipFile(out,'w') as z:z.writestr('auditoria_trafego.json',json.dumps({'efeitos':2027,'projeto':'SC-492 Romelândia Boa Vista'}))
  with self.assertRaisesRegex(ValueError,'MT AADT'):traffic_data(out.getvalue(),c,code,True)
