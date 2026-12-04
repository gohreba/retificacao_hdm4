"""Visual layer of HDM-4 comparison. Original comparison calculations remain in results.py."""
import csv, io, json, math, zipfile, hashlib
from itertools import product
from html import escape
import plotly.graph_objects as go
from results import KINDS, CLASSES, AGENCY, COMP, compare, parse_xls, export_comparison, norm, capital_schedule, SENSITIVITY

from sc156 import expected_pairs
from comparison_audit import comparison_id,provenance,session_key,numeric_identity
VERSION='1.7.8.1'
COLORS={'Original':'#3979D5','Histórico':'#D97732','Retificado':'#087F74','Base':'#64748B'}
GREEN='#087F74'; RED='#D04444'; GRAY='#94A3B8'
METRICS={'capital':'Investimento incremental','capital_projeto':'Capital — Projeto','voc_savings':'Economia de VOC','time_savings':'Economia de tempo','maintenance_savings':'Economia de manutenção','outros_beneficios':'Outros benefícios','net':'Benefício líquido','vpl_estimado':'VPL estimado','voc_base':'VOC — Base','voc_projeto':'VOC — Projeto','tempo_base':'Tempo — Base','tempo_projeto':'Tempo — Projeto'}
UNITS={'velocidade':'Velocidade (km/h)','voc_unit':'VOC (R$/veículo-km)','tempo_unit':'Tempo (R$/veículo-km)','ruc_unit':'RUC (R$/veículo-km)'}
MATCH={'agency':AGENCY,'comparison':COMP,'speed':('velocidade',),'ruc':('voc_unit','tempo_unit','ruc_unit')}

def require(ok,msg):
 if not ok: raise ValueError(msg)
def near(a,b):return math.isclose(a,b,rel_tol=1e-10,abs_tol=0.02)
def fmt(v,n=2):return f'{v:,.{n}f}'.translate(str.maketrans(',.','.,'))
def money(v, signed=False):return ('+' if signed and v>0 else '−' if v<0 else '')+'R$ '+fmt(abs(v)/1e6)+' mi'
def finite(v):
 x=float(v);require(math.isfinite(x),'Valor não finito no pacote.');return x

