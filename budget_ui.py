"""Interface comum de diagnóstico e retificação orçamentária, independente do contrato."""
import io, json, csv, zipfile
from budget import prepare_budget, export_budget
from core import reconcile,sha
from budget_mapping import MappingRequired, mapped_rows

def brl(v):return 'R$ '+f'{v:,.2f}'.replace(',','_').replace('.',',').replace('_','.')

def csv_bytes(rows):
 if not rows:return b''
 buf=io.StringIO();w=csv.DictWriter(buf,fieldnames=list(rows[0]),delimiter=';');w.writeheader();w.writerows(rows);return buf.getvalue().encode('utf-8-sig')

def make_budget_package(name, result, audit, mapped):
 # Stable ZIP bytes across Streamlit reruns. ZIP metadata is not the execution date;
 # provenance (measurement date and SHA-256) remains in the audit JSON.
 out=io.BytesIO()
 with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
  for filename,data in ((name,result),('auditoria_orcamento.json',json.dumps(audit,ensure_ascii=False,indent=2)),('grupos_retificados.csv',csv_bytes(mapped))):
   entry=zipfile.ZipInfo(filename,date_time=(1980,1,1,0,0,0))
   entry.compress_type=zipfile.ZIP_DEFLATED
   z.writestr(entry,data)
 return out.getvalue()

def show_budget_diagnostic(st,p,m,code,blockers=()):
 st.subheader('Diagnóstico do orçamento')
 if blockers:
  for reason in blockers:st.error(reason)
 if not p or not m:return False
 rows,missing=reconcile(p,m)
 x,y=st.columns(2);x.metric('Acumulado da obra',brl(m['total']));y.metric('Orçamento original da obra',brl(sum(r['original'] for r in p['budget'])))
 st.write('Contrato:',m['contract'],'| Medição:',m['measurement'],'| Data:',m['date'])
 st.dataframe(rows,use_container_width=True,hide_index=True)
 if missing:st.warning('Grupos originais sem correspondência: '+str(missing))
 if any(r['original'] is None for r in rows):st.warning('Há grupo novo sem célula equivalente. Não será descartado ou incorporado automaticamente.')
 st.write('Extensão original do cálculo:',round(p['length'],3),'km | SICOP:',m['length'],'km')
 if abs(p['length']-m['length'])>.001:st.warning('Extensões divergentes. Confirme a abrangência do contrato e da rede; extensão original preservada na prévia.')
 if m.get('execucao_fisica_pct') is not None or m.get('execucao_financeira_pct') is not None:st.write('Execução física (%):',m.get('execucao_fisica_pct'),'| Execução financeira (%):',m.get('execucao_financeira_pct'))
 if m.get('obra_finalizada'):st.info('SICOP indica obra finalizada. Conclusão física não equivale à medição financeira final.')
 if not m['final']:st.warning('Relatório sem indicação MEDIÇÃO FINAL. Confirme encerramento e existência de outros contratos.')
 st.write('Supervisão original:',p['supervision_original'],'| fator:',p['supervision_factor'])
 st.info('A medição de obra não substitui a medição de supervisão. Custos globais finais permanecem pendentes.')
 try:
  _,summary=prepare_budget(p,m,code)
  with st.expander('Memória de cálculo do orçamento',expanded=False):st.write(summary)
 except MappingRequired as e:
  st.warning(str(e)+' Resolva os grupos na aba 06 — Conciliação dinâmica.');return not blockers
 except Exception as e:st.error('Conciliação do orçamento: '+str(e));return False
 if blockers:return False
 st.success('Estrutura e conciliação do orçamento aprovadas. As confirmações de escopo, referência monetária, grupos e exportação estão na aba 06. Não há outra confirmação nesta aba.')
 return True

