import unittest, json, csv, io, zipfile, copy
from pathlib import Path
from core import load_project,parse_pdf
from budget import get_workbook
from improvements import load_integrated
from traffic import prepare_traffic
from mdb_writer import load_plan,build_operations,apply_expected,verify_database

class PilotTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  base=Path(__file__).parent.parent
  paths=[base/n for n in ('BNDES 1.zip','pomerode_medicao_047.pdf','SC-110_orcamento_trafego_PRELIMINAR.zip','SC-110_improvements_PRELIMINAR.zip')]
  if not all(p.exists() for p in paths):raise unittest.SkipTest('Fixtures contratuais privadas não distribuídas no repositório.')
  raw,pdf,integrated,planzip=[p.read_bytes() for p in paths];cls.plan=load_plan(planzip)
  cls.p=load_project(raw,'SC-110');m=parse_pdf(pdf);original=get_workbook(raw,cls.p,{})
  cls.ba,ta,cls.pi=load_integrated(integrated,original,cls.p,m,'SC-110')
  _,cls.detail,_=prepare_traffic(original,cls.p,'SC-110',ta['metodo'])
  with zipfile.ZipFile(io.BytesIO(planzip)) as z:
   def db(role,key):
    tables={}
    for n in z.namelist():
     if n.startswith('inspecao/'+role+'/') and n.endswith('.csv'):
      r=csv.DictReader(io.StringIO(z.read(n).decode('utf-8-sig')),delimiter=';');name=Path(n).stem; tables[name]={'columns':r.fieldnames,'rows':list(r),'actual':name}
    return {'tables':tables,'catalog':json.loads(z.read('inspecao/'+role+'_catalogo.json')),'sha256':cls.plan[key]}
   cls.pj=db('projeto','sha_mdb_projeto');cls.net=db('rede','sha_mdb_rede');cls.std=db('padroes','sha_mdb_improvements')
 def build(self,f='preserve',d='excel',p=None):return build_operations(self.pj,self.net,self.std,p or self.plan,self.ba,self.pi,self.detail,f,d)
 def test_pilot(self):
  ops,a=self.build();self.assertEqual(sum(o['action']=='DELETE' for o in ops),11);self.assertEqual(sum(o['role']=='padroes' for o in ops),14);self.assertEqual(a['custo_financeiro_unitario_mdb'],0);self.assertEqual({r['secao']:r['AADT_MDB'] for r in a['trafego']},{'S1':5784,'S2':6062});print('Operações:',len(ops),'| tráfego:',a['trafego'])
  for role,db in [('projeto',self.pj),('padroes',self.std)]:
   sub=[o for o in ops if o['role']==role];expected=apply_expected(db,sub);self.assertTrue(verify_database(db,expected,sub))
 def test_fill_and_network(self):
  ops,a=self.build('fill','network');self.assertEqual(sum(o['field']=='FIN_COST' for o in ops),2);self.assertAlmostEqual(a['custo_economico_aplicado_rede'],self.ba['resultado']['global_economico'],places=5)
 def test_shared_modes(self):
  from traffic import SHARED_MODES,export_traffic,load_budget_package
  from improvements import prepare_plan
  root=Path(__file__).parent.parent
  raw=(root/'BNDES 1.zip').read_bytes();m=parse_pdf((root/'pomerode_medicao_047.pdf').read_bytes());original=get_workbook(raw,self.p,{})
  b,ba,_=load_budget_package((root/'SC-110_orcamento_PRELIMINAR.zip').read_bytes(),original,self.p,m,'SC-110')
  for mode in SHARED_MODES:
   with self.subTest(mode=mode):
    book,ta,detail,series=export_traffic(original,b,ba,self.p,'SC-110',mode,dict(metodo=True,premissas=True,exportacao=True))
    pi={**self.pi,'metodo':mode,'sha_planilha':ta['sha_exportado']}
    cfg={s['id']:{'start':s['inicio_confirmado'],'scale':s['escala_parcelas'],'finance':s['custo_financeiro_proposto'],'economic':s['custo_economico_proposto'],'source':s['fonte_confirmacao'],'cost_reason':s['criterio_custo']} for s in self.plan['padroes']}
    chosen=[tuple(l['chave']) for s in self.plan['padroes'] for l in s['vinculos']]
    plan=prepare_plan(self.pj,self.std,self.net,chosen,cfg,ba,pi)
    ops,a=build_operations(self.pj,self.net,self.std,plan,ba,pi,detail,'preserve','excel')
    self.assertFalse(any(o['action']=='DELETE' for o in ops));self.assertEqual(sum(o['action']=='INSERT' for o in ops),11 if mode=='shared2024' else 0)
    for role,db in [('projeto',self.pj),('padroes',self.std)]:
     sub=[o for o in ops if o['role']==role];after=apply_expected(db,sub);self.assertTrue(verify_database(db,after,sub))
     if role=='projeto':
      periods=after['tables']['Prj_divPeriods']['rows'];self.assertEqual(sorted((r['ALTTIVE_ID'],r['START_YEAR']) for r in periods),[('0','2024'),('1','2024'),('1','2027')] if mode=='shared2024' else [('0','2027'),('1','2027')])
      for d in after['tables']['Prj_sectPeriodsDiv']['rows']:
       vv=[r for r in after['tables']['Prj_sectPeriodsDivVals']['rows'] if all(r[k]==d[k] for k in ('ANALYSISID','ALTTIVE_ID','SEC_ID','DIVPD_ID'))];self.assertEqual(len(vv),4);self.assertAlmostEqual(sum(round(float(r['COMP']),1) for r in vv),100)
    for r in series:
     if r['ano']<=2026:self.assertAlmostEqual(r['vmd_base'],r['vmd_projeto'])
    self.assertEqual({r['secao']:r['AADT_MDB'] for r in a['trafego'] if r['ano']==2027 and r['alternativa']=='PROJETO'},{'S1':5784,'S2':6062})
    print(mode,'operacoes',len(ops))
 def test_bad_hash(self):
  p=copy.deepcopy(self.plan);p['sha_mdb_projeto']='x';self.assertRaises(ValueError,self.build,p=p)
 def test_bad_plan(self):
  p=copy.deepcopy(self.plan);p['alteracoes_propostas'][0]['proposto']='4';self.assertRaises(ValueError,self.build,p=p)
 def test_unauthorized_edit(self):
  ops,_=self.build();sub=[o for o in ops if o['role']=='projeto'];expected=apply_expected(self.pj,sub);expected['tables']['Project']['rows'][0]['END_YEAR']='2043';self.assertRaises(ValueError,verify_database,self.pj,expected,sub)
if __name__=='__main__':unittest.main()
