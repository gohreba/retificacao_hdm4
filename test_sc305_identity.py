import csv,io,json,copy,unittest,zipfile
from pathlib import Path
from catalog import CATALOG
from core import inventory
from expansion import PROFILES,checked_dbs,traffic_plan
from improvements import rows
from test_expansion import inputs,ROOT
from workspace_ui import candidates_for
from logical import check_study
CODE='B3_SC-305'

def renamed_reference():
    _,_,db=inputs(CODE)
    p=PROFILES[CODE]
    rows(db['projeto'],'Project')[0].update(NAME=p['study'],NETWORK='SC-305, S. L. Oeste - Campo Erê')
    rows(db['rede'],'ROADNET')[0]['NAME']='SC-305, S. L. Oeste - Campo Erê'
    return db

def current_inspection():
    path=ROOT/'aba8_B3_SC-350_inspecao_mdb (1).zip'
    if not path.exists():raise unittest.SkipTest('Inspeção contratual não distribuída.')
    with zipfile.ZipFile(path) as z:
        db={}
        for role in ('projeto','rede','padroes'):
            tables={}
            for name in z.namelist():
                if name.startswith('inspecao/'+role+'/') and name.endswith('.csv'):
                    r=csv.DictReader(io.StringIO(z.read(name).decode('utf-8-sig')),delimiter=';')
                    tables[Path(name).stem]={'columns':r.fieldnames,'rows':list(r)}
            db[role]={'catalog':json.loads(z.read('inspecao/'+role+'_catalogo.json')),'tables':tables}
        return db

class Sc305Tests(unittest.TestCase):
    def test_canonical_code(self):
        self.assertIn(CODE,CATALOG['BNDES 3']);self.assertNotIn('B3_SC-350',CATALOG['BNDES 3']);self.assertIn(CODE,PROFILES)
    def test_real_wrong_network(self):
        db=current_inspection()
        with self.assertRaisesRegex(ValueError,'Rede incompatível.*Abelardo Luz'):checked_dbs(CODE,db)
    def test_rename_only_coherent(self):
        db=renamed_reference();before=copy.deepcopy(db)
        checked_dbs(CODE,db);self.assertEqual(traffic_plan(CODE,db)[0],[]);self.assertEqual(db,before)
    def test_current_project_with_simulated_correct_network(self):
        db=current_inspection();db['rede']=renamed_reference()['rede'];checked_dbs(CODE,db)
    def test_other_changes_rejected(self):
        db=renamed_reference();rows(db['rede'],'TRAFFIC')[0]['AADT']='999999'
        with self.assertRaisesRegex(ValueError,'MDB rede: conteúdo diferente'):checked_dbs(CODE,db)
    def test_no_mixing_revisions(self):
        db=renamed_reference();rows(db['rede'],'ROADNET')[0]['NAME']='BNDES 2024 - SC-350, S. L. Oeste - Campo Erê'
        with self.assertRaisesRegex(ValueError,'Rede incompatível'):checked_dbs(CODE,db)
    def test_exact_names_preferred(self):
        p=PROFILES[CODE];out=io.BytesIO()
        with zipfile.ZipFile(out,'w') as z:
            for n in [p['names']['projeto'],p['names']['rede'],p['legacy_names']['projeto'],p['legacy_names']['rede'],'SC-305, Abelardo Luz - Passos Maia.mdb']:
                z.writestr('Exports/'+n,b'placeholder')
        data=out.getvalue();c=candidates_for(data,CODE,inventory(data))
        self.assertEqual(c['project'],['Exports/'+p['names']['projeto']]);self.assertEqual(c['network'],['Exports/'+p['names']['rede']])
    def test_wrong_only_no_default(self):
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w') as z:z.writestr('Exports/SC-305, Abelardo Luz - Passos Maia.mdb',b'placeholder')
        data=out.getvalue();self.assertEqual(candidates_for(data,CODE,inventory(data))['network'],[])
    def test_report_alias(self):
        p=PROFILES[CODE]
        for name in (p['study'],p['legacy_study']):check_study({'study':name},CODE)
        with self.assertRaises(ValueError):check_study({'study':'SC-305, Abelardo Luz - Passos Maia'},CODE)