def show_mapping(st,p,m,code,key):
 """Return explicit mapping or None until every source and target is resolved."""
 rows,missing=reconcile(p,m); orig={r['celula']:r for r in p['budget']}
 st.subheader('Conciliação dinâmica dos grupos orçamentários')
 st.warning('Nenhum grupo ausente é zerado ou incorporado automaticamente. Se houver material discriminado, use os valores medidos. Rateio proporcional é estimativa, não medição analítica.')
 if len({str(r['codigo']) for r in rows})!=len(rows) or any(r['acumulado']<0 for r in rows):st.error('Códigos duplicados ou valores negativos na medição; confira o documento.');return None
 if code=='B3_SC-492' and missing:st.info('Romelândia: se confirmada a incorporação dos quatro materiais asfálticos, expanda o grupo 2 — Pavimentação e selecione também as quatro células correspondentes (RR, EAI, AMP e AB). Escolha valores discriminados ou rateio estimado. Não selecione zero se o material foi executado.')
 st.caption('Destinos são linhas existentes da planilha original. Grupos realmente novos, sem equivalência técnica, exigem mapeamento seguro do layout e fator antes de inserir linhas.')
 st.dataframe([{'célula':k,'grupo original':r['grupo'],'valor original':r['original'],'fator':r['fator']} for k,r in orig.items()],hide_index=True,use_container_width=True)
 def label(k):return k+' — '+orig[k]['grupo']
 rules={}; used=set()
 for r in rows:
  c=str(r['codigo']); base=[r['celula']] if r['celula'] in orig else []
  with st.expander(c+' — '+r['grupo']+' | '+brl(r['acumulado']),expanded=not bool(base) or (code=='B3_SC-492' and c=='2' and bool(missing))):
   targets=st.multiselect('Grupos de destino no orçamento original',list(orig),default=base,format_func=label,key='dst_'+key+'_'+c)
   if not targets:continue
   used.update(targets)
   if len(targets)==1:rules[c]={'method':'direct','targets':targets};continue
   method=st.selectbox('Critério de distribuição',[None,'manual','proportional'],format_func=lambda v:{None:'Selecione o critério','manual':'Valores discriminados (R$)','proportional':'Rateio pelos valores originais — estimativa'}[v],key='method_'+key+'_'+c)
   if not method:continue
   rule={'method':method,'targets':targets}
   if method=='manual':
    rule['amounts']={k:st.number_input(label(k),min_value=0.0,max_value=float(r['acumulado']),value=0.0,step=0.01,format='%.2f',key='amount_'+key+'_'+c+'_'+k) for k in targets}
    st.caption('Saldo a distribuir: '+brl(r['acumulado']-sum(rule['amounts'].values())))
   else:st.warning('Estimativa: o total medido será distribuído na proporção dos valores originais (antes do fator), preservando os fatores individuais. Confirme a hipótese documentalmente.')
   rules[c]=rule
 unused=[k for k in orig if k not in used]
 zero=st.multiselect('Grupos originais comprovadamente sem execução — zerar',unused,default=[],format_func=label,key='zero_'+key)
 config={'sources':rules,'zero_cells':zero}
 try:
  mapped=mapped_rows(p,m,config)
 except Exception as e:st.warning('Conciliação pendente: '+str(e));return None
 st.success('Todos os grupos tratados; total conciliado com o SICOP: '+brl(m['total']))
 st.dataframe([{'destino':r['celula'],'grupo':r['grupo'],'medido alocado':r['acumulado'],'tratamento':r['conciliacao']} for r in mapped],hide_index=True,use_container_width=True)
 if any(r['method']=='proportional' for r in rules.values()):st.warning('Rateio estimado: saída obrigatoriamente preliminar. Substitua pelos valores discriminados quando disponíveis.')
 return config

