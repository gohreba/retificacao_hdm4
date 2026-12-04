"""Institutional logical framework, v1.7.6. Preserve original XLSX parts and historical data.
The original 2026-like column in older B2/B3 is not relabelled as 2026 without a dated header.
"""
import io,re,zipfile,copy,posixpath,math
from itertools import product
from lxml import etree as E
from core import norm,xlsx_read
from logical import PROFILES,CLASSES,ROW_LABELS,Q,R,require,finite,safe_zip,sheet_xml,dump

AUDIT_NAMES=('Memória de cálculo','Auditoria dos indicadores')
F2026='Situação Atual — 2026'; F2027='Situação PROJETO — 2027'
UNITS={'volume':'Veículos','los':'Classe','iri':'m/km','cost':'R$/veíc','speed':'km/h','time':'Minutos','cargo':'%','maintenance':'R$/veículo'}
METHODS={'volume':'365 × Σ(L × VMD)/ΣL','cargo':'100 × Σ(L × VMD de VC1 e VC2)/Σ(L × VMD total)'}

def current_rows(c,t,source,sections,days=365):
    """2026 pre-opening PROJETO traffic estimate, not an observed count."""
    from sc156 import is_study,NEW
    rows=[];v=p=None;error='Tráfego de 2026 indisponível.'
    if t is not None:
        try:
            # Before opening, new sections are not part of the physical operating route.
            actual_sections=[s for s in sections if s not in NEW] if is_study(c.get('study','')) else sections
            keys=list(product(actual_sections,CLASSES,[2026]));require(keys and all(k in t and 'PROJETO' in t[k] for k in keys),'Tráfego 2026 incompleto por seção/classe.')
            w={k:finite(t[k]['PROJETO'])*finite(c['sections'][k[0]]) for k in keys};L=sum(c['sections'][s] for s in actual_sections)
            require(L>0 and min(w.values())>=0 and sum(w.values())>0,'Tráfego 2026 inválido.')
            v=sum(w.values())/L*days;p=100*sum(x for k,x in w.items() if k[1] in ('VC1','VC2'))/sum(w.values());error=''
        except (ValueError,KeyError) as e:error=str(e)
    for k,val,desc in [('volume',v,'Volume anual de tráfego'),('cargo',p,'Percentual de veículos de carga')]:
        rows.append(dict(indicador=k,descricao=desc,unidade=UNITS[k],valor=val,status='ESTIMATIVA_MODELO_2026' if val is not None else 'PENDENTE',metodo=METHODS[k]+(' | somente seções existentes em operação (novas seções excluídas do denominador)' if is_study(c.get('study','')) else ''),fonte=source+' | alternativa PROJETO retificada, 2026, antes da abertura; não é contagem de campo',pendencia=error if val is None else '',ano=2026))
    return rows

def cn(s):
    n=0
    for a in s:n=n*26+ord(a)-64
    return n

def cl(n):
    s=''
    while n:n,r=divmod(n-1,26);s=chr(65+r)+s
    return s

A1=re.compile(r'(\$?)([A-Z]{1,3})(\$?)([1-9]\d*)$')
REF=re.compile(r'(?<![A-Za-z0-9_.])(?P<sheet>\'(?:[^\']|\'\')+\'!|[A-Za-z_][A-Za-z0-9_.]*!)?(?P<a>\$?[A-Z]{1,3}\$?[1-9]\d*)(?::(?P<b>\$?[A-Z]{1,3}\$?[1-9]\d*))?(?![A-Za-z0-9_.(])')

def shift_addr(a,ci,dc,ri,dr):
    m=A1.fullmatch(a);require(m is not None,'Referência de célula não reconhecida: '+a)
    x,n,y,r=m.groups();n=cn(n);r=int(r)
    return x+cl(n+(dc if n>=ci else 0))+y+str(r+(dr if r>=ri else 0))