def load_package(data):
 """Reopen prior pair exports. Validate keys, numeric identity, totals and PV; not original XLS authentication."""
 require(len(data)<=25_000_000,'ZIP acima de 25 MB.')
 expected={'resumo.csv','fluxos_anuais.csv','auditoria_resultados.json','LEIA-ME.txt',*(k+'_comparativo.csv' for k in KINDS)}
 with zipfile.ZipFile(io.BytesIO(data)) as z:
  names=z.namelist();require(len(names)==len(set(names)) and set(names)==expected,'Estrutura do ZIP não corresponde à exportação da aba 10.')
  require(sum(i.file_size for i in z.infolist())<=100_000_000,'ZIP descompactado acima de 100 MB.')
  c=json.loads(z.read('auditoria_resultados.json'))
  def rows(name):return list(csv.DictReader(io.StringIO(z.read(name).decode('utf-8-sig')),delimiter=';'))
  c['annual']=rows('fluxos_anuais.csv');c['summary']=rows('resumo.csv');c['matched']={k:rows(k+'_comparativo.csv') for k in KINDS}
 years=c['years'];sections=c['sections'];discount=finite(c['discount']);require(0<=discount<=100 and years and years==list(range(years[0],years[-1]+1)) and sections and 'TOTAL' not in sections,'Horizonte, seções ou taxa inválidos.')
 require(all(finite(x)>0 for x in sections.values()),'Extensão inválida.')
 require(isinstance(c['study'],str) and len(c['dates'])==2 and isinstance(c['flags'],list),'Metadados inválidos.')
 if 'sensitivity' in c:
  require(c['sensitivity'] in SENSITIVITY,'Cenário de sensibilidade incompatível no ZIP.')
 for v in ('original','retificado'):
  require(set(c['sources'][v])==set(KINDS),'Fontes incompletas.')
  for k in KINDS:
   if 'sensitivity' in c:require(c['sources'][v][k].get('sensitivity')==c['sensitivity'],'Cenário de sensibilidade divergente no ZIP.')
   h=c['sources'][v][k].get('sha256');require(isinstance(h,str) and len(h)==64 and all(t in '0123456789abcdef' for t in h),'Hash de origem inválido.')
 def check_keys(rows,keys,expected):
  got=[tuple(r[k] for k in keys) for r in rows];require(len(got)==len(set(got)) and set(got)==expected,'Chaves ausentes, incompatíveis ou duplicadas: '+str(keys))
 for r in c['annual']:
  r['ano']=int(r['ano']);r.update({k:finite(r[k]) for k in METRICS})
  require(near(r['vpl_estimado'],r['net']/(1+discount/100)**(r['ano']-years[0])),'VPL anual não concilia.')
  require(abs(r['net']-(-r['capital']+sum(r[k] for k in ('voc_savings','time_savings','maintenance_savings','outros_beneficios'))))<2,'Fluxo econômico não concilia.')
 check_keys(c['annual'],('versao','secao','ano'),set(product(('original','retificado'),sections,years)))
 for r in c['summary']:
  for k in ('original','retificado','delta'):r[k]=finite(r[k])
  require(near(r['delta'],r['retificado']-r['original']),'Delta do resumo não concilia.')
  for v in ('original','retificado'):
   require(near(r[v],sum(a[r['indicador']] for a in c['annual'] if a['versao']==v and (r['secao']=='TOTAL' or a['secao']==r['secao']))),'Resumo não concilia com série anual.')
 check_keys(c['summary'],('secao','indicador'),set(product(['TOTAL',*sections],METRICS)))
 for k,rr in c['matched'].items():
  for r in rr:
   r['ano']=int(r['ano']);r.update({v:finite(r[v]) for v in ('original','retificado','delta')});r['variacao_pct']=finite(r['variacao_pct']) if r['variacao_pct'] else None
   require(near(r['delta'],r['retificado']-r['original']),'Delta de detalhe não concilia.')
  check_keys(rr,('secao','alternativa','ano','classe','indicador'),{(s,a,y,cl,m) for s,a in expected_pairs(c,k) for y in years for cl in (CLASSES if k in ('speed','ruc') else ['']) for m in MATCH[k]})
 if 'id_comparacao' in c:require(c['id_comparacao']==comparison_id(c),'Identificador da comparação não confere com o conteúdo do ZIP.')
 c['package_sha256']=hashlib.sha256(data).hexdigest()
 return c

def compatible_history(c,h):
 for k in ('study','years','sections','discount'):
  require(c[k]==h[k],'Histórico incompatível: '+k)
 if 'sensitivity' in c and 'sensitivity' in h:require(c['sensitivity']==h['sensitivity'],'Histórico com cenário de sensibilidade diferente.')
 for k in KINDS:
  require(c['sources']['original'][k]['sha256']==h['sources']['original'][k]['sha256'],'Histórico possui outro lote original: '+k)
 # Matching metadata is not enough; compare all original cells as well.
 for k in KINDS:
  key=lambda r:(r['secao'],r['alternativa'],r['ano'],r['classe'],r['indicador'])
  a={key(r):r['original'] for r in c['matched'][k]};b={key(r):r['original'] for r in h['matched'][k]}
  require(a.keys()==b.keys() and all(near(a[x],b[x]) for x in a),'Dados originais do histórico divergentes: '+k)
 require(any(c['sources']['retificado'][k]['sha256']!=h['sources']['retificado'][k]['sha256'] for k in KINDS),'Histórico repete o mesmo lote retificado.')
 return h

def scenarios(c,h=None):return [('Original',c,'original')]+([('Histórico',h,'retificado')] if h else [])+[('Retificado',c,'retificado')]
def total(c,v,k,sec='TOTAL'):return next(r[v] for r in c['summary'] if r['secao']==sec and r['indicador']==k)
def annual(c,v,k,sec='TOTAL'):
 return [sum(r[k] for r in c['annual'] if r['versao']==v and r['ano']==y and (sec=='TOTAL' or r['secao']==sec)) for y in c['years']]
