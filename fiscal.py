"""ISS do Quadro Lógico: cálculo fiscal estimativo ou valores documentais.
Não utiliza custos econômicos HDM, não projeta manutenção, não apura tributo legal.
"""
import re,math,datetime,csv,io
from decimal import Decimal,ROUND_HALF_UP
from core import norm,sha
from logical import require

def number(v,label):
    require(v is not None and not isinstance(v,bool),label+' ausente.')
    try: x=float(v)
    except (ValueError,TypeError): raise ValueError(label+' inválido.')
    require(math.isfinite(x) and x>=0,label+' inválido.');return x

def optional(v):
    try:return number(v,'valor')
    except ValueError:return None

def cents(v):return float(Decimal(str(v)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))

def locate_iss(d):
    rows=[int(k[1:]) for k,v in d.items() if re.fullmatch(r'C\d+',k) and norm(v).startswith('arrecadacao iss')]
    if not rows:return None
    require(len(rows)==1,'Mais de uma linha de arrecadação ISS.')
    n=rows[0];u=norm(d.get('D'+str(n),'')).replace(' ','')
    require(u in ('r$x1.000,00','r$x1.000','r$x1000','r$mil') and norm(d.get('D'+str(n+1),''))=='%','Unidades ISS incompatíveis com R$ mil e %.')
    return n,n+1

def inspect_model(d):
    loc=locate_iss(d)
    if loc is None:return None
    n,p=loc;base=optional(d.get('F'+str(n)));base=base*1000 if base is not None else None
    hist=optional(d.get('H'+str(n)));pct=optional(d.get('H'+str(p)));increment=hist*1000-base if hist is not None and base is not None else None
    text=' '.join(str(v) for k,v in d.items() if re.fullmatch(r'[I-Z]+'+str(n),k) and isinstance(v,str))
    mt=re.search(r'\bATUAL\s*:.*?(\d{2}/\d{2}/\d{4})',text,re.I|re.S);cutoff=mt.group(1) if mt else None
    warnings=[];municipal=[];contracts=[];aux=[]
    # BNDES 2: group of contract values and municipality allocation on the same rows.
    for k,v in d.items():
        if re.fullmatch(r'A\d+',k) and re.fullmatch(r'CT-\d+/\d{4}',str(v).strip(),re.I):
            r=int(k[1:]);amount=optional(d.get('B'+str(r)))
            if amount is not None:contracts.append({'contrato':str(v),'valor_referencia':amount,'celula':'B'+str(r)})
        if not re.fullmatch(r'C\d+',k):continue
        r=int(k[1:]);rate=optional(d.get('D'+str(r)));match=re.fullmatch(r'(.+?)\s*\((\d+(?:[.,]\d+)?)%\)',str(v).strip())
        if match and rate is not None and rate<=1:
            municipal.append({'municipio':match[1].strip(),'participacao_pct':float(match[2].replace(',','.')),'aliquota_obra_pct':rate*100,'aliquota_supervisao_pct':rate*100,'celulas':f'C{r}:D{r}','nota':'Alíquota única do modelo; confirmar por serviço.'})
        # BNDES 3: municipality, share, ISS, separate rates; SC-120 share in G.
        if norm(v)=='iss' and isinstance(d.get('A'+str(r)),str):
            share=optional(d.get('B'+str(r)));share=share if share is not None else optional(d.get('G'+str(r)))
            a=optional(d.get('D'+str(r)));b=optional(d.get('E'+str(r)))
            if share is not None and a is not None and b is not None and share<=1 and max(a,b)<=1:
                municipal.append({'municipio':str(d['A'+str(r)]).strip(),'participacao_pct':share*100,'aliquota_obra_pct':a*100,'aliquota_supervisao_pct':b*100,'celulas':f'A{r}:G{r}','nota':'Participação e alíquotas históricas; confirmar.'})
    # BNDES 3: explicit contract identifiers in the ISS-by-contract header.
    seen={norm(r['contrato']) for r in contracts}
    for k,v in d.items():
        if re.fullmatch(r'[B-Z]+\d+',k) and re.fullmatch(r'CT-\d+/\d{4}',str(v).strip(),re.I) and norm(v) not in seen:
            row=int(re.search(r'\d+$',k).group())
            if any(norm(d.get(c+str(row-1),''))=='iss por contrato' for c in 'ABCDEFGH'):
                contracts.append({'contrato':str(v),'valor_referencia':None,'celula':k});seen.add(norm(v))
    # Historic auxiliary allocations are diagnostic, never auto reconciled.
    for k,v in d.items():
        if re.fullmatch(r'A\d+',k) and isinstance(v,str) and 'corresponde a' in norm(v) and 'arrecadacao' in norm(v):aux.append({'celula':k,'texto':v})
    if aux:warnings.append('Há rateios históricos nas tabelas auxiliares; confira sua correspondência com o rateio mais recente.')
    if municipal and abs(sum(r['participacao_pct'] for r in municipal)-100)>.001:warnings.append('Participações auxiliares não fecham 100%; não utilizar sem correção.')
    if increment is not None and (increment<0 or not base or pct is None or abs(increment/base-pct)>0.0001):
        warnings.append('Valor e percentual históricos não conciliam; reprodução desabilitada.');increment=None
    if cutoff is None:warnings.append('Data de referência ATUAL não identificada no modelo.')
    return {'linhas':loc,'base_brl':base,'base_celula':'F'+str(n),'historico_total_brl':hist*1000 if hist is not None else None,'historico_iss_brl':increment,'historico_data':cutoff,'municipios':municipal,'contratos':contracts,'rateios_auxiliares':aux,'alertas':warnings}

