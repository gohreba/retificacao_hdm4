"""Interface comum de diagnóstico e retificação orçamentária, independente do contrato."""
import io, json, csv, zipfile
from budget import prepare_budget, export_budget
from core import reconcile

def brl(v):return 'R$ '+f'{v:,.2f}'.replace(',','_').replace('.',',').replace('_','.')

def csv_bytes(rows):
 if not rows:return b''
 buf=io.StringIO();w=csv.DictWriter(buf,fieldnames=list(rows[0]),delimiter=';');w.writeheader();w.writerows(rows);return buf.getvalue().encode('utf-8-sig')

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
 if not m['final']:st.warning('Relatório sem indicação MEDIÇÃO FINAL. Confirme encerramento e existência de outros contratos.')
 st.write('Supervisão original:',p['supervision_original'],'| fator:',p['supervision_factor'])
 st.info('A medição de obra não substitui a medição de supervisão. Custos globais finais permanecem pendentes.')
 try:
  _,summary=prepare_budget(p,m,code)
  with st.expander('Memória de cálculo do orçamento',expanded=False):st.write(summary)
 except Exception as e:st.error('Conciliação do orçamento: '+str(e));return False
 if blockers:return False
 st.success('Estrutura e conciliação do orçamento aprovadas. As confirmações de escopo, referência monetária, grupos e exportação estão na aba 06. Não há outra confirmação nesta aba.')
 return True

def show_budget_retification(st,p,m,code,original,key=None,blockers=()):
 if blockers or not p or not m or original is None:
  st.subheader('Retificação do orçamento')
  for reason in blockers or ['Insumos de orçamento não validados. Confira a aba 02.']:st.error(reason)
  return None
 st.subheader('Retificação do orçamento — '+p['project'])
 st.info('Gera uma cópia do Excel original com a aba Orçamento atualizada. Não altera tráfego, Improvements, MDBs ou Quadros Lógicos. Utilize apenas as planilhas originais como entrada.')
 scopekey=key or code+'_'+p['hashes']['workbook']+'_'+m['sha256']
 st.write('Contrato:',m['contract'],'| Medição:',m['measurement'],'| Data:',m['date'])
 st.write('Extensão de cálculo:',round(p['length'],3),'km | Extensão SICOP:',m['length'],'km')
 if not m['final']:st.warning('Medição não identificada como final. Mesmo após confirmação, a exportação será preliminar. Confirme se não existem outros contratos ou valores referentes à variante SEM RECAPE.')
 if abs(p['length']-m['length'])>.001:st.warning('A extensão do SICOP é diferente da extensão modelada. Nenhuma alteração de extensão será efetuada. Valide se o custo acumulado é integralmente aplicável ao trecho modelado.')
 scope=st.checkbox('Confirmo que o valor acumulado desta medição se aplica à variante e à extensão original da modelagem, para a finalidade desta retificação.',key='scope_'+scopekey)
 ref=st.checkbox('Confirmo que a referência monetária dos valores acumulados é compatível com os fatores da planilha original (sem somar reajustes automaticamente).',key='ref_'+scopekey)
 if code=='SC-110':
  st.write('Serviços Diversos: será criada linha própria 15; o total passa à linha 16, sem deslocar a supervisão. Fator de referência proposto: 1,00, sujeito à sua confirmação.')
 mapping=st.checkbox('Aprovo a correspondência dos grupos e os fatores de referência financeira apresentados abaixo, inclusive eventual grupo novo.',key='map_'+scopekey)
 mode_sup=st.radio('Tratamento da supervisão',['Manter valor original — provisório','Informar valor acumulado medido'],key='supmode_'+scopekey)
 sup=None; fonte=''; sup_ok=True
 if mode_sup.startswith('Informar'):
  sup=st.number_input('Valor acumulado de supervisão (R$), antes do fator original',min_value=0.0,value=float(p['supervision_original']),step=100.0,format='%.2f',key='supval_'+scopekey)
  fonte=st.text_input('Fonte: contrato, medição e data da supervisão',key='supsource_'+scopekey)
  sup_ok=bool(fonte.strip())
 else:st.warning('A supervisão original permanece provisória. O custo global não será considerado definitivo.')
 try:
  mapped,summary=prepare_budget(p,m,code,sup)
  st.dataframe([{k:r[k] for k in ['codigo','grupo','original','acumulado','destino','fator_aplicado','financeiro']} for r in mapped],hide_index=True,use_container_width=True)
  st.caption(('Para Pomerode, C15 é a nova linha de Serviços Diversos, não o total. ' if code=='SC-110' else '')+'Os valores unitários usam a extensão original.')
  st.table([{'Indicador':k,'Valor':brl(summary[v])} for k,v in [('Custo financeiro da obra','obra_financeiro'),('Custo financeiro da obra por km','obra_financeiro_km'),('Custo econômico da obra por km','obra_economico_km'),('Supervisão na referência HDM','supervisao_financeiro'),('Custo financeiro global','global_financeiro'),('Custo financeiro global por km','global_financeiro_km'),('Custo econômico global','global_economico'),('Custo econômico global por km','global_economico_km')]])
  st.caption('Fator econômico original: 80%. Fator de supervisão original: '+f"{summary['supervisao_fator']:.9f}")
  exportok=st.checkbox('Autorizo a geração de uma cópia para conferência, sem substituir nenhum arquivo original. Reconheço as pendências apresentadas.',key='exp_'+scopekey+'_'+str(sup)+'_'+fonte)
  if scope and ref and mapping and exportok and sup_ok:
   result,audit=export_budget(original,p,m,code,sup,{'escopo':scope,'referencia_monetaria':ref,'mapeamento':mapping,'exportacao':exportok,'fonte_supervisao':fonte or 'Valor original provisório'})
   is_pre=audit['status']=='ORCAMENTO_PRELIMINAR'
   suffix='PRELIMINAR' if is_pre else 'PARA_CONFERENCIA'
   name=f'{code}_Dados_de_Projeto_HDM_Orcamento_{suffix}.xlsx'
   st.success('Cópia gerada e totais conciliados. Abra no Excel, confira as fórmulas e salve após o recálculo.')
   st.download_button('Baixar planilha de orçamento retificada (.xlsx)',result,file_name="aba6_"+name,mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',key='xlsx_'+scopekey)
   package=io.BytesIO()
   with zipfile.ZipFile(package,'w',zipfile.ZIP_DEFLATED) as output:
    output.writestr(name,result);output.writestr('auditoria_orcamento.json',json.dumps(audit,ensure_ascii=False,indent=2));output.writestr('grupos_retificados.csv',csv_bytes(mapped))
   st.download_button('Baixar pacote de retificação do orçamento (.zip)',package.getvalue(),file_name=f'aba6_{code}_orcamento_{suffix}.zip',mime='application/zip',key='package_'+scopekey)
   return result,audit,csv_bytes(mapped),package.getvalue()
  else:st.info('A exportação exige as quatro confirmações e, se informada supervisão medida, sua fonte documental.')
 except Exception as e:st.error('Não foi possível preparar/exportar o orçamento: '+str(e))

 return None