def vpl_components(c,v,sec='TOTAL'):
 d={}
 for k in ('capital','voc_savings','time_savings','maintenance_savings','outros_beneficios'):
  d[k]=sum((-1 if k=='capital' else 1)*x/(1+c['discount']/100)**i for i,x in enumerate(annual(c,v,k,sec)))
 d['residual']=total(c,v,'vpl_estimado',sec)-sum(d.values())
 return d

def figure(title,unit,axis='y',height=360):
 f=go.Figure();f.update_layout(title=dict(text=title,font=dict(size=18)),height=height,template='plotly_white',margin=dict(l=25,r=25,t=65,b=45),font=dict(family='Arial, sans-serif',size=13,color='#263548'),legend=dict(orientation='h',y=-.19,x=0),hoverlabel=dict(bgcolor='white',font_color='#263548'),paper_bgcolor='white',plot_bgcolor='white',separators=',.',bargap=.26,barmode='group',barcornerradius=5)
 f.update_xaxes(showgrid=False,automargin=True,zeroline=False)
 f.update_yaxes(gridcolor='#E6EDF4',zeroline=True,zerolinecolor='#A0AEC0',automargin=True)
 if axis=='y':f.update_yaxes(title=unit)
 else:f.update_xaxes(title=unit,showgrid=True,gridcolor='#E6EDF4',zeroline=True,zerolinecolor='#A0AEC0');f.update_yaxes(showgrid=False,zeroline=False)
 return f

def group_chart(c,h,keys,title,sec='TOTAL'):
 f=figure(title,'R$ milhões')
 for n,s,v in scenarios(c,h):
  ys=[total(s,v,k,sec)/1e6 for k in keys];f.add_bar(name=n,x=[METRICS[k] for k in keys],y=ys,marker_color=COLORS[n],text=[fmt(y) for y in ys],textposition='outside',cliponaxis=False,hovertemplate='%{x}<br>R$ %{y:,.2f} mi<extra>%{fullData.name}</extra>')
 return f

def annual_chart(c,h,k,sec='TOTAL',bar=False):
 f=figure(METRICS[k]+' — evolução anual','R$ milhões')
 for n,s,v in scenarios(c,h):
  ys=[x/1e6 for x in annual(s,v,k,sec)]
  if bar:f.add_bar(name=n,x=c['years'],y=ys,marker_color=COLORS[n],hovertemplate='%{x}: R$ %{y:,.2f} mi<extra>%{fullData.name}</extra>')
  else:f.add_scatter(name=n,x=c['years'],y=ys,mode='lines+markers',line=dict(color=COLORS[n],width=3),marker=dict(size=7),hovertemplate='R$ %{y:,.2f} mi<extra>%{fullData.name}</extra>')
 f.update_xaxes(type='linear',dtick=max(1,math.ceil(len(c['years'])/16)));f.update_layout(hovermode='x unified')
 return f

def section_chart(c,h):
 f=figure('VPL estimado por seção','R$ milhões');secs=[*c['sections'],'TOTAL']
 for n,s,v in scenarios(c,h):
  ys=[total(s,v,'vpl_estimado',sec)/1e6 for sec in secs];f.add_bar(name=n,x=secs,y=ys,marker_color=COLORS[n],text=[fmt(x) for x in ys],textposition='outside',cliponaxis=False)
 return f

def base_chart(c,h,k='voc_base',sec='TOTAL'):
 f=figure(METRICS[k]+' — acumulado','R$ milhões',axis='x',height=265); ss=scenarios(c,h)
 vals=[total(s,v,k,sec)/1e6 for _,s,v in ss];names=[n for n,_,_ in ss]
 f.add_bar(x=vals,y=names,orientation='h',marker_color=[COLORS[n] for n in names],text=[fmt(x) for x in vals],textposition='outside',cliponaxis=False,hovertemplate='R$ %{x:,.2f} mi<extra>%{y}</extra>');f.update_yaxes(autorange='reversed');f.update_xaxes(rangemode='tozero');f.update_layout(showlegend=False)
 return f

