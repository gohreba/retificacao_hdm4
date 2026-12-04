"""Read HDM-4 tabular Pavement Condition (Bituminous Pavements) exports.
Select PROJETO and end-of-year After works; never infer a value from a graph.
"""
import io, math, re, zipfile
from core import sha, xlsx_read
from results import norm, number, year, find_value, scenario_value, description_key, SENSITIVITY
from report_inputs import read_grid, need

TITLE='Pavement Condition (Bituminous Pavements)'

def read_iri_grid(raw):
    need(len(raw)<=25_000_000,'Relatório excede 25 MB.')
    if not raw.startswith(b'PK\x03\x04'):
        return read_grid(raw)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        need(sum(i.file_size for i in z.infolist())<=100_000_000,'XLSX descompactado excede 100 MB.')
    sheets=xlsx_read(raw);need(len(sheets)==1,'Exporte uma única aba por relatório.')
    cells={}
    for addr,v in next(iter(sheets.values())).items():
        m=re.fullmatch(r'([A-Z]+)([1-9]\d*)',addr);need(m is not None,'Endereço de célula inválido.')
        col=0
        for ch in m[1]:col=col*26+ord(ch)-64
        row=int(m[2]);need(row<=200000 and col<=100,'Dimensões inesperadas.')
        cells[row-1,col-1]=v
    need(cells,'XLSX sem células numéricas ou textuais.')
    nrows=max(r for r,c in cells)+1; ncols=max(c for r,c in cells)+1
    return [[cells.get((i,j),'') for j in range(ncols)] for i in range(nrows)]

def get(r,i):return r[i] if i<len(r) else ''

