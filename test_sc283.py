"""Regression tests with private SC-283 inspection and original files (not distributed)."""
import unittest, json, csv, io, zipfile, copy
from pathlib import Path
from core import load_project, parse_pdf, sha
from budget import get_workbook
from improvements import load_integrated, prepare_plan
from traffic import prepare_traffic, SHARED_MODES
from mdb_writer import load_plan, build_operations, apply_expected, verify_database

class SC283Tests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  base=Path(__file__).parent.parent
  paths=[base/n for n in ('BNDES 1.zip','aguasdechapeco_medicao_022.pdf','aba7_SC-283_orcamento_trafego_PRELIMINAR.zip','aba8_SC-283_improvements_PRELIMINAR.zip')]
  if not all(p.exists() for p in paths):raise unittest.SkipTest('Fixtures contratuais privadas não distribuídas.')
  raw,pdf,integrated,planzip=[p.read_bytes() for p in paths];cls.plan=load_plan(planzip)
  cls.p=load_project(raw,'SC-283');cls.original=get_workbook(raw,cls.p,{});cls.m=parse_pdf(pdf)
  cls.ba,cls.ta,cls.pi=load_integrated(integrated,cls.original,cls.p,cls.m,'SC-283')
  _,cls.detail,_=prepare_traffic(cls.original,cls.p,'SC-283',cls.ta['metodo'])
  with zipfile.ZipFile(io.BytesIO(planzip)) as z,zipfile.ZipFile(io.BytesIO(raw)) as orig:
   def db(role,key,original_name):
    tables={}
    for n in z.namelist():
     if n.startswith('inspecao/'+role+'/') and n.endswith('.csv'):
      r=csv.DictReader(io.StringIO(z.read(n).decode('utf-8-sig')),delimiter=';');name=Path(n).stem;tables[name]={'columns':r.fieldnames,'rows':list(r),'actual':name}
    blob=orig.read(original_name);assert sha(blob)==cls.plan[key]
    return {'tables':tables,'catalog':json.loads(z.read('inspecao/'+role+'_catalogo.json')),'sha256':sha(blob)}
   cls.pj=db('projeto','sha_mdb_projeto',cls.p['project_mdb']);cls.net=db('rede','sha_mdb_rede',cls.p['network_mdb']);cls.std=db('padroes','sha_mdb_improvements',next(n for n in orig.namelist() if n.endswith('/Exports/ImprovStds.mdb')))
  cls.old_plan=copy.deepcopy(cls.plan)
  cfg={s['id']:{'start':2023 if s['id']=='2' else 2022,'scale':s['escala_parcelas'],'finance':s['custo_financeiro_proposto'],'economic':s['custo_economico_proposto'],'source':'Relatório original de capital por seção','cost_reason':s['criterio_custo']} for s in cls.plan['padroes']}
  chosen=[tuple(l['chave']) for s in cls.plan['padroes'] for l in s['vinculos']]
  cls.plan=prepare_plan(cls.pj,cls.std,cls.net,chosen,cfg,cls.ba,cls.pi)
 def build(self,f='preserve',d='network',plan=None):return build_operations(self.pj,self.net,self.std,plan or self.plan,self.ba,self.pi,self.detail,f,d)
 def test_real_shared2024(self):
  ops,a=self.build();self.assertEqual(a['projeto_codigo'],'SC-283');self.assertEqual(sum(o['action']=='INSERT' for o in ops),26);self.assertFalse(any(o['action']=='DELETE' for o in ops));self.assertAlmostEqual(a['extensao_rede_km'],19.9,places=5);self.assertAlmostEqual(a['custo_economico_aplicado_rede'],self.ba['resultado']['global_economico'],places=5)
  self.assertEqual({o['key']['IMPSTD_ID'] for o in ops if o['role']=='padroes'},{'2','3','4','5'})
  self.assertEqual({r['secao']:r['AADT_MDB'] for r in a['trafego'] if r['ano']==2027 and r['alternativa']=='PROJETO'},{'S1':8876,"S1'":8876,'S2':4247,'S3':4247,"S3'":4247})
  for role,db in [('projeto',self.pj),('padroes',self.std)]:
   sub=[o for o in ops if o['role']==role];after=apply_expected(db,sub);self.assertTrue(verify_database(db,after,sub))
   if role=='projeto':
    for t in ('Prj_divPeriods','Prj_sectPeriodsDiv','Prj_sectPeriodsDivVals'):
     self.assertEqual([r for r in db['tables'][t]['rows'] if r['ALTTIVE_ID']=='0'],[r for r in after['tables'][t]['rows'] if r['ALTTIVE_ID']=='0'])
    for d in after['tables']['Prj_sectPeriodsDiv']['rows']:
     vv=[r for r in after['tables']['Prj_sectPeriodsDivVals']['rows'] if all(r[k]==d[k] for k in ('ANALYSISID','ALTTIVE_ID','SEC_ID','DIVPD_ID'))];self.assertEqual(len(vv),4);self.assertAlmostEqual(sum(round(float(r['COMP']),1) for r in vv),100)
   else:
    for r in after['tables']['Improves']['rows']:
     if r['IMPSTD_ID'] in {'2','3','4','5'}:
      special=r['IMPSTD_ID']=='2';self.assertEqual(r['DURATION'],'4' if special else '5');self.assertEqual([float(r[f'COSTST_{i}']) for i in range(5)],[25,25,25,25,0] if special else [20]*5);self.assertEqual(r['FIN_COST'],'0')
  print('SC-283 shared2024:',len(ops),'operações; eco/km',a['custo_economico_unitario'],'; capital',a['custo_economico_aplicado_rede'])
 def test_cost_scenarios(self):
  _,a=self.build(d='excel');self.assertAlmostEqual(a['custo_economico_unitario'],441391.8494921817);self.assertGreater(a['diferenca_investimento_rede_orcamento'],2.8e6)
  ops,a=self.build(f='fill');self.assertEqual(sum(o['field']=='FIN_COST' for o in ops),4);self.assertAlmostEqual(sum(r['custo_financeiro_mdb_total'] for r in a['alocacao_por_secao']),self.ba['resultado']['global_financeiro'],places=5)
 def test_other_method(self):
  _,detail,_=prepare_traffic(self.original,self.p,'SC-283','shared2027');pi={**self.pi,'metodo':'shared2027'}
  cfg={s['id']:{'start':s['inicio_confirmado'],'scale':s['escala_parcelas'],'finance':s['custo_financeiro_proposto'],'economic':s['custo_economico_proposto'],'source':s['fonte_confirmacao'],'cost_reason':s['criterio_custo']} for s in self.plan['padroes']}
  chosen=[tuple(l['chave']) for s in self.plan['padroes'] for l in s['vinculos']];plan=prepare_plan(self.pj,self.std,self.net,chosen,cfg,self.ba,pi)
  ops,a=build_operations(self.pj,self.net,self.std,plan,self.ba,pi,detail,'preserve','network');self.assertFalse(any(o['action'] in ('INSERT','DELETE') for o in ops));self.assertEqual({r['ano'] for r in a['trafego']},{2027})
  sub=[o for o in ops if o['role']=='projeto'];after=apply_expected(self.pj,sub);self.assertEqual({r['START_YEAR'] for r in after['tables']['Prj_divPeriods']['rows']},{'2027'});self.assertTrue(verify_database(self.pj,after,sub))
 def test_old_plan_blocked(self):
  with self.assertRaisesRegex(ValueError,'início efetivo observado 2023'):self.build(plan=self.old_plan)
 def test_individual_schedule(self):
  ops,a=self.build();plans={r['id']:r for r in a['cronogramas_individuais']};self.assertEqual(plans['2']['inicio_efetivo'],2023);self.assertEqual(plans['2']['duracao'],4);self.assertEqual(plans['2']['parcelas_percentuais'],[25,25,25,25,0]);self.assertEqual(set(plans['3']['secoes']),{'S2','S3'});self.assertTrue(all(r['conclusao']==2026 and sum(r['parcelas_percentuais'])==100 for r in plans.values()))
  pj=apply_expected(self.pj,[o for o in ops if o['role']=='projeto']);self.assertEqual(pj['tables']['Prj_sectOptImp'],self.pj['tables']['Prj_sectOptImp'])
 def test_bad_variant(self):
  db=copy.deepcopy(self.pj);db['tables']['Project']['rows'][0]['NAME']='Restauração SC-283, Águas de Chapecó - Palmitos';p=copy.deepcopy(self.plan);p['analise_original']=db['tables']['Project']['rows'][0];self.assertRaises(ValueError,build_operations,db,self.net,self.std,p,self.ba,self.pi,self.detail,'preserve','network')
 def test_bad_plan(self):
  p=copy.deepcopy(self.plan);p['alteracoes_propostas'][0]['proposto']='2';self.assertRaises(ValueError,self.build,plan=p)
if __name__=='__main__':unittest.main()