def waterfall(c,sec='TOTAL'):
 a=vpl_components(c,'original',sec);b=vpl_components(c,'retificado',sec)
 ks=['capital','voc_savings','time_savings','maintenance_savings','outros_beneficios','residual'];labels=['Investimento','VOC','Tempo','Manutenção','Outros','Conciliação'];pairs=[(l,(b[k]-a[k])/1e6) for l,k in zip(labels,ks) if abs(b[k]-a[k])>.01]
 vals=[total(c,'original','vpl_estimado',sec)/1e6,*[v for _,v in pairs],total(c,'retificado','vpl_estimado',sec)/1e6]
 f=figure('Decomposição da variação do VPL','R$ milhões',height=410)
 # Final waterfall total is calculated by Plotly, not added a second time.
 f.add_waterfall(x=['VPL original',*[l for l,_ in pairs],'VPL retificado'],y=[*vals[:-1],0],measure=['absolute',*['relative']*len(pairs),'total'],text=[fmt(v) for v in vals],textposition='outside',connector=dict(line=dict(color='#A0AEC0',dash='dot')),increasing=dict(marker=dict(color=GREEN)),decreasing=dict(marker=dict(color=RED)),totals=dict(marker=dict(color='#3979D5')),hovertemplate='%{x}<br>R$ %{y:,.2f} mi<extra></extra>');f.update_layout(showlegend=False)
 return f

def unit_chart(c,h,sec,cls,metric,include_base=True):
 kind='speed' if metric=='velocidade' else 'ruc';f=figure(f'{UNITS[metric]} — {sec} / {cls}',UNITS[metric]);ss=scenarios(c,h)
 for n,s,v in ss:
  for alt in ('BASE','PROJETO') if include_base else ('PROJETO',):
   rr=[r for r in s['matched'][kind] if r['secao']==sec and r['alternativa']==alt and r['indicador']==metric and (cls=='Média simples' or r['classe']==cls)]
   if not rr:continue # new construction has no BASE curve
   ys=[sum(r[v] for r in rr if r['ano']==y)/sum(1 for r in rr if r['ano']==y) for y in c['years']]
   # Avoid overlapping duplicate Base curves, but never hide a genuinely changed Base.
   if alt=='BASE':
    orig=[r for r in c['matched'][kind] if r['secao']==sec and r['alternativa']=='BASE' and r['indicador']==metric and (cls=='Média simples' or r['classe']==cls)]
    baseline=[sum(r['original'] for r in orig if r['ano']==y)/sum(1 for r in orig if r['ano']==y) for y in c['years']]
    if n!='Original' and all(math.isclose(a,b,abs_tol=1e-9) for a,b in zip(ys,baseline)):continue
   name='Base original' if alt=='BASE' and n=='Original' else f'{alt.title()} · {n}'
   f.add_scatter(x=c['years'],y=ys,name=name,mode='lines+markers',line=dict(color=COLORS['Base'] if alt=='BASE' and n=='Original' else COLORS[n],dash='dot' if alt=='BASE' else 'solid',width=2.7),marker=dict(size=6),hovertemplate='%{y:,.3f}<extra>%{fullData.name}</extra>')
 f.update_layout(hovermode='x unified',height=380);f.update_xaxes(type='linear',dtick=max(1,math.ceil(len(c['years'])/16)))
 return f

def base_checks(c):
 result=[]
 for k in ('agency','speed','ruc'):
  rr=[r for r in c['matched'][k] if r['alternativa']=='BASE'];changed=sum(not math.isclose(r['original'],r['retificado'],rel_tol=1e-10,abs_tol=1e-8) for r in rr);result.append({'Relatório':k,'Registros comparados':len(rr),'Registros divergentes':changed,'Resultado':'Idênticos na tolerância' if not changed else 'Há diferenças'})
 return result

