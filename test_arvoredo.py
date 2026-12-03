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
 def test_accept_reexport_same_content(self):
  d=copy.deepcopy(self.dbs);d['projeto']['sha256']='x';d['projeto']['tables']['Prj_divPeriods']['rows'].reverse()
  self.assertEqual(traffic_plan(d,self.w,'mdb')[2],traffic_plan(self.dbs,self.w,'mdb')[2])
 def test_reject_changed_content(self):
  d=copy.deepcopy(self.dbs);d['projeto']['sha256']='x';d['projeto']['tables']['Prj_sectPeriodsDiv']['rows'][0]['NEW_AADT']='999999'
  with self.assertRaisesRegex(ValueError,'MDB projeto'):traffic_plan(d,self.w,'mdb')
 def test_budget_independent_from_report_and_mdb(self):
  blobs={'planilha':b'reexported workbook','medicao':b'new measurement'}
  p=validate_budget_inputs(blobs,self.w,self.m,True)
  self.assertEqual(p['hashes']['workbook'],sha(blobs['planilha']))
  self.assertAlmostEqual(prepare_budget(p,self.m,CODE)[1]['global_economico'],self.summary['global_economico'])
 def test_new_measurement(self):
  m=copy.deepcopy(self.m);m['rows'][0]['acumulado']+=1000;m['total']+=1000;m['sha256']='new measurement'
  p=validate_budget_inputs({'planilha':b'x','medicao':b'y'},self.w,m,True)
  self.assertGreater(prepare_budget(p,m,CODE)[1]['global_economico'],self.summary['global_economico'])
 def test_bad_contract_and_missing_confirmation(self):
  blobs={'planilha':b'x','medicao':b'y'}
  with self.assertRaisesRegex(ValueError,'Confirme'):validate_budget_inputs(blobs,self.w,self.m,False)
  m=copy.deepcopy(self.m);m['contract']='CT-00039/2021'
  with self.assertRaisesRegex(ValueError,'Contrato'):validate_budget_inputs(blobs,self.w,m,True)
 def test_bad_layout(self):
  w=copy.deepcopy(self.w);w['orcamento']['B6']='Outro grupo'
  with self.assertRaisesRegex(ValueError,'Grupos'):budget_profile(w,self.m)
 def test_bad_report(self):
  report={'years':list(range(2023,2036)),'lengths':{k:float(v) for k,v in LENGTHS.items()},'sensitivity':'base sensitivity scenario'}
  schedule=[{'secao':s,'inicio_capital':a,'fim_capital':2025} for s,a in [('S1',2024),('S2',2023),("S2'",2023)]]
  validate_schedule(report,schedule);schedule[0]['inicio_capital']=2023
  with self.assertRaisesRegex(ValueError,'Cronograma original'):validate_schedule(report,schedule)
 def test_reject_ambiguous_start(self):
  with self.assertRaises(ValueError):improvement_plan(self.dbs,self.summary,{'0':2024,'1':2023,'2':2023,'3':2024},'postergar')
 def test_unified_tabs(self):
  from workspace_ui import TAB_LABELS
  self.assertEqual(len(TAB_LABELS),11)
  self.assertEqual([x[:2] for x in TAB_LABELS],[f'{i:02}' for i in range(1,12)])

class ArvoredoRevision2Tests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  ArvoredoTests.setUpClass.__func__(cls)
  path=Path(__file__).resolve().parent.parent/'aba8_B2_SC-283_inspecao_mdb (1).zip'
  if not path.exists():raise unittest.SkipTest('Segunda inspeção contratual não distribuída.')
  with zipfile.ZipFile(path) as z:
   cls.rev={}
   for role in ('projeto','rede','padroes'):
    tables={}
    for n in z.namelist():
     if n.startswith('inspecao/'+role+'/') and n.endswith('.csv'):
      reader=csv.DictReader(io.StringIO(z.read(n).decode('utf-8-sig')),delimiter=';');name=Path(n).stem;tables[name]={'columns':reader.fieldnames,'rows':list(reader),'actual':name}
    cls.rev[role]={'tables':tables,'catalog':json.loads(z.read('inspecao/'+role+'_catalogo.json')),'sha256':REV2_HASHES[role]}
 def test_revision_recognized(self):
  self.assertEqual(check_db_identity(self.rev),'referencia_2')
  self.assertEqual(check_db_identity(self.dbs),'referencia_1')
 def test_traffic_same(self):
  for source in ('mdb','excel'):
   self.assertEqual(traffic_plan(self.rev,self.w,source),traffic_plan(self.dbs,self.w,source))
 def test_improvements_same_and_other_patterns_preserved(self):
  args=(self.summary,{'0':2024,'1':2023,'2':2023,'3':2025},'postergar')
  ops,plan=improvement_plan(self.rev,*args);self.assertEqual((ops,plan),improvement_plan(self.dbs,*args))
  old=self.rev['padroes']; subset=[o for o in ops if o['role']=='padroes'];new=apply_expected(old,subset)
  self.assertTrue(verify_database(old,new,subset))
  self.assertEqual(rows(old,'Works'),rows(new,'Works'))
  self.assertEqual([r for r in rows(old,'Improves') if r['IMPSTD_ID'] not in ('0','1','2','3')],[r for r in rows(new,'Improves') if r['IMPSTD_ID'] not in ('0','1','2','3')])
 def test_block_mixed_revisions(self):
  d=copy.deepcopy(self.rev);d['padroes']=self.dbs['padroes']
  with self.assertRaisesRegex(ValueError,'revisões diferentes'):check_db_identity(d)
 def test_block_unknown_maintenance(self):
  d=copy.deepcopy(self.rev);next(r for r in rows(d['padroes'],'Works') if r['MAINTSTDID']=='2' and r['WORK_ID']=='0')['MIN_INTVL']='2'
  with self.assertRaisesRegex(ValueError,'MDB padroes'):check_db_identity(d)
 def test_new_baseline_required(self):
  self.assertTrue(baseline_gate('referencia_2',HASHES['relatorio_original'],True,'origem'))
  self.assertTrue(baseline_gate('referencia_2','new',False,'origem'))
  self.assertTrue(baseline_gate('referencia_2','new',True,''))
  self.assertFalse(baseline_gate('referencia_2','new',True,'origem'))
  self.assertFalse(baseline_gate('referencia_1',HASHES['relatorio_original'],False,''))