def parse_iri_grid(grid,c,target=2027,allow_partial=False,sections=None):
    """Returns only target-year PROJETO observations, with row-level provenance."""
    need(c.get('sensitivity') in SENSITIVITY,'Cenário de referência ausente na aba 10.')
    need(target in c['years'],'Ano de referência ausente na aba 10.')
    starts=[i for i,r in enumerate(grid) if norm(get(r,0))=='section:']
    need(starts,'Sem blocos Section:. Exporte o relatório tabular, não o gráfico Roughness.')
    header=grid[:starts[0]]
    study=find_value(header,'Study Name:');date=find_value(header,'Run Date:')
    has_title=any(norm(v)==norm(TITLE) for r in header for v in r)
    if header and (study or date or has_title):
        need(has_title and study and date,'Cabeçalho do relatório incompleto.')
        need(norm(study)==norm(c['study']),'Study Name diferente da aba 10.')
        need(norm(date)==norm(c['dates'][1]),'Run Date diferente da execução retificada da aba 10.')
    else:
        # A Crystal Reports page exported separately may start with Section:.
        need(not any(str(v).strip() for r in header for v in r),'Cabeçalho não reconhecido; exporte Pavement Condition (Bituminous Pavements).')
    anchored=bool(study and date and has_title)
    expected_desc=c.get('sources',{}).get('retificado',{}).get('agency',{}).get('descriptions',{})
    need(expected_desc and set(expected_desc)==set(c['sections']),'Descrições das seções ausentes na aba 10; gere comparação atualizada.')
    seen=set();observations=[]
    for j,start in enumerate(starts):
        block=grid[start:starts[j+1] if j+1<len(starts) else len(grid)]
        desc=find_value(block,'Section:');alt=find_value(block,'Alternative:').upper()
        ids=[s for s,d in expected_desc.items() if description_key(desc)==description_key(d)]
        need(len(ids)==1,'Seção não reconhecida na aba 10: '+desc);sec=ids[0]
        explicit=find_value(block,'Sect ID:');need(not explicit or explicit==sec,'Sect ID divergente: '+desc)
        from sc156 import expected_pairs
        need((sec,alt) in expected_pairs(c),'Alternativa incompatível: '+alt)
        need((sec,alt) not in seen,'Bloco duplicado no mesmo arquivo: '+sec+'/'+alt);seen.add((sec,alt))
        need(scenario_value(block)==c['sensitivity'],'Cenário de sensibilidade diferente: '+sec+'/'+alt)
        length=number(find_value(block,'Length:').lower().replace('km','').strip())
        need(math.isclose(length,c['sections'][sec],abs_tol=1e-6),'Extensão diferente: '+sec)
        # Do not require complete BASE data: QL uses only PROJETO. Still validate BASE identity.
        if alt!='PROJETO' or (sections is not None and sec not in sections):continue
        need(any(norm(v)=='end of year condition' for r in block for v in r),'Condição de fim de ano não identificada: '+sec)
        candidates=[]
        for i,r in enumerate(block):
            yy=[k for k,v in enumerate(r) if norm(v)=='year']
            rough=[k for k,v in enumerate(r) if norm(v)=='roughness']
            if len(yy)==1 and len(rough)==1:
                k=rough[0];labels=[norm(get(q,k)) for q in block[i:i+5]]
                if 'iri' in labels and '(m/km)' in labels:candidates.append((i,yy[0],k))
        need(len(candidates)==1,'Cabeçalhos Year / Roughness / IRI / (m/km) ausentes ou ambíguos: '+sec)
        h,ycol,icol=candidates[0];records={};current=None
        for i,r in enumerate(block[h+1:],h+1):
            y=year(get(r,ycol));phases=[norm(v) for v in r if norm(v) in ('before works','after works')]
            if y is not None:
                need(y in c['years'],'Horizonte incompatível: '+sec+' / '+str(y))
                current=y
            if not phases:continue
            need(len(phases)==1 and current is not None,'Fase sem ano identificado: '+sec)
            phase=phases[0];key=(current,phase)
            need(key not in records,'IRI anual duplicado: '+sec+' / '+str(key))
            raw=get(r,icol)
            if allow_partial and (raw is None or str(raw).strip() in ('','-','—','N/A')):continue
            v=number(raw);need(v>=0,'IRI negativo: '+sec)
            records[key]=(v,start+i+1)
        complete=set(records)=={(y,p) for y in c['years'] for p in ('before works','after works')}
        need(complete or allow_partial,'Série PROJETO incompleta ou fases ausentes: '+sec)
        need((target,'after works') in records,'IRI PROJETO After works de '+str(target)+' ausente: '+sec)
        before,br=records.get((target,'before works'),(None,None));after,ar=records[target,'after works']
        observations.append(dict(secao=sec,extensao_km=length,ano=target,alternativa=alt,iri_antes=before,iri_depois=after,linha_antes=br,linha_depois=ar,coluna_iri=icol+1,coluna_ano=ycol+1,serie=[(y,p,records[y,p][0]) for y in c['years'] for p in ('before works','after works') if (y,p) in records],serie_completa=complete))
    need(observations,'Nenhum bloco PROJETO identificado.')
    return {'estudo':study,'data':date,'cabecalho_completo':anchored,'observacoes':observations}

