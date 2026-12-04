import unittest,copy
from itertools import product
from emissions_reports import parse_emissions_grid,length_match,show_emissions
from report_inputs import aggregate


def fixture(unit='tonnes'):
    sections={'S1':5.22,"S1'":2.88};desc={s:s+' - SC-150 - Capinzal \x96 Entr. SC-390' for s in sections}
    c=dict(study='Restauração SC-150/SC-390, Piratuba - Capinzal',dates=['01-12-2026','04-12-2026'],sensitivity='base sensitivity scenario',sections=sections,years=[2026,2027],sources={'retificado':{'agency':{'descriptions':desc}}})
    g=[['H D M - 4','','Emissions Summary'],['Study Name:',c['study']],['Run Date:',c['dates'][1]]]
    for s,a in product(sections,('BASE','PROJETO')):
        g += [['Section:',desc[s]],['Alternative:',a],['Sensitivity:','Base Sensitivity Scenario'],['Sect ID:',s],['Length:',str(sections[s])+'m'],['Year','','','Annual Emission Quantities in '+unit],['','Hydrocarbon','Carbon','Nitrous oxide','Particulates','Carbon','Sulphur dioxide','Lead'],['','HC','monoxide','NOx','Par','dioxide','SO2','Pb'],['','','CO','','','CO2'],[],[2026,2,3,4,5,100,6,7],[],[2027,2,3,4,5,200 if s=='S1' else 300,6,7],[]]
    return c,g

class EmissionTests(unittest.TestCase):
    def test_crystal_layout(self):
        c,g=fixture();d,m=parse_emissions_grid(g,c);self.assertEqual(len(d),8);self.assertEqual(m['unidade'],'t/ano');self.assertEqual(aggregate(d,c,'co2',m['unidade'],'PROJETO',[2027],'Toneladas'),500);self.assertEqual(m['blocos'][0]['coluna_co2'],6);self.assertEqual(m['blocos'][0]['coluna_ano'],1);self.assertEqual(m['blocos'][0]['tratamento_extensao'],'sufixo_m_inconsistente_valor_conciliado_em_km');self.assertEqual(g[m['blocos'][0]['registros'][0]['linha_xls']-1][5],100)
    def test_kg_conversion(self):
        c,g=fixture('kilograms');d,m=parse_emissions_grid(g,c);self.assertEqual(aggregate(d,c,'co2',m['unidade'],'PROJETO',[2027],'Toneladas'),.5)
    def test_selected_scope(self):
        c,g=fixture();d,m=parse_emissions_grid(g,c);c['sections']={'S1':5.22};self.assertEqual(aggregate(d,c,'co2',m['unidade'],'PROJETO',[2027],'Toneladas'),200)
    def test_equivalent_rejected(self):
        c,g=fixture();d,m=parse_emissions_grid(g,c)
        with self.assertRaisesRegex(ValueError,'não são intercambiáveis'):aggregate(d,c,'co2',m['unidade'],'PROJETO',[2027],'Toneladas CO2 Equivalente')
    def test_length(self):
        self.assertEqual(length_match('5.22 km',5.22),'km_conferido');self.assertEqual(length_match('5220m',5.22),'metros_convertidos_para_km')
        for text in ('5.23m','5.22','5.22 mi','-5.22m','5220km'):
            with self.subTest(text=text),self.assertRaises(ValueError):length_match(text,5.22)
    def test_wrong_length(self):
        c,g=fixture();next(r for r in g if r and r[0]=='Length:')[1]='6.22m'
        with self.assertRaisesRegex(ValueError,'Extensão divergente'):parse_emissions_grid(g,c)
    def test_wrong_metadata(self):
        for idx in (1,2):
            c,g=fixture();g[idx][1]='diferente'
            with self.subTest(idx=idx),self.assertRaises(ValueError):parse_emissions_grid(g,c)
    def test_wrong_description(self):
        c,g=fixture();next(r for r in g if r and r[0]=='Section:')[1]='Outra rodovia'
        with self.assertRaisesRegex(ValueError,'Descrição divergente'):parse_emissions_grid(g,c)
    def test_wrong_scenario(self):
        c,g=fixture();next(r for r in g if r and r[0]=='Sensitivity:')[1]='outro'
        with self.assertRaisesRegex(ValueError,'Cenário divergente'):parse_emissions_grid(g,c)
    def test_wrong_unit(self):
        c,g=fixture('grams per vehicle-km')
        with self.assertRaisesRegex(ValueError,'Unidade de massa anual'):parse_emissions_grid(g,c)
    def test_co2e_header(self):
        c,g=fixture();next(r for r in g if r and r[-1]=='CO2')[-1]='CO2e'
        with self.assertRaisesRegex(ValueError,'Coluna CO2'):parse_emissions_grid(g,c)
    def test_missing_year(self):
        c,g=fixture();g.pop(-2)
        with self.assertRaisesRegex(ValueError,'Horizonte incompleto'):parse_emissions_grid(g,c)
    def test_duplicate_year(self):
        c,g=fixture();g.append(copy.copy(g[-2]))
        with self.assertRaisesRegex(ValueError,'duplicado'):parse_emissions_grid(g,c)
    def test_missing_section(self):
        c,g=fixture();g=g[:next(i for i in reversed(range(len(g))) if g[i] and g[i][0]=='Section:')]
        with self.assertRaisesRegex(ValueError,'incompletas'):parse_emissions_grid(g,c)
    def test_negative(self):
        c,g=fixture();g[-2][5]=-1
        with self.assertRaisesRegex(ValueError,'negativa'):parse_emissions_grid(g,c)
    def test_ambiguous_column(self):
        c,g=fixture();next(r for r in g if r and r[-1]=='CO2').extend(['','','CO2'])
        with self.assertRaisesRegex(ValueError,'ambígua'):parse_emissions_grid(g,c)

class EmissionPeriodTests(unittest.TestCase):
    def test_period_definition(self):
        from emissions_reports import emission_years
        self.assertEqual(emission_years('Emissão total de gases poluentes para o período de desempenho da obra','',2027,2036),list(range(2027,2037)))
        self.assertEqual(emission_years('Emissão anual','',2027,2036),[2027])
        with self.assertRaises(ValueError):emission_years('Emissões','',2027,2036)
    def test_overlap(self):
        from emissions_reports import check_emission_overlap
        a={('S1','PROJETO',2027):12.3};b={**a,('S1','PROJETO',2028):13.0}
        self.assertEqual(check_emission_overlap(a,'t/ano',b,'t/ano'),1)
        self.assertEqual(check_emission_overlap(a,'t/ano',{k:v*1000 for k,v in b.items()},'kg/ano'),1)
        with self.assertRaises(ValueError):check_emission_overlap(a,'t/ano',{},'t/ano')
        with self.assertRaises(ValueError):check_emission_overlap(a,'t/ano',{k:99 for k in a},'t/ano')