def shift_formula(f,local,target,ci,dc,ri,dr):
    def repl(m):
        p=m['sheet'];name=norm(p[:-1].strip("'").replace("''","'")) if p else local
        if name!=target:return m.group()
        return (p or '')+shift_addr(m['a'],ci,dc,ri,dr)+(':'+shift_addr(m['b'],ci,dc,ri,dr) if m['b'] else '')
    # Protect quoted Excel strings. Existing templates use ordinary A1 references.
    chunks=re.split(r'("(?:[^"]|"")*")',f or '')
    return ''.join(x if i%2 else REF.sub(repl,x) for i,x in enumerate(chunks))

def entries(z,wb):
    rel=E.fromstring(z.read('xl/_rels/workbook.xml.rels'));paths={r.get('Id'):r.get('Target') for r in rel}
    return [(s.get('name'),posixpath.normpath(posixpath.join('xl',paths[s.get('{'+R+'}id')])) if not paths[s.get('{'+R+'}id')].startswith('/') else paths[s.get('{'+R+'}id')].lstrip('/')) for s in wb.find(Q('sheets'))]

def map_cells(root):return {c.get('r'):c for c in root.find(Q('sheetData')).iter(Q('c'))}

def put(root,addr,value,style=None,protect=True):
    sd=root.find(Q('sheetData'));m=A1.fullmatch(addr);n=int(m[4]);row=next((r for r in sd if r.get('r')==str(n)),None)
    if row is None:
        row=E.SubElement(sd,Q('row'),r=str(n));sd[:]=sorted(sd,key=lambda r:int(r.get('r')))
    c=next((x for x in row if x.get('r')==addr),None)
    if c is None:c=E.SubElement(row,Q('c'),r=addr)
    require(not protect or c.find(Q('f')) is None,'Fórmula protegida: '+addr)
    for ch in list(c):
        if ch.tag in (Q('v'),Q('is'),Q('f')):c.remove(ch)
    if style is not None:c.set('s',str(style))
    c.attrib.pop('t',None)
    if isinstance(value,str):
        c.set('t','inlineStr');E.SubElement(E.SubElement(c,Q('is')),Q('t')).text=value
    elif value is not None:E.SubElement(c,Q('v')).text=str(finite(value))
    row[:]=sorted(row,key=lambda x:cn(A1.fullmatch(x.get('r'))[2]) if x.tag==Q('c') else 100000)
    return c

def style_for(styles,base,fmt=None,pending=False,wrap=False):
    xfs=styles.find(Q('cellXfs'));xf=copy.deepcopy(xfs[int(base or 0)])
    if fmt is not None:xf.set('numFmtId',str(fmt));xf.set('applyNumberFormat','1')
    if pending:
        fills=styles.find(Q('fills'));f=E.Element(Q('fill'));p=E.SubElement(f,Q('patternFill'),patternType='solid');E.SubElement(p,Q('fgColor'),rgb='FFFFFF00');E.SubElement(p,Q('bgColor'),indexed='64')
        sig=E.tostring(f);i=next((i for i,n in enumerate(fills) if E.tostring(n)==sig),None)
        if i is None:i=len(fills);fills.append(f);fills.set('count',str(len(fills)))
        xf.set('fillId',str(i));xf.set('applyFill','1')
    if wrap:
        a=xf.find(Q('alignment'))
        if a is None:a=E.SubElement(xf,Q('alignment'))
        a.set('wrapText','1');a.set('vertical','center');xf.set('applyAlignment','1')
    sig=E.tostring(xf);i=next((i for i,n in enumerate(xfs) if E.tostring(n)==sig),None)
    if i is None:i=len(xfs);xfs.append(xf);xfs.set('count',str(len(xfs)))
    return i

