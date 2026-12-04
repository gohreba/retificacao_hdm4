import unittest,glob,math
from pathlib import Path
from core import xlsx_read,norm,sha
from logical import PROFILES,safe_zip,sheet_xml,Q
from logical170 import export_integrated,map_cells
from fiscal import *

class FiscalTests(unittest.TestCase):
    def model(self,code='B2_SC-150_SC-390'):
        suffix='BNDES 2*' if code.startswith('B2') else 'BNDES 3*' if code.startswith('B3') else 'BNDES1.xlsx'
        p=next(Path('/mnt/data').glob('Quadros*'+suffix),None)
        if not p:self.skipTest('Modelo privado ausente')
        raw=p.read_bytes();d=xlsx_read(raw)[PROFILES[code][0]];return raw,d,inspect_model(d)
    def test_capinzal_actual(self):
        _,_,m=self.model();r=historic_result(m);self.assertAlmostEqual(r['iss_adicional_brl'],2898746.19,places=2);self.assertAlmostEqual(r['variacao_pct'],14.85716795,places=6);self.assertEqual(m['historico_data'],'30/09/2026');self.assertEqual(len(m['rateios_auxiliares']),2)
    def test_all_profiles(self):
        for code in PROFILES:
            with self.subTest(code=code):
                _,_,m=self.model(code)
                if code.startswith(('B2','B3')):
                    self.assertIsNotNone(m);self.assertGreater(m['base_brl'],0);self.assertTrue(m['municipios']);self.assertTrue(m['contratos']);self.assertAlmostEqual(sum(x['participacao_pct'] for x in m['municipios']),100,places=5)
                else:self.assertIsNone(m)
    def test_old_date_not_relabelled(self):
        _,_,m=self.model('B3_SC-305');self.assertEqual(m['historico_data'],'31/12/2025');self.assertRaises(ValueError,historic_result,m)
    def test_b3_rates(self):
        _,_,m=self.model('B3_SC-305');self.assertEqual(m['municipios'][0]['aliquota_obra_pct'],2);self.assertEqual(m['municipios'][0]['aliquota_supervisao_pct'],5)
    def test_capinzal_allocation(self):
        _,_,m=self.model();c=[{'contrato':x['contrato'],'tipo':t,'base_total_brl':x['valor_referencia']} for x,t in zip(m['contratos'],['Obra','Supervisão'])];rows=allocate_contracts(c,m['municipios']);r=calculate(m['base_brl'],rows,'estimado',2027);self.assertAlmostEqual(r['iss_adicional_brl'],2898746.19,places=2);self.assertEqual(len(rows),4)
    def test_rateio_cents(self):
        c=[{'contrato':'X','tipo':'Obra','base_total_brl':1.01}];m=[{'municipio':'A','participacao_pct':33.333333,'aliquota_obra_pct':3},{'municipio':'B','participacao_pct':33.333333,'aliquota_obra_pct':3},{'municipio':'C','participacao_pct':33.333334,'aliquota_obra_pct':3}];r=allocate_contracts(c,m);self.assertAlmostEqual(sum(x['base_tributavel'] for x in r),1.01)
    def test_rateio_bad(self):
        self.assertRaises(ValueError,allocate_contracts,[{'contrato':'X','tipo':'Obra','base_total_brl':10}],[{'municipio':'A','participacao_pct':90}])
    def test_distinct_rates(self):
        m=[{'municipio':'A','participacao_pct':100,'aliquota_obra_pct':2,'aliquota_supervisao_pct':5}];c=[{'contrato':'X','tipo':'Obra','base_total_brl':1000},{'contrato':'Y','tipo':'Supervisão','base_total_brl':1000}];r=calculate(1000,allocate_contracts(c,m),'estimado',2026);self.assertEqual(r['iss_adicional_brl'],70);self.assertEqual(r['variacao_pct'],7)
    def test_documental(self):
        r=calculate(1000,[{'municipio':'A','contrato':'X','iss_brl':50}], 'recolhido',2026);self.assertEqual(r['arrecadacao_brl'],1050);self.assertEqual(r['variacao_pct'],5)
    def test_reject_invalid(self):
        good={'municipio':'A','contrato':'CT-001/2022','base_tributavel':1000,'aliquota_pct':3}
        for bad in ({'base_tributavel':None},{'base_tributavel':-1},{'base_tributavel':float('nan')},{'aliquota_pct':.03},{'aliquota_pct':6},{'municipio':''},{'contrato':'nan'}):
            with self.subTest(bad=bad):self.assertRaises(ValueError,calculate,1000,[{**good,**bad}],'estimado',2027)
        self.assertRaises(ValueError,calculate,0,[good],'estimado',2027)
        self.assertRaises(ValueError,calculate,1000,[good,good],'estimado',2027)
    def test_csv(self):
        r=b'municipio;ano;iss_base_brl;fonte\nA;2023;100,50;FINBRA\nA;2024;200;FINBRA\n';self.assertEqual(baseline_csv(r)[0],300.5);self.assertRaises(ValueError,baseline_csv,r+b'A;2024;4;FINBRA\n')
    def test_measurement_hint(self):
        _,_,m=self.model();hint=measurement_hint({'contract':'CT-00044/2022','total':1},m['contratos']);self.assertEqual(hint['total'],1);self.assertIsNone(measurement_hint({'contract':'CT-00045/2022'},m['contratos']))
    def test_export_all_7(self):
        for code in PROFILES:
            if not code.startswith(('B2','B3')):continue
            with self.subTest(code=code):
                raw,d,m=self.model(code);r=calculate(m['base_brl'],[{'municipio':'Teste','contrato':'X','iss_brl':10000}], 'previsto',2027);now=indicator_rows(None,2026,'','Falta documento');rows=indicator_rows(r,2027,'Teste');result=export_integrated(raw,code,rows,now);a=xlsx_read(result)[PROFILES[code][0]];n,p=locate_iss(a)
                self.assertEqual(a['I'+str(n)],'Pendente');self.assertEqual(a['I'+str(p)],'Pendente');self.assertAlmostEqual(a['J'+str(n)],r['arrecadacao_brl']/1000);self.assertAlmostEqual(a['J'+str(p)],r['variacao_pct']/100);self.assertEqual(a['F'+str(n)],d['F'+str(m['linhas'][0])]);self.assertEqual(a['H'+str(n)],d['H'+str(m['linhas'][0])]);self.assertEqual(a['G'+str(p)],d['G'+str(m['linhas'][1])]);
                with safe_zip(result) as z:
                    from lxml import etree as E
                    _,_,rt=sheet_xml(z,PROFILES[code][0]);cell=map_cells(rt)['J'+str(p)];styles=E.fromstring(z.read('xl/styles.xml'));fmt=styles.find(Q('cellXfs'))[int(cell.get('s'))].get('numFmtId');self.assertTrue(any(x.get('numFmtId')==fmt and '%' in x.get('formatCode') for x in styles.find(Q('numFmts'))))
    def test_export_capinzal_existing(self):
        path=Path('/mnt/data/aba11_BNDES2_Quadros_Logicos_capinzal.xlsx')
        if not path.exists():self.skipTest('Modelo privado ausente')
        raw=path.read_bytes();code='B2_SC-150_SC-390';d=xlsx_read(raw)[PROFILES[code][0]];m=inspect_model(d);r=historic_result(m);out=export_integrated(raw,code,indicator_rows(None,2027,'','Sem confirmação'),indicator_rows(r,2026,'Histórico'));new=xlsx_read(out)[PROFILES[code][0]];n,p=locate_iss(new);self.assertAlmostEqual(new['I'+str(n)],22409.50489,places=5);self.assertAlmostEqual(new['I'+str(p)],.1485716795,places=9);self.assertEqual(new['J'+str(n)],'Pendente')
    def test_co2_pending_export(self):
        raw,d,m=self.model();code='B2_SC-150_SC-390';row=dict(indicador='co2',descricao='CO2',unidade='Toneladas',valor=None,status='PENDENTE',metodo='Soma',fonte='',pendencia='Falta horizonte');out=export_integrated(raw,code,[row]);data=xlsx_read(out);a=data[PROFILES[code][0]];n=next(int(k[1:]) for k,v in a.items() if re.fullmatch(r'C\d+',k) and norm(v).startswith('emissao de co2'));self.assertEqual(a['J'+str(n)],'Pendente');self.assertIn('Falta horizonte',data['memoria de calculo'].values())
