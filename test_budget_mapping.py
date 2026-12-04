"""v1.7.6: real SICOP/cache, deterministic mapping, real XLSX export and ZIP handoff."""
import unittest, copy, json, zipfile, io
from pathlib import Path
from decimal import Decimal as D
from budget_mapping import mapped_rows,allocate,MappingRequired
from core import parse_pdf,reconcile,load_project,sha,xlsx_read
from budget import prepare_budget,export_budget,get_workbook
from budget_ui import show_budget_diagnostic,show_budget_retification,csv_bytes
from traffic import load_budget_package
from expansion import budget_profile
from test_budget_ui import UI
ROOT=Path(__file__).resolve().parent.parent

def direct(p,m):
    rows,_=reconcile(p,m)
    return {'sources':{str(r['codigo']):{'method':'direct','targets':[r['celula']]} for r in rows},'zero_cells':[]}

def pack(b,a,rows):
    o=io.BytesIO()
    with zipfile.ZipFile(o,'w') as z:
        z.writestr('orcamento.xlsx',b);z.writestr('auditoria_orcamento.json',json.dumps(a));z.writestr('grupos_retificados.csv',csv_bytes(rows))
    return o.getvalue()

class MappingTests(unittest.TestCase):
    def setUp(self):
        self.p={'budget':[{'celula':'C6','grupo':'A','original':10,'fator':1.1},{'celula':'C7','grupo':'B','original':20,'fator':1.2}], 'length':1,'supervision_original':0,'supervision_factor':1,'project':'X','hashes':{'workbook':'x'}}
        self.m={'rows':[{'codigo':'1','grupo':'A','acumulado':100,'contratado':100}], 'total':100,'length':1,'sha256':'m','contract':'CT-1/2022','measurement':'1','date':'01/01/2026','final':False}
        self.cfg={'sources':{'1':{'method':'proportional','targets':['C6','C7']}},'zero_cells':[]}
    def test_rounding(self):
        self.assertEqual(allocate('0.01',{'C8':1,'C6':1,'C7':1}),{'C8':D(0),'C6':D('.01'),'C7':D(0)})
        self.assertEqual(allocate(100,{'C6':10,'C7':20}),{'C6':D('33.33'),'C7':D('66.67')})
    def test_preserve_factors(self):
        rr,s=prepare_budget(self.p,self.m,'X',conciliation=self.cfg)
        self.assertEqual([r['fator_aplicado'] for r in rr],[1.1,1.2]);self.assertAlmostEqual(s['obra_financeiro'],116.667)
    def test_manual_exact(self):
        self.cfg['sources']['1']={'method':'manual','targets':['C6','C7'],'amounts':{'C6':25,'C7':75}}
        self.assertEqual([r['acumulado'] for r in mapped_rows(self.p,self.m,self.cfg)],[25,75])
    def test_manual_wrong_total(self):
        self.cfg['sources']['1']={'method':'manual','targets':['C6','C7'],'amounts':{'C6':25,'C7':74.99}}
        with self.assertRaisesRegex(ValueError,'não fecham'):mapped_rows(self.p,self.m,self.cfg)
    def test_multiple_to_one(self):
        self.m['rows'].append({'codigo':'2','grupo':'Novo','acumulado':50,'contratado':50});self.m['total']=150
        self.cfg['sources']['2']={'method':'direct','targets':['C6']}
        self.assertEqual([r['acumulado'] for r in mapped_rows(self.p,self.m,self.cfg)],[83.33,66.67])
    def test_explicit_zero(self):
        self.cfg['sources']['1']={'method':'direct','targets':['C6']}
        with self.assertRaisesRegex(ValueError,'sem tratamento'):mapped_rows(self.p,self.m,self.cfg)
        self.cfg['zero_cells']=['C7'];self.assertEqual(mapped_rows(self.p,self.m,self.cfg)[1]['acumulado'],0)
    def test_invalid_rules(self):
        for targets,zero in [(['C6','C6'],[]),(['C6','C99'],[]),(['C6','C7'],['C7'])]:
            with self.subTest(targets=targets,zero=zero):
                c=copy.deepcopy(self.cfg);c['sources']['1']['targets']=targets;c['zero_cells']=zero
                with self.assertRaises(ValueError):mapped_rows(self.p,self.m,c)
    def test_missing_sources_or_bad_total(self):
        for c in [{'sources':{},'zero_cells':[]},{'sources':{**self.cfg['sources'],'2':self.cfg['sources']['1']},'zero_cells':[]}]:
            with self.assertRaises(ValueError):mapped_rows(self.p,self.m,c)
        self.m['total']=99
        with self.assertRaisesRegex(ValueError,'não concilia'):mapped_rows(self.p,self.m,self.cfg)
    def test_diagnostic_allows_mapping_not_export(self):
        self.assertTrue(show_budget_diagnostic(UI(),self.p,self.m,'X'))
        with self.assertRaises(MappingRequired):prepare_budget(self.p,self.m,'X')
    def test_negative_and_fractional_cent(self):
        for value in [-1,100.001,float('nan')]:
            with self.subTest(value=value):
                self.m['rows'][0]['acumulado']=value
                with self.assertRaises(ValueError):mapped_rows(self.p,self.m,self.cfg)

class RomelandiaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pdf=ROOT/'Medicao_051.pdf'; z=ROOT/'aba5_B3_SC-492_diagnostico.zip'
        if not pdf.exists() or not z.exists():raise unittest.SkipTest('Insumos privados não distribuídos.')
        cls.m=parse_pdf(pdf.read_bytes())
        with zipfile.ZipFile(z) as f:w=json.loads(f.read('planilha_valores_cache.json'))
        cls.p=budget_profile('B3_SC-492',w,cls.m,'x')
    def test_physical_not_final(self):
        self.assertTrue(self.m['obra_finalizada']);self.assertFalse(self.m['final']);self.assertEqual(self.m['execucao_fisica_pct'],100);self.assertEqual(self.m['execucao_financeira_pct'],91.51)
    def test_real_proportional_scenario(self):
        cfg=direct(self.p,self.m);cfg['sources']['2']={'method':'proportional','targets':['C7','C18','C19','C20','C21']}
        rows,s=prepare_budget(self.p,self.m,'B3_SC-492',conciliation=cfg);by={r['celula']:r for r in rows}
        self.assertEqual([by[k]['acumulado'] for k in cfg['sources']['2']['targets']],[11240019.91,189611.53,394945.71,3210744.55,2976727.01])
        self.assertEqual(sum(D(str(r['acumulado'])) for r in rows),D('44273061.34'));self.assertAlmostEqual(s['global_economico'],49914491.17186779,places=5)
    def test_ui_mapping_pending_and_resolved(self):
        from budget_ui import show_mapping
        class MappingUI(UI):
            def __init__(self,resolve):super().__init__();self.resolve=resolve
            def multiselect(self,label,options,default=None,**kw):
                if self.resolve and kw['key']=='dst_x_2':return ['C7','C18','C19','C20','C21']
                return default or []
            def selectbox(self,label,options,**kw):return 'proportional'
        self.assertIsNone(show_mapping(MappingUI(False),self.p,self.m,'B3_SC-492','x'))
        self.assertIsNotNone(show_mapping(MappingUI(True),self.p,self.m,'B3_SC-492','x'))

class ExportMappingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        z=ROOT/'BNDES 1.zip'; pdf=ROOT/'aguasdechapeco_medicao_022.pdf'
        if not z.exists() or not pdf.exists():raise unittest.SkipTest('Insumos privados não distribuídos.')
        data=z.read_bytes();cls.p=load_project(data,'SC-283');cls.original=get_workbook(data,cls.p,{});cls.m=parse_pdf(pdf.read_bytes())
    def test_real_xlsx_and_package(self):
        # Simulate aggregation of two SICOP groups on the actual SC-283 layout.
        m=copy.deepcopy(self.m);m['sha256']='fixture-aggregated';by={r['codigo']:r for r in m['rows']};by['2']['acumulado']=float(D(str(by['2']['acumulado']))+D(str(by['19']['acumulado'])));m['rows'].remove(by['19'])
        cfg=direct(self.p,m);cfg['sources']['2']={'method':'proportional','targets':['C8','C15']}
        approval=dict(escopo=True,referencia_monetaria=True,mapeamento=True,exportacao=True,conciliacao=cfg)
        b,a=export_budget(self.original,self.p,m,'SC-283',approval=approval)
        self.assertEqual(a['versao'],'1.7.6');self.assertEqual(a['status'],'ORCAMENTO_PRELIMINAR');self.assertTrue(a['conciliacao']['estimativa_rateio']);self.assertEqual(sha(self.original),a['sha_original']);self.assertEqual(xlsx_read(b)['orcamento']['C19'],m['total'])
        with zipfile.ZipFile(io.BytesIO(self.original)) as orig,zipfile.ZipFile(io.BytesIO(b)) as new:
            changed=[n for n in orig.namelist() if n.startswith('xl/worksheets/sheet') and n.endswith('.xml') and orig.read(n)!=new.read(n)]
            self.assertEqual(len(changed),1)
        self.assertEqual(load_budget_package(pack(b,a,a['grupos']),self.original,self.p,m,'SC-283')[0],b)
        a['conciliacao']['estimativa_rateio']=False
        with self.assertRaisesRegex(ValueError,'Auditoria da conciliação'):load_budget_package(pack(b,a,a['grupos']),self.original,self.p,m,'SC-283')