def calculate(base,rows,mode,year):
    """One row per municipality/contract. Monetary bases already taxable, not gross.
    For direct mode, all rows must provide documented actual ISS or final forecast as labelled.
    Separate modes by year; missing values never default to zero."""
    base=number(base,'Arrecadação BASE');require(base>0,'Arrecadação BASE deve ser positiva.')
    require(mode in ('estimado','recolhido','previsto'),'Método ISS inválido.');require(year in (2026,2027),'Ano inválido.')
    require(bool(rows),'Nenhum município/contrato informado.');seen=set();detail=[]
    for row in rows:
        municipality=str(row.get('municipio') or '').strip();contract=str(row.get('contrato') or '').strip()
        require(norm(municipality) not in ('nan','none','<na>') and norm(contract) not in ('nan','none','<na>'),'Município ou contrato ausente.')
        require(municipality and contract,'Informe município e contrato em cada linha.')
        id_match=re.fullmatch(r'ct-0*(\d+)/(\d{4})',norm(contract));canonical=(int(id_match[1]),int(id_match[2])) if id_match else re.sub(r'[^a-z0-9]','',norm(contract))
        key=(norm(municipality),canonical);require(key not in seen,'Município/contrato duplicado: '+municipality+' / '+contract);seen.add(key)
        rate=None;taxable=None
        if mode=='estimado':
            taxable=number(row.get('base_tributavel'),f'Base tributável {municipality}/{contract}');rate=number(row.get('aliquota_pct'),f'Alíquota {municipality}/{contract}');require(rate<=100,'Alíquota percentual inválida.')
            # Exemptions or rates outside general range must be documented separately; never infer them.
            require(2<=rate<=5,'Alíquota fora de 2–5%; use valor fiscal documentado, se aplicável.')
            iss=cents(Decimal(str(taxable))*Decimal(str(rate))/100)
        else:iss=cents(number(row.get('iss_brl'),f'ISS {municipality}/{contract}'))
        detail.append({'municipio':municipality,'contrato':contract,'base_tributavel':taxable,'aliquota_pct':rate,'iss_brl':iss,'ano':year,'modo':mode})
    additional=cents(sum(r['iss_brl'] for r in detail));return {'base_brl':base,'iss_adicional_brl':additional,'arrecadacao_brl':cents(base+additional),'variacao_pct':100*additional/base,'detalhes':detail,'modo':mode,'ano':year}