def plot(st,f,key):st.plotly_chart(f,use_container_width=True,key=key,theme=None,config={'displaylogo':False,'responsive':True,'toImageButtonOptions':{'format':'png','scale':2,'filename':'aba10_'+key}})

def styled_table(st,rows):
 import pandas as pd
 df=pd.DataFrame(rows);st.dataframe(df,hide_index=True,use_container_width=True)

def summary_rows(c,h,sec='TOTAL'):
 ss=scenarios(c,h)
 return [{'Indicador':METRICS[k],**{n:money(total(s,v,k,sec)) for n,s,v in ss},'Δ atual × original':money(total(c,'retificado',k,sec)-total(c,'original',k,sec),True)} for k in ('capital_projeto','voc_savings','time_savings','maintenance_savings','outros_beneficios','net','vpl_estimado')]

def render(st,c,h,scope):
 st.markdown('### Painel executivo | Resultados HDM-4')
 st.caption(f"{c['study']} · {c['years'][0]}–{c['years'][-1]} · {sum(c['sections'].values()):.2f} km · desconto {fmt(c['discount'])}% a.a.")
 st.caption('Cenário de sensibilidade: '+c.get('sensitivity','não registrado no ZIP legado'))
 ss=scenarios(c,h)
 cols=st.columns(len(ss))
 for col,(n,s,v) in zip(cols,ss):
  with col:
   with st.container(border=True):
    net=total(s,v,'net');pv=total(s,v,'vpl_estimado')
    st.markdown(f'<div style="font-size:15px;font-weight:650;color:{COLORS[n]}">{escape(n)}</div><div style="font-size:12px;color:#64748b">{escape(s["dates"][0 if v=="original" else 1])}</div><div style="font-size:28px;font-weight:700;color:{GREEN if net>=0 else RED};margin-top:14px">{money(net)}</div><div style="font-size:13px;color:#64748b">Benefício líquido não descontado</div><hr style="margin:16px 0;border:0;border-top:1px solid #dce4ed"><div style="font-size:13px;color:#64748b">VPL estimado</div><div style="font-size:23px;font-weight:650;color:{GREEN if pv>=0 else RED}">{money(pv)}</div><div style="font-size:12px;color:#64748b;margin-top:9px">Capital Projeto: {money(total(s,v,"capital_projeto"))}</div>',unsafe_allow_html=True)
 col1,col2=st.columns(2)
 delta=total(c,'retificado','vpl_estimado')-total(c,'original','vpl_estimado');original=total(c,'original','vpl_estimado')
 col1.metric('Δ VPL atual × original',money(delta,True),f'{fmt(100*delta/original)}% sobre VPL original' if original>0 else 'Variação percentual omitida (base não positiva)',delta_color='off')
 ref=h or c;ver='retificado' if h else 'original';col2.metric('Δ benefício líquido '+('atual × histórico' if h else 'atual × original'),money(total(c,'retificado','net')-total(ref,ver,'net'),True))
 for flag in c['flags']:st.warning(flag)
 if h:
  for flag in h['flags']:st.caption('Histórico: '+flag)
 st.caption('VPL estimado a partir dos fluxos não descontados; primeiro ano t=0. Não substitui o indicador oficial.')
 tabs=st.tabs(['Visão geral','Economia e investimentos','Integridade da Base','Desempenho operacional','Auditoria e exportação'])
 with tabs[0]:
  plot(st,group_chart(c,h,['net','vpl_estimado'],'Comparação dos cenários'),scope+'_overview');styled_table(st,summary_rows(c,h))
  plot(st,annual_chart(c,h,'net'),scope+'_net');plot(st,section_chart(c,h),scope+'_section')
  styled_table(st,[{'Seção':sec,**{n:money(total(s,v,'vpl_estimado',sec)) for n,s,v in ss}} for sec in [*c['sections'],'TOTAL']])
 with tabs[1]:
  sec=st.selectbox('Seção — análise econômica',['TOTAL',*c['sections']],key=scope+'_econsec');plot(st,annual_chart(c,h,'capital_projeto',sec,True),scope+'_capital')
  st.markdown('#### Cronograma de capital observado por seção');styled_table(st,capital_schedule(c));st.caption('Primeiro e último anos com capital positivo no relatório; não equivalem necessariamente às datas contratuais.')
  plot(st,group_chart(c,h,['voc_savings','time_savings','maintenance_savings','outros_beneficios'],'Componentes dos benefícios',sec),scope+'_benefits');plot(st,waterfall(c,sec),scope+'_waterfall')
  metric=st.selectbox('Série anual detalhada',['net',*[k for k in METRICS if k!='net']],format_func=METRICS.get,key=scope+'_metric');plot(st,annual_chart(c,h,metric,sec),scope+'_detail')
  series={n:annual(s,v,metric,sec) for n,s,v in ss};styled_table(st,[{'Ano':y,**{n:money(vals[i]) for n,vals in series.items()}} for i,y in enumerate(c['years'])]+[{'Ano':'TOTAL',**{n:money(sum(vals)) for n,vals in series.items()}}])
 with tabs[2]:
  st.markdown('#### A alternativa Base foi preservada?');styled_table(st,base_checks(c));st.caption('Comparação de registros originais e retificados, não validação de causalidade ou de volumes.')
  sec=st.selectbox('Seção — custos da Base',['TOTAL',*c['sections']],key=scope+'_basesec');plot(st,base_chart(c,h,'voc_base',sec),scope+'_basevoc');plot(st,base_chart(c,h,'tempo_base',sec),scope+'_basetime');plot(st,annual_chart(c,h,'voc_base',sec),scope+'_baseannual')
 with tabs[3]:
  cols=st.columns(2);metric=cols[0].selectbox('Indicador',list(UNITS),format_func=UNITS.get,key=scope+'_unitmetric');cls=cols[1].selectbox('Categoria',['Média simples',*sorted(CLASSES)],key=scope+'_class');include=st.checkbox('Incluir alternativa Base',True,key=scope+'_include');selected=st.multiselect('Seções',list(c['sections']),default=list(c['sections']),key=scope+'_sections')
  if cls=='Média simples':st.caption('Média aritmética das quatro categorias, sem ponderação de tráfego; não é média da frota.')
  for sec in selected:plot(st,unit_chart(c,h,sec,cls,metric,include),scope+'_unit_'+sec)
  st.caption('Bases numericamente coincidentes são sobrepostas em uma única curva. Curvas divergentes permanecem visíveis.')
  kind='speed' if metric=='velocidade' else 'ruc';styled_table(st,[r for r in c['matched'][kind] if r['secao'] in selected and r['indicador']==metric and (cls=='Média simples' or r['classe']==cls)])
 with tabs[4]:
  st.caption('ZIP de resultados reaberto: verifica consistência interna, mas não revalida os XLS originais.' if c.get('package_sha256') else 'Relatórios XLS processados pelo núcleo original.')
  st.json({'study':c['study'],'dates':c['dates'],'years':c['years'],'sections':c['sections'],'discount':c['discount'],'sensitivity':c.get('sensitivity','não registrado no ZIP legado'),'flags':c['flags'],'sources':c['sources']},expanded=False)
  st.download_button('Baixar comparação principal e auditoria (.zip)',export_comparison({k:v for k,v in c.items() if k!='package_sha256'}),file_name='aba10_HDM4_comparacao_resultados_v1781.zip',mime='application/zip',key=scope+'_pairzip')
  st.download_button('Baixar painel interativo (.html)',html_report(c,h),file_name='aba10_HDM4_dashboard_v1781.html',mime='text/html',key=scope+'_html')
  if h:st.caption('O HTML inclui o histórico; o ZIP principal preserva o formato de dois cenários da v1.5.0.')

