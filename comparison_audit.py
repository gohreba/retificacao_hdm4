"""Stable comparison identity, provenance and complete complementary diagnostics."""
import hashlib,json,math

METRICS=('capital','recurrent','special','voc','time')

def comparison_id(c):
    # Include the actual data, not just names/dates or ZIP metadata.
    payload={k:c.get(k) for k in ('study','study_names','sensitivity','dates','years','sections','discount','sources')}
    payload['matched']={k:sorted([(r['secao'],r['alternativa'],r['ano'],r.get('classe',''),r['indicador'],float(r['original']),float(r['retificado'])) for r in rr]) for k,rr in c['matched'].items()}
    return hashlib.sha256(json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def provenance(c):
    return [dict(lote=v,tipo=k,arquivo=r.get('arquivo') or '(nome não registrado)',data=r.get('date'),sha256=r.get('sha256')) for v,lot in c['sources'].items() for k,r in lot.items()]

def session_key(code):return 'v177_comparacao_ativa_'+code

def require_active_reference(c,active):
    if active is not None and comparison_id(c)!=comparison_id(active):
        raise ValueError('ZIP diferente da comparação ativa deste projeto. Use a comparação ativa da aba 10 ou atualize a aba 10 com os relatórios pretendidos.')

def numeric_identity(c):
    return [dict(relatorio=k,registros=len(rr),divergentes=sum(not math.isclose(r['original'],r['retificado'],rel_tol=1e-10,abs_tol=1e-8) for r in rr)) for k,rr in c['matched'].items()]

def complement_differences(c,r):
    old={(x['secao'],x['alternativa'],x['ano'],x['indicador']):x['retificado'] for x in c['matched']['agency'] if x['indicador'] in METRICS}
    new={(x['secao'],x['alternativa'],x['ano'],m):x[m] for x in r['records'] if x['ano'] in c['years'] for m in METRICS}
    if old.keys()!=new.keys():raise ValueError('Chaves de custos no período comum incompatíveis; confira seções, alternativas e anos.')
    diffs=[]
    for key,a in sorted(old.items()):
        b=new[key]
        if not math.isclose(a,b,rel_tol=1e-6,abs_tol=2):
            diffs.append(dict(secao=key[0],alternativa=key[1],ano=key[2],indicador=key[3],retificado=a,complementar=b,diferenca=b-a,diferenca_abs=abs(b-a),diferenca_pct=100*(b-a)/abs(a) if a else None))
    return {'comparados':len(old),'divergentes':len(diffs),'linhas':diffs,'tolerancia_abs_R$':2,'tolerancia_rel':1e-6}

class ComplementMismatch(ValueError):
    def __init__(self,diagnostic):
        self.diagnostic=diagnostic
        super().__init__(f"Simulação complementar diverge no período comum: {diagnostic['divergentes']} de {diagnostic['comparados']} valores. Confira a tabela de diagnóstico e a referência da aba 10.")
