"""Strict annual CO2 mass parser for the HDM-4 Emissions Summary table.
The known Crystal export labels section lengths with m instead of km; a
reference match is mandatory and all such reconciliations are audited.
"""
import math,re
from itertools import product
from sc156 import expected_pairs
from results import norm, number, year, find_value, scenario_value, description_key, SENSITIVITY
from core import sha

TITLES={'emissions summary','annual emissions summary'}
MASS_HEADERS={'annual emission quantities in tonnes':'t/ano',
              'annual emission quantities in kilograms':'kg/ano'}

def need(ok,msg):
    if not ok:raise ValueError(msg)

def label(v):return ' '.join(norm(v).split()).replace('₂','2')
def get(r,i):return r[i] if i<len(r) else ''

def length_match(raw,expected):
    m=re.fullmatch(r'\s*(\d+(?:[.,]\d+)?)\s*(km|m)\s*',raw,re.I)
    need(m is not None,'Length sem unidade reconhecida: '+raw)
    n=number(m[1]);unit=m[2].lower()
    eq=lambda x:math.isclose(x,expected,rel_tol=0,abs_tol=1e-6)
    need(n>0 and expected>0,'Extensão inválida.')
    if unit=='km':
        need(eq(n),'Extensão divergente: '+raw+'; referência '+str(expected)+' km.')
        return 'km_conferido'
    if eq(n/1000):return 'metros_convertidos_para_km'
    if eq(n):return 'sufixo_m_inconsistente_valor_conciliado_em_km'
    raise ValueError('Extensão divergente: '+raw+'; referência '+str(expected)+' km.')

def parse_emissions_grid(grid,c):
    need(c.get('sensitivity') in SENSITIVITY,'Cenário de referência ausente ou incompatível na aba 10.')
    starts=[i for i,r in enumerate(grid) if label(get(r,0))=='section:']
    need(starts,'Sem blocos Section:. Exporte Emissions Summary em XLS.')
    header=grid[:starts[0]]
    need(any(label(v) in TITLES for r in header for v in r),'Título Emissions Summary ausente ou incompatível.')
    study=find_value(header,'Study Name:');date=find_value(header,'Run Date:')
    need(study and norm(study)==norm(c['study']),'Study Name diferente da aba 10.')
    need(date and norm(date)==norm(c['dates'][1]),'Run Date diferente da execução retificada da aba 10.')
    desc=c.get('descriptions') or c.get('sources',{}).get('retificado',{}).get('agency',{}).get('descriptions',{})
    need(desc and set(desc)==set(c['sections']),'Descrições das seções ausentes na referência; gere comparação atualizada.')
    data={};seen=set();audit=[];units=set()
    for j,start in enumerate(starts):
        b=grid[start:starts[j+1] if j+1<len(starts) else len(grid)]
        sec=find_value(b,'Sect ID:');alt=find_value(b,'Alternative:').upper();name=find_value(b,'Section:')
        tag=sec+'/'+alt
        need(sec in desc and alt in ('BASE','PROJETO'),'Seção/alternativa incompatível: '+tag)
        need(description_key(name)==description_key(desc[sec]),'Descrição divergente: '+tag)
        need((sec,alt) not in seen,'Bloco duplicado: '+tag);seen.add((sec,alt))
        need(scenario_value(b)==c['sensitivity'],'Cenário divergente: '+tag)
        rawlength=find_value(b,'Length:');mode=length_match(rawlength,c['sections'][sec])
        # A single Year row and an explicit annual mass header are required.
        heads=[(i,k) for i,r in enumerate(b) for k,v in enumerate(r) if label(v)=='year']
        need(len(heads)==1,'Cabeçalho Year ausente ou ambíguo: '+tag)
        hi,ycol=heads[0]
        first=next((i for i in range(hi+1,len(b)) if year(get(b[i],ycol)) is not None),len(b))
        need(first<len(b),'Sem dados anuais: '+tag)
        h=b[hi:first]
        mass={MASS_HEADERS[label(v)] for r in h for v in r if label(v) in MASS_HEADERS}
        need(len(mass)==1,'Unidade de massa anual ausente ou ambígua: '+tag+'; não use taxas ou totais acumulados.')
        unit=next(iter(mass));units.add(unit);need(len(units)==1,'Unidades misturadas no relatório.')
        # Multi-line Crystal header: Carbon / dioxide / CO2 in a single column.
        cols=[]
        for k in range(max(map(len,h))):
            parts=[label(get(r,k)) for r in h if label(get(r,k)) and label(get(r,k)) not in MASS_HEADERS]
            joined=' '.join(parts)
            if joined in ('co2','carbon dioxide','carbon dioxide co2','carbon dioxide (co2)'):
                cols.append(k)
        need(len(cols)==1 and cols[0]!=ycol,'Coluna CO2 ausente ou ambígua: '+tag+'; CO2e não é CO2.')
        col=cols[0];annual={};rows=[]
        for i,r in enumerate(b[first:],first):
            y=year(get(r,ycol))
            if y is None:continue
            need(y in c['years'] and y not in annual,'Ano incompatível ou duplicado: '+tag+' / '+str(y))
            v=number(get(r,col));need(v>=0,'Emissão negativa: '+tag+' / '+str(y))
            annual[y]=v;data[sec,alt,y]=v;rows.append(dict(ano=y,valor=v,linha_xls=start+i+1))
        need(set(annual)==set(c['years']),'Horizonte incompleto: '+tag)
        audit.append(dict(secao=sec,alternativa=alt,extensao_relatorio=rawlength,extensao_referencia_km=c['sections'][sec],tratamento_extensao=mode,coluna_ano=ycol+1,coluna_co2=col+1,unidade=unit,registros=rows))
    need(seen==expected_pairs(c),'Seções/alternativas incompletas no relatório de emissões.')
    return data,dict(tipo='co2',unidade=next(iter(units)),estudo=study,data=date,cenario=c['sensitivity'],metodo='Emissions Summary: massa anual de CO2 por seção; cabeçalhos multilinha',registros=len(data),blocos=audit)