def custom_fmt(styles,code):
    fmts=styles.find(Q('numFmts'))
    if fmts is None:fmts=E.Element(Q('numFmts'),count='0');styles.insert(0,fmts)
    for f in fmts:
        if f.get('formatCode')==code:return int(f.get('numFmtId'))
    i=max([163]+[int(f.get('numFmtId')) for f in fmts])+1;E.SubElement(fmts,Q('numFmt'),numFmtId=str(i),formatCode=code);fmts.set('count',str(len(fmts)));return i

def dimensions(root):
    cells=map_cells(root);right=max(cn(A1.fullmatch(k)[2]) for k in cells);last=max(int(A1.fullmatch(k)[4]) for k in cells)
    d=root.find(Q('dimension'))
    if d is not None:d.set('ref',f'A1:{cl(right)}{last}')

def transform(root,ci,dc,ri,dr):
    sd=root.find(Q('sheetData'))
    for row in sd:
        r=int(row.get('r'));row.set('r',str(r+(dr if r>=ri else 0)));row.attrib.pop('spans',None)
        for cell in row.findall(Q('c')):cell.set('r',shift_addr(cell.get('r'),ci,dc,ri,dr))
    for node in root.iter():
        tag=E.QName(node).localname
        if tag in ('mergeCell','selection','pane','sheetView','autoFilter'):
            for attr in ('ref','sqref','activeCell','topLeftCell'):
                val=node.get(attr)
                if val and all(A1.fullmatch(a) for a in re.split(r'[: ]',val)):node.set(attr,' '.join(':'.join(shift_addr(a,ci,dc,ri,dr) for a in r.split(':')) for r in val.split()))
    cols=root.find(Q('cols'))
    if cols is not None and dc:
        new=[]
        for col in cols:
            lo,hi=int(col.get('min')),int(col.get('max'))
            if lo<ci:
                a=copy.deepcopy(col);a.set('max',str(min(hi,ci-1)));new.append(a)
            if hi>=ci:
                a=copy.deepcopy(col);a.set('min',str(max(lo,ci)+dc));a.set('max',str(min(16384,hi+dc)));new.append(a)
        for n in range(ci,ci+dc):new.append(E.Element(Q('col'),min=str(n),max=str(n),width='17',customWidth='1'))
        cols[:]=sorted(new,key=lambda c:int(c.get('min')))
    dimensions(root)

def make_audit(root,records,styles,header):
    # Rows use inline strings; workbook metadata, history and unrelated audit rows are preserved.
    sd=root.find(Q('sheetData'));sd.clear();cols=root.find(Q('cols'))
    if cols is None:cols=E.Element(Q('cols'));root.insert(list(root).index(sd),cols)
    cols.clear();widths=[23,12,43,18,20,36,65,68,55] if len(header)==9 else [23,12,43,18,36,68,55]
    for i,w in enumerate(widths[:len(header)],1):E.SubElement(cols,Q('col'),min=str(i),max=str(i),width=str(w),customWidth='1')
    for i,v in enumerate(header,1):put(root,cl(i)+'1',v,style_for(styles,0,wrap=True))
    row=next(r for r in sd if r.get('r')=='1');row.set('ht','30');row.set('customHeight','1')
    for y,row in enumerate(records,2):
        for i,v in enumerate(row,1):put(root,cl(i)+str(y),v,style_for(styles,0,wrap=True))
        next(r for r in sd if r.get('r')==str(y)).set('ht','45');next(r for r in sd if r.get('r')==str(y)).set('customHeight','1')
    dimensions(root)

