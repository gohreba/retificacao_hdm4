"""Conciliação explícita de grupos SICOP para células do orçamento original.
Nenhuma inferência de equivalência ou rateio sem seleção do operador.
"""
from decimal import Decimal, ROUND_FLOOR, InvalidOperation

class MappingRequired(ValueError):
    pass

def money(value):
    try:d = Decimal(str(value))
    except (InvalidOperation, ValueError):raise ValueError('Valor monetário inválido.')
    if not d.is_finite() or d < 0 or d != d.quantize(Decimal('.01')):
        raise ValueError('Valor monetário inválido: use valores não negativos com até dois decimais.')
    return d

def allocate(total,weights):
    """Largest remainder in integer cents, deterministic by destination cell."""
    n=int(money(total)*100); weights={k:Decimal(str(v)) for k,v in weights.items()}
    if any(not v.is_finite() or v<0 for v in weights.values()) or sum(weights.values())<=0:
        raise ValueError('Rateio proporcional exige pesos originais positivos no conjunto.')
    s=sum(weights.values()); raw={k:Decimal(n)*v/s for k,v in weights.items()}
    base={k:int(v.to_integral_value(rounding=ROUND_FLOOR)) for k,v in raw.items()}
    for k in sorted(raw,key=lambda k:(-(raw[k]-base[k]),k))[:n-sum(base.values())]:base[k]+=1
    return {k:Decimal(v)/100 for k,v in base.items()}

def mapped_rows(p,m,config):
    if not isinstance(config,dict) or set(config)!={'sources','zero_cells'}:raise ValueError('Configuração de conciliação inválida.')
    originals={r['celula']:r for r in p['budget']}; sources={str(r['codigo']):r for r in m['rows']}
    if len(originals)!=len(p['budget']) or len(sources)!=len(m['rows']):raise ValueError('Células/códigos duplicados na origem.')
    if sum(money(r['acumulado']) for r in sources.values())!=money(m['total']):raise ValueError('Medição não concilia com SICOP.')
    rules=config['sources']; zero=config['zero_cells']
    if not isinstance(rules,dict) or set(rules)!=set(sources):raise ValueError('Mapeie todos os grupos da medição, exatamente uma vez.')
    if not isinstance(zero,list) or len(set(zero))!=len(zero) or not set(zero)<=set(originals):raise ValueError('Grupos sem execução inválidos.')
    sums={k:Decimal(0) for k in originals}; details={k:[] for k in originals}; used=set()
    for code,r in sources.items():
        rule=rules[code]
        if not isinstance(rule,dict):raise ValueError('Regra de conciliação inválida.')
        method=rule.get('method'); targets=rule.get('targets',[])
        if not isinstance(targets,list) or not targets or len(set(targets))!=len(targets) or not set(targets)<=set(originals):raise ValueError('Destino inválido ou ausente para '+r['grupo'])
        if set(targets)&set(zero):raise ValueError('Grupo não pode receber valores e ser declarado sem execução.')
        total=money(r['acumulado'])
        if method=='direct' and len(targets)==1 and set(rule)=={'method','targets'}:parts={targets[0]:total}
        elif method=='proportional' and len(targets)>1 and set(rule)=={'method','targets'}:
            parts=allocate(total,{k:originals[k]['original'] for k in targets})
        elif method=='manual' and len(targets)>1 and set(rule)=={'method','targets','amounts'}:
            if set(rule['amounts'])!=set(targets):raise ValueError('Informe todas as parcelas manuais de '+r['grupo'])
            parts={k:money(v) for k,v in rule['amounts'].items()}
        else:raise ValueError('Método de conciliação inválido para '+r['grupo'])
        if sum(parts.values())!=total:raise ValueError('Parcelas não fecham o valor medido de '+r['grupo'])
        for k,v in parts.items():
            sums[k]+=v;used.add(k);details[k].append({'codigo_sicop':code,'grupo_sicop':r['grupo'],'medido_origem':float(total),'parcela':float(v),'metodo':method})
    if used|set(zero)!=set(originals):raise ValueError('Grupos originais sem tratamento: '+', '.join(k+' '+originals[k]['grupo'] for k in originals if k not in used and k not in zero))
    if sum(sums.values())!=money(m['total']):raise ValueError('Total conciliado diferente do SICOP.')
    result=[]
    for k,r in originals.items():
        ds=details[k]
        result.append({'codigo':k,'grupo':r['grupo'],'contratado':None,'acumulado':float(sums[k]),'celula':k,'original':r['original'],'fator':r['fator'],'conciliacao':'sem execução declarada' if k in zero else ' | '.join(d['metodo']+': '+d['codigo_sicop'] for d in ds),'origens':ds})
    return result
