"""SC-156 regression: exact topology and optional real inspection inputs (not distributed)."""
import copy,csv,io,json,unittest,zipfile
from pathlib import Path
from itertools import product
from sc156 import EXISTING,NEW,LENGTHS,TARGETS,STUDY,pairs,validate_extra,verify_opening,validate_retified_capital
from expansion import traffic_plan,improvement_plan,check_schedule
from mdb_writer import apply_expected,verify_database
from improvements import rows
from logical168 import default_scope
from logical170 import current_rows
ROOT=Path(__file__).parent.parent

def fixture():
 p=ROOT/'aba8_B2_SC-156_novas_secoes.zip'
 if not p.exists():raise unittest.SkipTest('Inspeção contratual não distribuída.')
 db={}
 with zipfile.ZipFile(p) as z:
  for role in ('projeto','rede','padroes','projeto_complementar'):
   d={'catalog':json.loads(z.read('inspecao/'+role+'_catalogo.json')),'tables':{}}
   for n in z.namelist():
    if n.startswith('inspecao/'+role+'/') and n.endswith('.csv'):
     a=csv.DictReader(io.StringIO(z.read(n).decode('utf-8-sig')),delimiter=';');d['tables'][Path(n).stem]={'columns':a.fieldnames,'rows':list(a)}
   db[role]=d
 return db

def schedule():return [dict(secao=s,inicio_capital=2023,anos_capital=[2023,2024,2025]) for s in TARGETS]
class SC156(unittest.TestCase):
 def test_topology(self):
  self.assertEqual(len(pairs(STUDY,LENGTHS)),22);self.assertEqual(len(pairs(STUDY,LENGTHS,'comparison')),12)
  self.assertEqual(len(pairs('Outro estudo',LENGTHS)),24);self.assertNotIn(("S2'",'BASE'),pairs(STUDY,LENGTHS))
  with self.assertRaises(ValueError):pairs(STUDY,EXISTING)
  with self.assertRaises(ValueError):pairs(STUDY,{**LENGTHS,"S2'":5})
  self.assertEqual(default_scope('B2_SC-156',LENGTHS),list(TARGETS))
  self.assertAlmostEqual(sum(LENGTHS[s] for s in TARGETS),21.11)
 def test_links(self):
  db=fixture();self.assertEqual([(s,n['NEWSECT_ID']) for s,n,l in validate_extra(db)],[("S2'",'1'),("S2''",'2')])
  db['projeto_complementar']['tables']['Prj_newSectOpt']['rows'][0]['NEWSECTION']='Outra'
  with self.assertRaises(ValueError):validate_extra(db)
 def test_traffic_preserves_base_and_new_traffic(self):
  db=fixture();ops,detail,series=traffic_plan('B2_SC-156',db,True);p=db['projeto'];new=apply_expected(p,ops)
  self.assertTrue(verify_database(p,new,ops));self.assertEqual(len(ops),101);self.assertEqual(series,[])
  for t in ('Prj_divPeriods','Prj_sectPeriodsDiv','Prj_sectPeriodsDivVals'):
   oldb=[r for r in rows(p,t) if r['ALTTIVE_ID']=='0'];newb=[r for r in rows(new,t) if r['ALTTIVE_ID']=='0'];self.assertEqual(oldb,newb)
   def without_alt(r):return {k:v for k,v in r.items() if k not in ('ALTTIVE_ID','DESC')}
   self.assertEqual([without_alt(r) for r in oldb],[without_alt(r) for r in rows(new,t) if r['ALTTIVE_ID']=='1' and r['DIVPD_ID']=='0'])
  self.assertEqual([r['START_YEAR'] for r in rows(new,'Prj_divPeriods') if r['ALTTIVE_ID']=='1'],['2026','2027'])
  self.assertTrue(all(o['key']['ALTTIVE_ID']=='1' for o in ops))
  with self.assertRaises(ValueError):traffic_plan('B2_SC-156',db,False)
 def test_integrated_investment(self):
  db=fixture();tot={'global_financeiro':100000000,'global_economico':80000000}
  with self.assertRaises(ValueError):improvement_plan('B2_SC-156',db,tot,schedule(),'postergar')
  with self.assertRaises(ValueError):improvement_plan('B2_SC-156',db,tot,schedule(),'preservar',True)
  ops,plan=improvement_plan('B2_SC-156',db,tot,schedule(),'postergar',True)
  self.assertEqual(len(plan),5);self.assertAlmostEqual(sum(r['economico_total'] for r in plan),80000000,places=5)
  self.assertAlmostEqual(sum(r['financeiro_km']*r['extensao_km'] for r in plan),100000000,places=5)
  for role in ('projeto','padroes'):
   sub=[o for o in ops if o['role']==role];self.assertTrue(verify_database(db[role],apply_expected(db[role],sub),sub))
  std=apply_expected(db['padroes'],[o for o in ops if o['role']=='padroes']);self.assertEqual(rows(std,'NewSectionTraffic'),rows(db['padroes'],'NewSectionTraffic'))
  self.assertEqual(rows(std,'NewSectionDetails'),rows(db['padroes'],'NewSectionDetails'))
  for r in rows(std,'NewSectionDef'):self.assertEqual(float(r['DURATION']),4);self.assertEqual([float(r[f'YEAR{i}COST']) for i in range(1,6)],[25,25,25,25,0])
  self.assertEqual({o['key']['SEC_ID'] for o in ops if o['table']=='Prj_sectOptMaint'},{'7','8','9'})
 def test_opening(self):
  t={(s,k,y):{'PROJETO':0 if y==2026 else 100} for s,k,y in product(NEW,('VL','ON','VC1','VC2'),(2026,2027))}
  self.assertTrue(verify_opening(t));t[("S2'",'VL',2026)]['PROJETO']=100
  with self.assertRaises(ValueError):verify_opening(t)
 def test_capital_guard(self):
  c={'annual':[dict(versao='retificado',secao=s,ano=y,capital_projeto=100000) for s,y in product(TARGETS,range(2023,2027))]}
  self.assertTrue(validate_retified_capital(c));c['annual'][0]['capital_projeto']=200000
  with self.assertRaises(ValueError):validate_retified_capital(c)
 def test_2026_denominator(self):
  c={'study':STUDY,'sections':LENGTHS};t={(s,k,2026):{'PROJETO':0 if s in NEW else 250} for s,k in product(TARGETS,('VL','ON','VC1','VC2'))}
  rr=current_rows(c,t,'teste',TARGETS);self.assertAlmostEqual(rr[0]['valor'],365000);self.assertAlmostEqual(rr[1]['valor'],50)
 def test_writer_restricts_new_sections(self):
  s=(Path(__file__).parent/'MdbWriter.java').read_text();self.assertIn('"NewSectionDef",Set.of("NEWSECT_ID")',s);self.assertIn('!Set.of("1","2").contains(key.get("NEWSECT_ID"))',s)