def export_integrated(raw,code,rows,current=()):
    sheet=PROFILES[code][0];data=xlsx_read(raw);require(sheet in data,'Aba não encontrada: '+sheet);d=data[sheet]
    h=next((i for i in range(1,5) if norm(d.get('C'+str(i),''))=='indicadores'),None);require(h is not None,'Cabeçalho incompatível.')
    with safe_zip(raw) as z:
        wb,path,root=sheet_xml(z,sheet);styles=E.fromstring(z.read('xl/styles.xml'));rels=E.fromstring(z.read('xl/_rels/workbook.xml.rels'));ct=E.fromstring(z.read('[Content_Types].xml'));sheets=entries(z,wb);changed={};removed=set();cells=map_cells(root)
        # Remove only the known generated lateral block, never arbitrary neighboring content.
        for addr,v in d.items():
            if re.fullmatch(r'[A-Z]+1',addr) and str(v).startswith('Indicadores retificados — 2027 (v1.6.'):
                start=cn(A1.fullmatch(addr)[2]);
                for a,c in list(cells.items()):
                    m=A1.fullmatch(a)
                    if start<=cn(m[2])<start+5 and int(m[4])<=11:c.getparent().remove(c)
        head={cn(A1.fullmatch(a)[2]):norm(v) for a,v in d.items() if re.fullmatch(r'[A-Z]+'+str(h),a)}
        source=next((n for n,v in head.items() if v=='fontes'),None);require(source is not None,'Coluna Fontes não encontrada.')
        c26=next((n for n,v in head.items() if 'atual' in v and '2026' in v),None);c27=next((n for n,v in head.items() if v in ('2027','2027.0') or ('projeto' in v and '2027' in v)),None)
        require((c26 is None)==(c27 is None),'Modelo parcialmente atualizado: confira as duas colunas 2026/2027.')
        ci=source;dc=0 if c26 else 2
        if dc:c26,c27=source,source+1
        # Locate rows by labels, not by hardcoded offsets.
        def find_rows():
            found={}
            for a,v in d.items():
                if not re.fullmatch(r'C\d+',a):continue
                n=int(a[1:]);label=norm(v)
                for k,p in ROW_LABELS.items():
                    if label.startswith(p) and k not in found:found[k]=n
                if label=='custo operacional da rota completa':found['cost']=n
                if label=='custo de manutencao pos-obra':found['maintenance']=n
                if 'veiculos de carga' in label and 'cargo' not in found:found['cargo']=n
            return found
        loc=find_rows()
        from fiscal import locate_iss
        try: fiscal_loc=locate_iss(d)
        except ValueError: fiscal_loc=None
        if fiscal_loc:loc.update(iss_total=fiscal_loc[0],iss_pct=fiscal_loc[1])
        require({'volume','speed','time','cost','iri','maintenance'}<=set(loc),'Indicadores mínimos ausentes.')
        # Missing rows precede maintenance, keeping the objective group together.
        missing=[k for k in ('los','cargo') if k not in loc];ri=loc['maintenance'];dr=len(missing)
        # A historical incompatible unit with actual data must not be relabelled. Add a separate indicator instead.
        accepted={'cost':('r$/veic','r$/veiculo'),'maintenance':('r$/veiculo','r$/veic','r$/(veic.dia)')}
        for k in ('cost','maintenance'):
            rr=loc[k];u=norm(d.get('D'+str(rr),'')).replace(' ','');old=[d.get(cl(i)+str(rr)) for i in range(6,source) if i not in (c26,c27)]
            old_formula=any(cells.get(cl(i)+str(rr)) is not None and cells[cl(i)+str(rr)].find(Q('f')) is not None for i in range(6,source) if i not in (c26,c27))
            if u not in accepted[k] and (old_formula or any(v is not None and str(v).strip() not in ('','-','—') for v in old)):missing.append(k);dr+=1
        # Move references across workbook (including shared formula ranges and defined names).
        if dc or dr:
            for name,p in sheets:
                rt=root if p==path else E.fromstring(z.read(p));modified=p==path
                for f in rt.iter(Q('f')):
                    if f.text:
                        nv=shift_formula(f.text,norm(name),sheet,ci,dc,ri,dr);modified|=nv!=f.text;f.text=nv
                    if p==path and f.get('ref'):f.set('ref',shift_formula(f.get('ref'),sheet,sheet,ci,dc,ri,dr))
                if p==path:transform(rt,ci,dc,ri,dr)
                if modified and p!=path:changed[p]=dump(rt)
            for n in wb.iter(Q('definedName')):
                if n.text:n.text=shift_formula(n.text,'',sheet,ci,dc,ri,dr)
            # Calc chain refers to pre-insertion cell addresses; let Excel rebuild.
            for rel in list(rels):
                if rel.get('Type','').endswith('/calcChain'):
                    p=rel.get('Target');removed.add(p.lstrip('/') if p.startswith('/') else posixpath.normpath(posixpath.join('xl',p)));rels.remove(rel)
            for n in list(ct):
                if n.get('PartName','').lstrip('/') in removed:ct.remove(n)
        loc={k:r+(dr if r>=ri else 0) for k,r in loc.items()};cells=map_cells(root)
        # Clone style from nearby volume row. Header values are intentionally explicit.
        def s_at(addr):return cells[addr].get('s','0') if addr in cells else '0'
        headstyle=style_for(styles,s_at('G'+str(h)),wrap=True)
        if dc:
            # Preserve the undated historical current column in B2/B3; don't assert its date.
            if source==9:put(root,'H'+str(h),'Situação Atual original (ano não confirmado)',headstyle)
            if source==8:
                for letter,prefix in [('F','Situação BASE'),('G','Situação PROJETO')]:
                    yr=re.search(r'\b(?:19|20)\d{2}\b',str(d.get(letter+str(h),'')))
                    if yr:put(root,letter+str(h),prefix+' — '+yr.group(),headstyle)
        for col,title in [(c26,F2026),(c27,F2027)]:put(root,cl(col)+str(h),title,headstyle)
        hr=next(r for r in root.find(Q('sheetData')) if r.get('r')==str(h));hr.set('ht',str(max(float(hr.get('ht','15')),42)));hr.set('customHeight','1')
        # Expand title/footnote full-width merges already shifted by coordinate transform.
        for j,k in enumerate(missing):
            n=ri+j;loc[k]=n;row=next((r for r in root.find(Q('sheetData')) if r.get('r')==str(n)),None)
            desc={'los':'Nível de serviço','cargo':'Percentual de veículos de carga','cost':'Custo operacional da rota completa','maintenance':'Custo de manutenção pós-obra'}[k]
            vals={'B':'Impacto no transporte de veículos de carga' if k=='cargo' else 'Benefícios operacionais das obras' if k in ('los','cost') else 'Resultados econômicos','C':desc,'D':UNITS[k],'E':METHODS.get(k,'HDM-4 / resultado externo' if k=='los' else 'HDM-4, conforme memória de cálculo'),'F':'-','G':'-',cl(source+dc):'SIE',cl(source+dc+1):'Indicador retificado; metodologia e origem na memória de cálculo.'}
            for a,v in vals.items():put(root,a+str(n),v,style_for(styles,s_at(a+str(loc['volume'])),wrap=True))
            if source==9 and dc:put(root,'H'+str(n),'-',s_at('H'+str(loc['volume'])))
            row=next(r for r in root.find(Q('sheetData')) if r.get('r')==str(n));row.set('ht','60');row.set('customHeight','1')
        # Use original row label/unit except where blank historic incompatible cells permit conversion.
        for k in ('cost','maintenance'):
            n=loc[k];uaddr='D'+str(n)
            if k not in missing and norm(d.get('D'+str(n-(dr if n>=ri+dr else 0)), '')).replace(' ','') not in accepted[k]:
                put(root,uaddr,UNITS[k],s_at(uaddr))
        allrows=[dict(r,ano=2027) for r in rows]+[dict(r,ano=2026) for r in current]
        formats={'volume':3,'speed':custom_fmt(styles,'0.0'),'time':custom_fmt(styles,'0.0'),'iri':custom_fmt(styles,'0.0'),'cost':custom_fmt(styles,'0.00'),'cargo':custom_fmt(styles,'0.00%'),'maintenance':custom_fmt(styles,'0.00000'),'iss_total':custom_fmt(styles,'#,##0.00'),'iss_pct':custom_fmt(styles,'0.00%'),'co2':custom_fmt(styles,'#,##0.00')}
        for r in allrows:
            k=r['indicador'];n=loc.get(k)
            if n is None:continue
            col=c26 if r['ano']==2026 else c27;addr=cl(col)+str(n);val=r['valor'];existing=map_cells(root).get(addr)
            if existing is not None and existing.find(Q('f')) is not None:
                r.update(status='FORMULA_PRESERVADA_NAO_REVALIDADA',pendencia='Fórmula existente protegida; resultado proposto não gravado.')
                continue
            if val is None and existing is not None and k not in ('iss_total','iss_pct'):
                previous=d.get(addr) if not dc and not dr else existing.findtext(Q('v')) if existing.get('t') not in ('s','inlineStr') else (''.join(existing.find(Q('is')).itertext()) if existing.get('t')=='inlineStr' and existing.find(Q('is')) is not None else None)
                if previous not in (None,'','-','—','Pendente'):
                    # Keep previous entries, but do not claim to have recalculated or validated them.
                    try:r['valor']=finite(previous)*(100 if k in ('cargo','iss_pct') else 1)
                    except (ValueError,TypeError):r['valor']=previous
                    r.update(status='PRESERVADO_NAO_REVALIDADO',fonte='Valor já presente no modelo de entrada',pendencia='Novo insumo ausente; resultado anterior não revalidado.')
                    continue
            if k in ('cargo','iss_pct') and val is not None:val=finite(val)/100
            sty=style_for(styles,s_at('G'+str(n)),formats.get(k,0),pending=val is None,wrap=True)
            put(root,addr,'Pendente' if val is None else val,sty)
        # Empty other cells receive neutral dashes, never invented jobs/population/physical progress.
        # The institutional table ends in the original Products/Services group; do not touch ancillary calculations.
        product_rows=[int(a[1:]) for a,v in d.items() if re.fullmatch(r'C\d+',a) and (norm(v).startswith('restauracao de rodovias') or norm(v).startswith('implantacao e pavimentacao de rodovias'))]
        table_end=max([*loc.values(),*[r+(dr if r>=ri else 0) for r in product_rows]])
        for n in range(h+1,table_end+1):
            for col in (c26,c27):
                addr=cl(col)+str(n)
                if addr not in map_cells(root):put(root,addr,'-',style_for(styles,s_at('G'+str(n)),wrap=True))
        # Append a note to the description (original text retained).
        note='2026: estimativa de tráfego do modelo retificado antes da abertura, não contagem de campo.'
        for k in ('volume','cargo'):
            n=loc[k];addr=cl(source+dc+1)+str(n);cell=map_cells(root).get(addr)
            if cell is None or cell.find(Q('f')) is not None:continue
            before_n=n-(dr if n>=ri+dr else 0);old=d.get(cl(source+1)+str(before_n),'') if k not in missing else 'Indicador retificado; metodologia e origem na memória de cálculo.'
            if note not in str(old):put(root,addr,(str(old)+'\n'+note).strip(),style_for(styles,s_at(addr),wrap=True))
            row=next(x for x in root.find(Q('sheetData')) if x.get('r')==str(n));row.set('ht',str(max(75,float(row.get('ht','15')))));row.set('customHeight','1')
        # Explain the fiscal reference on the visible institutional sheet without changing historical values.
        for k in ('iss_total','iss_pct'):
            if k not in loc:continue
            relevant=[r for r in allrows if r['indicador']==k]
            if not relevant:continue
            n=loc[k];addr=cl(source+dc+1)+str(n);cell=map_cells(root).get(addr)
            if cell is None or cell.find(Q('f')) is not None:continue
            before_n=n-(dr if n>=ri+dr else 0);old=str(d.get(cl(source+1)+str(before_n),'') or '')
            # Replace only our own generated suffix on re-export.
            old=old.split('\n[ISS retificado]')[0]
            extra='\n[ISS retificado] 2027 representa o total final dos contratos, não a receita anual de 2027. Consulte a memória de cálculo para BASE, data e natureza do valor.'
            for r in relevant:
                if r['valor'] is not None:extra+='\n'+str(r['ano'])+': '+r['status']+'; '+r['metodo']
            put(root,addr,old+extra,style_for(styles,s_at(addr),wrap=True))
            row=next(x for x in root.find(Q('sheetData')) if x.get('r')==str(n));row.set('ht',str(max(100,float(row.get('ht','15')))));row.set('customHeight','1')
        dimensions(root);changed[path]=dump(root)
        # Dedicated workbook audit sheets, cumulative by project and year.
        for j,name in enumerate(AUDIT_NAMES):
            key=norm(name);prior=data.get(key,{});header=['Projeto','Ano','Indicador','Unidade','Valor','Situação','Método','Fonte','Pendência'] if j==0 else ['Projeto','Ano','Indicador','Célula','Situação','Fonte','Observação']
            old=[]
            for y in sorted({int(A1.fullmatch(a)[4]) for a in prior if A1.fullmatch(a) and int(A1.fullmatch(a)[4])>1}):
                if prior.get('A'+str(y))!=code:old.append([prior.get(cl(i)+str(y)) for i in range(1,len(header)+1)])
            if j==0:new=[[code,r['ano'],r['descricao'],r['unidade'],r['valor'],r['status'],r['metodo'],r['fonte'],r['pendencia']] for r in allrows]
            else:new=[[code,r['ano'],r['descricao'],(cl(c26 if r['ano']==2026 else c27)+str(loc[r['indicador']])) if r['indicador'] in loc else 'Sem linha compatível',r['status'],r['fonte'],r['pendencia']] for r in allrows]
            found=next((p for nm,p in sheets if norm(nm)==key),None)
            if found:art=E.fromstring(z.read(found))
            else:
                used=set(z.namelist())|set(changed);num=1
                while f'xl/worksheets/sheet{num}.xml' in used:num+=1
                found=f'xl/worksheets/sheet{num}.xml';ids={r.get('Id') for r in rels};i=1
                while 'rId'+str(i) in ids:i+=1
                rid='rId'+str(i);E.SubElement(rels,'{'+E.QName(rels).namespace+'}Relationship',Id=rid,Type=R+'/worksheet',Target='worksheets/sheet'+str(num)+'.xml')
                sn=E.SubElement(wb.find(Q('sheets')),Q('sheet'),name=name,sheetId=str(max(int(s.get('sheetId')) for s in wb.find(Q('sheets')))+1));sn.set('{'+R+'}id',rid)
                E.SubElement(ct,'{'+E.QName(ct).namespace+'}Override',PartName='/'+found,ContentType='application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml')
                art=E.Element(Q('worksheet'),nsmap={None:E.QName(root).namespace});E.SubElement(art,Q('dimension'),ref='A1');E.SubElement(art,Q('sheetData'))
            make_audit(art,old+new,styles,header);changed[found]=dump(art)
        cpr=wb.find(Q('calcPr'))
        if cpr is not None:cpr.set('fullCalcOnLoad','1');cpr.set('forceFullCalc','1')
        changed.update({'xl/workbook.xml':dump(wb),'xl/styles.xml':dump(styles),'xl/_rels/workbook.xml.rels':dump(rels),'[Content_Types].xml':dump(ct)})
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as dest:
            for f in z.infolist():
                if f.filename not in removed:dest.writestr(f,changed.pop(f.filename) if f.filename in changed else z.read(f.filename))
            for p,b in changed.items():dest.writestr(p,b)
        return out.getvalue()
