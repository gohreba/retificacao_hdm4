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
 def test_bad_hash(self):
  p=copy.deepcopy(self.plan);p['sha_mdb_projeto']='x';self.assertRaises(ValueError,self.build,p=p)
 def test_bad_plan(self):
  p=copy.deepcopy(self.plan);p['alteracoes_propostas'][0]['proposto']='4';self.assertRaises(ValueError,self.build,p=p)
 def test_unauthorized_edit(self):
  ops,_=self.build();sub=[o for o in ops if o['role']=='projeto'];expected=apply_expected(self.pj,sub);expected['tables']['Project']['rows'][0]['END_YEAR']='2043';self.assertRaises(ValueError,verify_database,self.pj,expected,sub)
if __name__=='__main__':unittest.main()
