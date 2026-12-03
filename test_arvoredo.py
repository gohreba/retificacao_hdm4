import unittest,json,csv,io,zipfile,copy
from pathlib import Path
from arvoredo import *
from core import reconcile
from budget import prepare_budget

class ArvoredoTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  root=Path(__file__).resolve().parent.parent
  paths=[root/'aba5_B2_SC-283_diagnostico.zip',root/'aba8_B2_SC-283_inspecao_mdb.zip']
  if not all(p.exists() for p in paths):raise unittest.SkipTest('Pacotes contratuais de inspeção não distribuídos.')
  with zipfile.ZipFile(paths[0]) as z:
   cls.w=json.loads(z.read('planilha_valores_cache.json'));cls.m=json.loads(z.read('diagnostico.json'))['medicao']
  with zipfile.ZipFile(paths[1]) as z:
   cls.dbs={}
   for role in ('projeto','rede','padroes'):
    tables={}
    for n in z.namelist():
     if n.startswith('inspecao/'+role+'/') and n.endswith('.csv'):
      reader=csv.DictReader(io.StringIO(z.read(n).decode('utf-8-sig')),delimiter=';');name=Path(n).stem;tables[name]={'columns':reader.fieldnames,'rows':list(reader),'actual':name}
    cls.dbs[role]={'tables':tables,'catalog':json.loads(z.read('inspecao/'+role+'_catalogo.json')),'sha256':HASHES[role]}
  cls.p=budget_profile(cls.w,cls.m);cls.mapped,cls.summary=prepare_budget(cls.p,cls.m,CODE)
 def test_budget(self):
  self.assertEqual(len(self.mapped),14);self.assertAlmostEqual(sum(r['acumulado'] for r in self.mapped),33159836.39,places=2);self.assertEqual(self.p['length'],12.88);self.assertAlmostEqual(self.summary['global_financeiro']*.8,self.summary['global_economico'],places=6)
 def test_traffic_both_sources(self):
  totals={}
  for source in ('mdb','excel'):
   ops,detail,series=traffic_plan(self.dbs,self.w,source);self.assertEqual(len(series),120);self.assertEqual(len(detail),12)
   old=self.dbs['projeto'];new=apply_expected(old,ops);self.assertTrue(verify_database(old,new,ops))
   for t in ('Prj_divPeriods','Prj_sectPeriodsDiv','Prj_sectPeriodsDivVals'):
    self.assertEqual([r for r in rows(old,t) if r['ALTTIVE_ID']=='0'],[r for r in rows(new,t) if r['ALTTIVE_ID']=='0'])
    self.assertEqual([r for r in rows(old,t) if r['ALTTIVE_ID']=='1' and r['DIVPD_ID']=='1'],[{**r,'DIVPD_ID':'1'} for r in rows(new,t) if r['ALTTIVE_ID']=='1' and r['DIVPD_ID']=='2'])
   self.assertEqual(sorted((r['ALTTIVE_ID'],r['START_YEAR']) for r in rows(new,'Prj_divPeriods')),[('0','2026'),('0','2030'),('1','2026'),('1','2027'),('1','2031')]);self.assertTrue(all(r['vmd_base']==r['vmd_projeto'] for r in series if r['ano']==2026))
   totals[source]=sum(r['projeto_2027'] for r in detail if r['secao']=='S2')
  self.assertGreater(totals['mdb'],totals['excel'])
 def test_split(self):
  ops,plan=improvement_plan(self.dbs,self.summary,{'0':2024,'1':2023,'2':2023,'3':2025},'postergar');self.assertAlmostEqual(sum(r['economico_total'] for r in plan),self.summary['global_economico'],places=6);self.assertEqual([r['duracao'] for r in plan],[3,4,4,2]);self.assertAlmostEqual(sum(r['economico_km'] for r in plan if r['secao']=="S2'"),self.summary['global_economico']/12.88,places=6)
  self.assertEqual(sum(o['table']=='Prj_sectOptMaint' for o in ops),3)
  for role in ('projeto','padroes'):
   subset=[o for o in ops if o['role']==role];self.assertTrue(verify_database(self.dbs[role],apply_expected(self.dbs[role],subset),subset))
 def test_reject_changed_hash(self):
  d=copy.deepcopy(self.dbs);d['projeto']['sha256']='x'
  with self.assertRaises(ValueError):traffic_plan(d,self.w,'mdb')
 def test_reject_ambiguous_start(self):
  with self.assertRaises(ValueError):improvement_plan(self.dbs,self.summary,{'0':2024,'1':2023,'2':2023,'3':2024},'postergar')
 def test_unified_tabs(self):
  import ast
  for file in ('app.py','onboarding.py'):
   tree=ast.parse(Path(__file__).with_name(file).read_text());self.assertTrue(any(len(n.args[0].elts)==11 for n in ast.walk(tree) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='tabs' and n.args and isinstance(n.args[0],ast.List)))