def merge_iri_reports(reports,c,sections,allow_unanchored=False):
    need(sections and len(set(sections))==len(sections) and set(sections)<=set(c['sections']),'Escopo inválido.')
    by={};sources=[]
    for name,digest,r in reports:
        sources.append(dict(arquivo=name,sha256=digest,cabecalho_completo=r['cabecalho_completo'],estudo=r['estudo'],data=r['data']))
        for obs in r['observacoes']:
            sec=obs['secao'];entry=by.setdefault(sec,{'obs':obs,'sources':[],'anchored':False})
            # Duplicate pages are harmless only if the entire IRI series agrees.
            need(len(entry['obs']['serie'])==len(obs['serie']) and all(a[:2]==b[:2] and math.isclose(a[2],b[2],rel_tol=0,abs_tol=1e-6) for a,b in zip(entry['obs']['serie'],obs['serie'])),'Relatórios duplicados com IRI divergente: '+sec)
            entry['sources'].append(dict(arquivo=name,sha256=digest,linha_antes=obs['linha_antes'],linha_depois=obs['linha_depois'],coluna_iri=obs['coluna_iri'],coluna_ano=obs['coluna_ano'],cabecalho_completo=r['cabecalho_completo']))
            entry['anchored']|=r['cabecalho_completo']
    missing=[s for s in sections if s not in by];need(not missing,'Seções sem relatório PROJETO: '+', '.join(missing))
    unanchored=[s for s in sections if not by[s]['anchored']]
    need(not unanchored or allow_unanchored,'Sem Study Name / Run Date para '+', '.join(unanchored)+'. Confirme a procedência das páginas avulsas.')
    rows=[]
    for s in sections:
        e=by[s];obs={k:v for k,v in e['obs'].items() if k!='serie'}
        rows.append({**obs,'iri_x_km':obs['iri_depois']*c['sections'][s],'fontes':e['sources'],'duplicidades_identicas':len(e['sources'])-1,'metadados_conferidos':e['anchored']})
    total=sum(c['sections'][s] for s in sections);value=sum(r['iri_x_km'] for r in rows)/total
    return value,dict(tipo='IRI por seção — relatório tabular',unidade='m/km',ano=2027,alternativa='PROJETO',fase='After works (End of Year Condition)',arquivos=sources,secoes=rows,extensao_total_km=total,iri_ponderado=value,paginas_avulsas_confirmadas=unanchored if allow_unanchored else [])

def show_iri(st,c,sections,token,allow_partial=False):
    st.markdown('**IRI por seção — extração automática**')
    st.caption('HDM-4 → Deterioration / Works Effects → Pavement Condition (Bituminous Pavements). Selecione todos os XLS/XLSX; BASE e PROJETO podem estar no mesmo arquivo. Não use os relatórios Graph.')
    files=st.file_uploader('Relatórios de condição do pavimento (.xls / .xlsx)',type=['xls','xlsx'],accept_multiple_files=True,key=token+'_iri_files')
    if not files:return None
    reports=[]
    for f in files:
        try:
            raw=f.getvalue();parsed=parse_iri_grid(read_iri_grid(raw),c,allow_partial=allow_partial,sections=sections);reports.append((f.name,sha(raw),parsed))
        except Exception as e:raise ValueError(f'{f.name}: {e}') from e
    if allow_partial and any(not o['serie_completa'] for _,_,r in reports for o in r['observacoes']):st.warning('Série betuminosa parcial em obra de pavimentação: utilizada somente condição PROJETO After works de 2027; confira a transição de superfície. Nenhum IRI ausente foi estimado.')
    anchored={o['secao'] for _,_,r in reports if r['cabecalho_completo'] for o in r['observacoes']}
    covered={o['secao'] for _,_,r in reports for o in r['observacoes']}
    no_header=[s for s in sections if s in covered and s not in anchored]
    allow=False
    if no_header:
        st.warning('Páginas sem Study Name / Run Date: '+', '.join(no_header)+'. Os vínculos e cenário foram conferidos, mas a data não pode ser verificada automaticamente.')
        allow=st.checkbox('Confirmo que estas páginas avulsas pertencem à mesma execução retificada da aba 10.',key=token+'_iri_partial_'+sha('|'.join(d for _,d,_ in reports).encode()))
        if not allow:return None
    value,meta=merge_iri_reports(reports,c,sections,allow)
    st.dataframe([{k:r[k] for k in ('secao','extensao_km','iri_antes','iri_depois','duplicidades_identicas','metadados_conferidos')} for r in meta['secoes']],hide_index=True)
    st.metric('IRI ponderado — PROJETO 2027 (m/km)',f'{value:.3f}');st.caption('Condição de fim de ano, após intervenções. Duplicidades idênticas são contadas uma vez; linhas e hashes registrados na auditoria.')
    return value,meta
