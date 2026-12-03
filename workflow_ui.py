"""Shared presentation of annual series and schedule evidence across project profiles."""
def show_traffic_series(st,series,key):
 sections=list(dict.fromkeys(r['secao'] for r in series))
 if not sections:st.info('Sem série anual de tráfego disponível.');return
 sec=st.selectbox('Seção para gráfico',sections,key='traf_section_'+key)
 classes=list(dict.fromkeys(r['classe'] for r in series));cls=st.selectbox('Categoria para gráfico',['Todas',*classes],key='traf_class_'+key)
 years=sorted({r['ano'] for r in series});chart=[]
 for y in years:
  rr=[r for r in series if r['ano']==y and r['secao']==sec and (cls=='Todas' or r['classe']==cls)]
  chart.append({'ano':y,'Base':sum(r['vmd_base'] for r in rr),'Projeto':sum(r['vmd_projeto'] for r in rr)})
 st.line_chart(chart,x='ano',y=['Base','Projeto'])
 st.caption('VMD (veículos/dia) da seção selecionada. As seções não são somadas como fluxo único da rodovia.')
 with st.expander('Série anual completa — Base e Projeto',expanded=False):st.dataframe(series,hide_index=True,use_container_width=True)

def show_schedule_header(st):
 st.subheader('Diagnóstico do cronograma')
 st.write('Ano de conclusão: 2026 | início dos efeitos: 2027')
 st.caption('Distribuição uniforme, com ajuste residual para totalizar 100%. Ano do contrato SICOP não é assumido como ano do Improvement.')

def show_schedule_evidence(st,rows):
 st.caption('Anos com capital positivo por seção. O relatório agregado não comprova o início individual de cada padrão de intervenção.')
 st.dataframe(rows,hide_index=True,use_container_width=True)