def indicator_rows(result,year,source,reason='',status=None):
    status=status or ('PENDENTE' if result is None else 'ISS_'+result['modo'].upper()+'_PRELIMINAR')
    method='Arrecadação BASE + Σ ISS dos contratos; R$/1.000. Variação = 100 × ISS adicional / BASE. Sem projeção operacional.'
    if result is not None:method+=f" BASE adotada: R$ {result['base_brl']:.2f}; ISS adicional: R$ {result['iss_adicional_brl']:.2f}."
    if result and result.get('data_referencia'):method+=' Data: '+result['data_referencia']+'.'
    return [dict(indicador=k,descricao=desc,unidade=u,valor=v,status=status,metodo=method,fonte=source,pendencia=reason,ano=year) for k,desc,u,v in [('iss_total','Arrecadação ISS','R$ x 1.000,00',result['arrecadacao_brl']/1000 if result else None),('iss_pct','Variação da arrecadação ISS','%',result['variacao_pct'] if result else None)]]

def historic_result(model):
    base=model['base_brl'];inc=model['historico_iss_brl'];date=model['historico_data']
    require(base is not None and base>0 and inc is not None and date is not None,'Referência histórica incompleta ou inconsistente.')
    require(datetime.datetime.strptime(date,'%d/%m/%Y').year==2026,'A referência histórica não é de 2026.')
    return {'base_brl':base,'iss_adicional_brl':cents(inc),'arrecadacao_brl':cents(base+inc),'variacao_pct':100*inc/base,'modo':'historico_estimativa_nao_revalidada','data_referencia':date,'ano':2026,'detalhes':[]}

def baseline_csv(raw):
    """Explicit user-selected fiscal series; no automatic assumptions about SICONFI accounts/periods."""
    require(len(raw)<2_000_000,'CSV de receitas muito grande.')
    reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig')),delimiter=';');require(set(reader.fieldnames or ())=={'municipio','ano','iss_base_brl','fonte'},'Cabeçalho esperado: municipio;ano;iss_base_brl;fonte')
    rows=[];seen=set()
    for r in reader:
        m=r['municipio'].strip();source=r['fonte'].strip();y=int(r['ano']);key=(norm(m),y)
        require(m and source and 1900<=y<=2100 and key not in seen,'Município/ano/fonte inválido ou duplicado.');seen.add(key)
        amount=number(r['iss_base_brl'].replace(',','.'),'ISS BASE (R$)');rows.append({'municipio':m,'ano':y,'iss_base_brl':amount,'fonte':source})
    require(bool(rows),'CSV sem dados.');return sum(r['iss_base_brl'] for r in rows),rows

def measurement_hint(m,contracts):
    if not m:return None
    def idn(v):
        q=re.fullmatch(r'CT-0*(\d+)/(\d{4})',str(v).strip(),re.I);return (int(q[1]),int(q[2])) if q else None
    expected=idn(m.get('contract'));known=[r for r in contracts if expected and idn(r['contrato'])==expected]
    if not known:return None
    return {k:m.get(k) for k in ('contract','measurement','date','total','final','sha256','obra_finalizada')}


def allocate_contracts(contracts,municipal):
    """Rateio explícito do total tributável de cada contrato, sem presumir valor bruto."""
    require(contracts and municipal,'Contratos e municípios obrigatórios.')
    shares=[number(m.get('participacao_pct'),'Participação') for m in municipal]
    require(abs(sum(shares)-100)<=0.00001,'Participações municipais devem fechar 100%.')
    names=[norm(m.get('municipio','')) for m in municipal];require(all(n and n not in ('nan','none','<na>') for n in names) and len(set(names))==len(names),'Municípios vazios ou duplicados.')
    out=[]
    for c in contracts:
        total=number(c.get('base_total_brl'),'Base tributável total do contrato')
        require(c.get('tipo') in ('Obra','Supervisão'),'Defina se o contrato é de obra ou supervisão.')
        # Largest remainder in cents; exact closure of each contract.
        units=int(Decimal(str(total)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)*100)
        weights=[Decimal(str(v)) for v in shares];den=sum(weights);exact=[Decimal(units)*w/den for w in weights];pieces=[int(v) for v in exact]
        for i in sorted(range(len(pieces)),key=lambda i:exact[i]-pieces[i],reverse=True)[:units-sum(pieces)]:pieces[i]+=1
        for m,part in zip(municipal,pieces):
            out.append({'municipio':m['municipio'],'contrato':c.get('contrato'),'base_tributavel':part/100,'aliquota_pct':m.get('aliquota_obra_pct' if c['tipo']=='Obra' else 'aliquota_supervisao_pct')})
    return out