def html_report(c,h=None):
 """Portable offline interactive charts, same full-horizon metrics as dashboard."""
 ss=scenarios(c,h);figs=[group_chart(c,h,['net','vpl_estimado'],'Comparação dos cenários'),annual_chart(c,h,'net'),section_chart(c,h),annual_chart(c,h,'capital_projeto',bar=True),group_chart(c,h,['voc_savings','time_savings','maintenance_savings'],'Componentes dos benefícios'),waterfall(c),base_chart(c,h),base_chart(c,h,'tempo_base'),*[unit_chart(c,h,sec,'Média simples','velocidade') for sec in c['sections']]]
 cards=''.join(f'<div class="kpi"><small>{escape(n)} · {escape(s["dates"][0 if v=="original" else 1])}</small><h2 style="color:{GREEN if total(s,v,"net")>=0 else RED}">{money(total(s,v,"net"))}</h2><p>Benefício líquido</p><hr><p>VPL estimado</p><strong>{money(total(s,v,"vpl_estimado"))}</strong></div>' for n,s,v in ss)
 rows=summary_rows(c,h);heads=''.join('<th>'+escape(k)+'</th>' for k in rows[0]);body=''.join('<tr>'+''.join('<td>'+escape(str(v))+'</td>' for v in r.values())+'</tr>' for r in rows)
 annualrows=''.join('<tr><td>'+str(y)+'</td>'+''.join('<td>'+money(annual(s,v,'net')[i])+'</td>' for n,s,v in ss)+'</tr>' for i,y in enumerate(c['years']))
 annualtable='<table><thead><tr><th>Ano</th>'+''.join('<th>'+escape(n)+'</th>' for n,_,_ in ss)+'</tr></thead><tbody>'+annualrows+'</tbody></table>'
 sched=capital_schedule(c);schedtable='<table><thead><tr>'+''.join('<th>'+escape(k)+'</th>' for k in sched[0])+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+escape(str(v))+'</td>' for v in r.values())+'</tr>' for r in sched)+'</tbody></table>'
 alerts=''.join('<p>'+escape(n+': '+str(a))+'</p>' for n,s,v in ss if n!='Original' for a in s['flags'])
 plots=''.join('<section>'+f.to_html(full_html=False,include_plotlyjs=True if i==0 else False,config={'displaylogo':False,'responsive':True,'toImageButtonOptions':{'scale':2}})+'</section>' for i,f in enumerate(figs))
 return '<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>HDM-4 | Comparação</title><style>body{margin:0;background:#f2f5f9;color:#263548;font:15px Arial,sans-serif}main{max-width:1120px;margin:auto;padding:32px}h1{font-size:30px;margin:8px 0}.tag{color:#087f74;font-weight:700;letter-spacing:1.4px;font-size:12px}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:14px}.kpi,section{background:#fff;border:1px solid #dce4ed;border-radius:14px;padding:18px;margin:14px 0}.kpi h2{font-size:27px;margin:14px 0 4px}.kpi p{color:#64748b}small{color:#64748b}hr{border:0;border-top:1px solid #e2e8f0}table{width:100%;border-collapse:collapse;font-size:14px}td,th{padding:10px;border-bottom:1px solid #e2e8f0;text-align:right}td:first-child,th:first-child{text-align:left}.note{color:#64748b;line-height:1.6}@media(max-width:650px){main{padding:12px}section{padding:8px;overflow:auto}}</style><main><div class="tag">HDM-4 / INTELIGÊNCIA DE RESULTADOS / V1.7.8.1</div><h1>Comparação de estudos</h1><p>'+escape(c['study'])+'</p><p class="note">Cenário de sensibilidade: '+escape(c.get('sensitivity','não registrado no ZIP legado'))+'</p><p class="note">Horizonte '+str(c['years'][0])+'–'+str(c['years'][-1])+' | taxa de desconto '+fmt(c['discount'])+'% a.a. | valores monetários em R$ milhões.</p><div class="grid">'+cards+'</div><section><h2>Resumo econômico</h2><table><thead><tr>'+heads+'</tr></thead><tbody>'+body+'</tbody></table>'+alerts+'</section><section><h2>Cronograma de capital observado por seção</h2>'+schedtable+'<p class="note">Primeiro e último anos de capital positivo; não equivalem necessariamente a datas contratuais.</p></section>'+plots+'<section><h2>Benefício líquido anual</h2>'+annualtable+'</section><p class="note">VPL estimado: primeiro ano t=0; não substitui indicador oficial HDM-4. Velocidade: média simples das quatro categorias, sem ponderação. A ausência de alertas não implica aprovação técnica.</p></main></html>'