def show_emissions(st,grid,c,f,raw):
    data,meta=parse_emissions_grid(grid,c)
    meta.update(arquivo=f.name,sha256=sha(raw))
    corrected=[r for r in meta['blocos'] if r['tratamento_extensao'].startswith('sufixo_m')]
    if corrected:
        st.warning(f'{len(corrected)} blocos com sufixo de extensão m inconsistente: valores coincidem numericamente com os km da aba 10. Conciliação registrada; o XLS não foi modificado.')
    st.success(f"{len(data)} registros de CO₂ reconhecidos automaticamente ({meta['unidade']}); estudo, data, cenário, extensões e cobertura conferidos.")
    st.dataframe([{'secao':s,'alternativa':a,'ano':y,'CO2':v,'unidade':meta['unidade']} for (s,a,y),v in data.items() if y==2027],hide_index=True)
    with st.expander('Diagnóstico de colunas, unidades e extensões do CO₂',expanded=False):
        st.dataframe([{k:v for k,v in r.items() if k!='registros'} for r in meta['blocos']],hide_index=True)
    return data,meta


def emission_years(formula,description,start,end):
    """Use the existing institutional definition; never substitute annual for cumulative."""
    text=label(str(formula)+' '+str(description))
    if 'periodo de desempenho' in text or ('periodo de analise' in text and 'apos a conclusao' in text):
        return list(range(start,end+1))
    need('anual' in text or 'por ano' in text,'Período do indicador CO2 não reconhecido no Quadro Lógico; confira a definição institucional.')
    return [start]

def check_emission_overlap(old,oldunit,new,newunit):
    """Compare all original annual section/alternative values in tonnes."""
    need(oldunit in ('kg/ano','t/ano') and newunit in ('kg/ano','t/ano'),'Unidades CO2 incompatíveis.')
    f1=.001 if oldunit=='kg/ano' else 1.;f2=.001 if newunit=='kg/ano' else 1.
    need(set(old)<=set(new),'Emissões complementares não cobrem todo o período comum.')
    diffs=[(k,old[k]*f1,new[k]*f2) for k in old if not math.isclose(old[k]*f1,new[k]*f2,rel_tol=0,abs_tol=.005)]
    need(not diffs,f'Emissões complementares divergem no período comum: {len(diffs)} registros; primeiro {diffs[0] if diffs else ""}.')
    return len(old)