def show_budget_retification(st,p,m,code,original,key=None,blockers=()):
 if blockers or not p or not m or original is None:
  st.subheader('Retificação do orçamento')
  for reason in blockers or ['Insumos de orçamento não validados. Confira a aba 02.']:st.error(reason)
  return None
 st.subheader('Retificação do orçamento — '+p['project'])
 st.info('Gera uma cópia do Excel original com a aba Orçamento atualizada. Não altera tráfego, Improvements, MDBs ou Quadros Lógicos. Utilize apenas as planilhas originais como entrada.')
 scopekey=(key or code)+'_'+p['hashes']['workbook']+'_'+m['sha256']
 config=None
 try:prepare_budget(p,m,code)
 except MappingRequired:
  config=show_mapping(st,p,m,code,scopekey)
  if config is None:return None
  scopekey+='_'+sha(json.dumps(config,sort_keys=True).encode())
 except Exception as e:st.error('Orçamento: '+str(e));return None
 st.write('Contrato:',m['contract'],'| Medição:',m['measurement'],'| Data:',m['date'])
 st.write('Extensão de cálculo:',round(p['length'],3),'km | Extensão SICOP:',m['length'],'km')
 if not m['final']:st.warning('Medição não identificada como final. Mesmo após confirmação, a exportação será preliminar. Confirme se não existem outros contratos ou valores referentes à variante em análise.')
 if abs(p['length']-m['length'])>.001:st.warning('A extensão do SICOP é diferente da extensão modelada. Nenhuma alteração de extensão será efetuada. Valide se o custo acumulado é integralmente aplicável ao trecho modelado.')
 scope=st.checkbox('Confirmo que o valor acumulado desta medição se aplica à variante e à extensão original da modelagem, para a finalidade desta retificação.',key='scope_'+scopekey)
 ref=st.checkbox('Confirmo que a referência monetária dos valores acumulados é compatível com os fatores da planilha original (sem somar reajustes automaticamente).',key='ref_'+scopekey)
 if code=='SC-110' and config is None:
  st.write('Serviços Diversos: será criada linha própria 15; o total passa à linha 16, sem deslocar a supervisão. Fator de referência proposto: 1,00, sujeito à sua confirmação.')
 mapping=st.checkbox('Aprovo a correspondência dos grupos e os fatores de referência financeira apresentados abaixo, inclusive eventual grupo novo.',key='map_'+scopekey)
 mode_sup=st.radio('Tratamento da supervisão',['Manter valor original — provisório','Informar valor acumulado medido'],key='supmode_'+scopekey)
 sup=None; fonte=''; sup_ok=True
 if mode_sup.startswith('Informar'):
  sup=st.number_input('Valor acumulado de supervisão (R$), antes do fator original',min_value=0.0,value=float(p['supervision_original']),step=100.0,format='%.2f',key='supval_'+scopekey)
  fonte='Valor informado pelo operador; comprovação documental pendente.'
  sup_ok=bool(fonte.strip())
 else:st.warning('A supervisão original permanece provisória. O custo global não será considerado definitivo.')
 try:
  mapped,summary=prepare_budget(p,m,code,sup,config)
  st.dataframe([{k:r[k] for k in ['codigo','grupo','original','acumulado','destino','fator_aplicado','financeiro']} for r in mapped],hide_index=True,use_container_width=True)
  st.caption(('Para Pomerode, C15 é a nova linha de Serviços Diversos, não o total. ' if code=='SC-110' and config is None else '')+'Os valores unitários usam a extensão original.')
  st.table([{'Indicador':k,'Valor':brl(summary[v])} for k,v in [('Custo financeiro da obra','obra_financeiro'),('Custo financeiro da obra por km','obra_financeiro_km'),('Custo econômico da obra por km','obra_economico_km'),('Supervisão na referência HDM','supervisao_financeiro'),('Custo financeiro global','global_financeiro'),('Custo financeiro global por km','global_financeiro_km'),('Custo econômico global','global_economico'),('Custo econômico global por km','global_economico_km')]])
  st.caption('Fator econômico original: 80%. Fator de supervisão original: '+f"{summary['supervisao_fator']:.9f}")
  exportok=st.checkbox('Autorizo a geração de uma cópia para conferência, sem substituir nenhum arquivo original. Reconheço as pendências apresentadas.',key='exp_'+scopekey+'_'+str(sup)+'_'+fonte)
  if scope and ref and mapping and exportok and sup_ok:
   result,audit=export_budget(original,p,m,code,sup,{'escopo':scope,'referencia_monetaria':ref,'mapeamento':mapping,'exportacao':exportok,'fonte_supervisao':fonte or 'Valor original provisório',**({'conciliacao':config} if config is not None else {})})
   is_pre=audit['status']=='ORCAMENTO_PRELIMINAR'
   suffix='PRELIMINAR' if is_pre else 'PARA_CONFERENCIA'
   name=f'{code}_Dados_de_Projeto_HDM_Orcamento_{suffix}.xlsx'
   st.success('Cópia gerada e totais conciliados. Abra no Excel, confira as fórmulas e salve após o recálculo.')
   st.download_button('Baixar planilha de orçamento retificada (.xlsx)',result,file_name="aba6_"+name,mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',key='xlsx_'+scopekey)
   package=make_budget_package(name,result,audit,mapped)
   st.download_button('Baixar pacote de retificação do orçamento (.zip)',package,file_name=f'aba6_{code}_orcamento_{suffix}.zip',mime='application/zip',key='package_'+scopekey)
   return result,audit,csv_bytes(mapped),package
  else:st.info('A exportação exige as quatro confirmações. A supervisão informada manualmente permanece sujeita à comprovação documental.')
 except Exception as e:st.error('Não foi possível preparar/exportar o orçamento: '+str(e))

 return None