def show_dashboard(st,scope='standalone',code=None):
 if code:st.session_state.pop(session_key(code),None)
 st.subheader('10 — Comparar resultados originais e retificados')
 st.caption('Painel interativo • resultados econômicos, integridade da Base e desempenho operacional • somente leitura')
 source=st.radio('Origem da comparação',['Importar relatórios XLS','Reabrir ZIP da aba 10'],horizontal=True,key=scope+'_source151')
 try:
  if source=='Reabrir ZIP da aba 10':
   f=st.file_uploader('Pacote de comparação principal — original × retificado atual',type=['zip'],key=scope+'_reopen151');
   if not f:return
   c=load_package(f.getvalue())
  else:
   batches={}
   with st.expander('Relatórios de entrada — quatro arquivos de cada estudo',expanded=True):
    for col,v in zip(st.columns(2),('original','retificado')):
     with col:
      st.markdown('**'+v.capitalize()+'**');batches[v]={}
      for kind,title in KINDS.items():
       f=st.file_uploader(title,type=['xls'],key=f'{scope}_151_{v}_{kind}')
       if f:batches[v][kind]=f
    allow_old=st.checkbox('Confirmo que o sufixo terminal old no nome do estudo original é apenas uma renomeação (mesma variante).',key=scope+'_old177')
   discount=st.number_input('Taxa de desconto para VPL estimado (%)',0.,100.,12.,.5,key=scope+'_discount151')
   if any(len(b)!=4 for b in batches.values()):st.info('Complete os oito relatórios ou reabra um ZIP da aba 10.');return
   parsed={v:{} for v in batches};diagnostic=[];errors=[]
   for v,b in batches.items():
    for k,f in b.items():
     try:
      r={**parse_xls(f.getvalue(),k),'filename':f.name};parsed[v][k]=r
      diagnostic.append({'lote':v,'arquivo':f.name,'estudo':r['study'],'data':r['date'],'cenário':r['sensitivity'],'horizonte':f"{r['years'][0]}–{r['years'][-1]}",'seções':len(r['lengths']),'km':sum(r['lengths'].values()),'sha256':r['sha256'],'situação':'Lido'})
     except Exception as e:
      diagnostic.append({'lote':v,'arquivo':f.name,'situação':str(e)});errors.append(f'{v} / {f.name}: {e}')
   with st.expander('Diagnóstico dos oito relatórios',expanded=bool(errors)):
    st.dataframe(diagnostic,hide_index=True,use_container_width=True)
   if errors:
    for e in errors:st.error(e)
    return
   c=compare(parsed['original'],parsed['retificado'],discount,allow_old_suffix=allow_old)
  if code:
   from logical import check_study
   check_study(c,code)
   st.session_state[session_key(code)]=export_comparison({k:v for k,v in c.items() if k!='package_sha256'})
  st.caption('Identificador da comparação: '+comparison_id(c))
  with st.expander('Identificação dos oito relatórios (SHA-256)',expanded=False):st.dataframe(provenance(c),hide_index=True,use_container_width=True)
  ids=numeric_identity(c);st.dataframe(ids,hide_index=True,use_container_width=True)
  if not any(x['divergentes'] for x in ids):st.warning('Todos os valores comparados são idênticos na tolerância. Confira se os lotes representam execuções independentes.')
  h=None
  with st.expander('Adicionar terceira simulação histórica (opcional)'):
   f=st.file_uploader('ZIP de comparação anterior com o mesmo estudo original',type=['zip'],key=scope+'_history151')
   if f:
    try:h=compatible_history(c,load_package(f.getvalue()));st.success('Histórico compatível com o lote original.')
    except Exception as e:st.warning('Histórico não incluído: '+str(e))
  render(st,c,h,scope+'_151')
 except Exception as e:st.error('Comparação bloqueada: '+str(e))
