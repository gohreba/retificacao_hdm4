"""Testes sem dependências externas; dados simulados só para a lógica de mapeamento.
Para teste de leitura real: python test_improvements.py --mdb-dir /caminho/exports
"""
import unittest, json, sys
from pathlib import Path
from zipfile import ZipFile
from io import BytesIO
from improvements import *

def db(tables):
 return {'sha256':'0'*64,'catalog':list(tables),'tables':{n:{'rows':r,'columns':list(r[0]) if r else [],'actual':n} for n,r in tables.items()}}

def fixtures():
 pj=db({'Project':[{'START_YEAR':'2022','END_YEAR':'2043','NAME':'Teste'}], 'Prj_sectOptImp':[{'ANALYSISID':'1','ALTTIVE_ID':'1','SEC_ID':'1','IMPIT_ID':'1','IMP_DESC':'Obra X','EFF_YEAR':'2022'}], 'Prj_sectOptDesc':[{'ANALYSISID':'1','ALTTIVE_ID':'1','SEC_ID':'1','OPT_DESC':'PROJETO'}], 'Prj_selSections':[{'ANALYSISID':'1','SEC_ID':'1','SECTION_ID':'S1','DESC':'Seção 1'}]})
 std=db({'Improves':[{'IMPSTD_ID':'10','IMP_NAME':'Obra X','STARTYEAR':'2022','FIN_COST':'100','ECON_COST':'80','COST_UNITS':'1','DURATION':'2','COSTST_0':'0.5','COSTST_1':'0.5','COSTST_2':'0','COSTST_3':'0','COSTST_4':'0'}]})
 net=db({'SECTIONS':[{'SECT_NAME':'S1','LENGTH':'11.04'}]})
 cfg={'10':{'start':'2022','scale':1,'finance':'3000000','economic':'2400000','source':'Tela HDM-4 simulada','cost_reason':'R$/km simulado'}}
 return pj,std,net,cfg
class Tests(unittest.TestCase):
 def test_mapping_and_plan(self):
  pj,std,net,cfg=fixtures(); pr,links,s=inspect_links(pj,std,net)
  self.assertEqual(links[0]['alternativa'],'PROJETO');self.assertEqual(links[0]['padroes'],['10']);self.assertEqual(links[0]['extensao_mdb'],'11.04')
  plan=prepare_plan(pj,std,net,[links[0]['chave']],cfg,{'resultado':{}},{})
  self.assertEqual(plan['padroes'][0]['duracao_proposta'],5);self.assertEqual(sum(r['percentual'] for r in plan['padroes'][0]['parcelas_anuais']),100)
  self.assertNotIn('STARTYEAR',[x['campo'] for x in plan['alteracoes_propostas']]);self.assertNotIn('EFF_YEAR',[x['campo'] for x in plan['alteracoes_propostas']])
  with ZipFile(BytesIO(export_plan(plan,{'projeto':pj,'rede':net,'padroes':std}))) as z:self.assertIsNone(z.testzip());self.assertEqual(json.loads(z.read('auditoria_improvements.json'))['status'],'PLANO_PRELIMINAR_SEM_GRAVACAO')
 def test_base_block(self):
  pj,std,net,cfg=fixtures();pj['tables']['Prj_sectOptDesc']['rows'][0]['OPT_DESC']='BASE'
  with self.assertRaises(ValueError):prepare_plan(pj,std,net,[['1','1','1','1']],cfg,{'resultado':{}},{})
 def test_shared_block(self):
  pj,std,net,cfg=fixtures();r=pj['tables']['Prj_sectOptImp']['rows'][0];pj['tables']['Prj_sectOptImp']['rows'].append({**r,'SEC_ID':'2'})
  with self.assertRaises(ValueError):prepare_plan(pj,std,net,[['1','1','1','1']],cfg,{'resultado':{}},{})
 def test_slots(self):
  for start in range(2022,2027):
   for scale in (1,100):self.assertEqual(sum(schedule_values(start,2026,5,scale)),scale)
  with self.assertRaises(ValueError):schedule_values(2021,2026,5,1)
 def test_scale_block(self):
  pj,std,net,cfg=fixtures();cfg['10']['scale']=100
  with self.assertRaises(ValueError):prepare_plan(pj,std,net,[['1','1','1','1']],cfg,{'resultado':{}},{})
 def test_ambiguous_standard(self):
  pj,std,net,cfg=fixtures();r=std['tables']['Improves']['rows'][0];std['tables']['Improves']['rows'].append({**r,'IMPSTD_ID':'11'})
  with self.assertRaises(ValueError):prepare_plan(pj,std,net,[['1','1','1','1']],cfg,{'resultado':{}},{})
 def test_no_mutation(self):
  pj,std,net,cfg=fixtures();before=json.dumps([pj,std,net]);prepare_plan(pj,std,net,[['1','1','1','1']],cfg,{'resultado':{}},{});self.assertEqual(before,json.dumps([pj,std,net]))
if __name__=='__main__':
 if len(sys.argv)==3 and sys.argv[1]=='--mdb-dir':
  root=Path(sys.argv[2]); std=read_mdb((root/'ImprovStds.mdb').read_bytes(),STANDARD_TABLES)
  for token,netprefix in [('varia','sc-110'),('sem recape','sc-283')]:
   proj=[f for f in root.glob('*.mdb') if token in norm(f.name) and netprefix in norm(f.name)]; network=[f for f in root.glob('*.mdb') if norm(f.name).startswith(netprefix)]
   if len(proj)!=1 or len(network)!=1:raise SystemExit('Forneça apenas os arquivos originais das duas variantes e redes.')
   p=read_mdb(proj[0].read_bytes(),PROJECT_TABLES);n=read_mdb(network[0].read_bytes(),NETWORK_TABLES); pr,links,s=inspect_links(p,std,n);print(json.dumps({'project':pr,'links':links},ensure_ascii=False,indent=2))
 else:unittest.main()
