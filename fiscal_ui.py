"""ISS inputs: explicit approval, no compulsory narrative, no legal/fiscal assumptions."""
import json
from core import sha
from logical import csv_out
from fiscal import inspect_model,calculate,indicator_rows,historic_result,baseline_csv,measurement_hint,allocate_contracts

def show_iss(st,d,token,model_hash,measurement=None):
    try:model=inspect_model(d)
    except ValueError as e:
        st.warning('ISS pendente: '+str(e));return [],[],{'pendencia':str(e)}
    if model is None:return [],[],None
    current=[];project=[];audit={'modelo_sha256':model_hash,'modelo':model,'periodos':{}}
    with st.expander('Impacto fiscal — Arrecadação de ISS',expanded=False):
        st.caption('Indicador de impacto dos contratos. Não usa custos econômicos, fatores 0,8 ou vida útil de 10/20 anos. A coluna 2027 representa o total final dos contratos, não imposto anual de 2027.')
        for w in model['alertas']:st.warning(w)
        if model['municipios']:st.dataframe(model['municipios'],hide_index=True)
        if model['contratos']:st.dataframe(model['contratos'],hide_index=True)
        if model['rateios_auxiliares']:st.dataframe(model['rateios_auxiliares'],hide_index=True)
        hint=measurement_hint(measurement,model['contratos']);audit['medicao_sicop_referencia']=hint
        if hint:st.write('Medição SICOP vinculada (valor bruto acumulado, NÃO base tributável automática):',hint)
        st.caption('Alíquotas, rateios e valores históricos são sugestões do modelo. Informe a base tributável efetiva por município e contrato, ou o ISS documental. Não confundir retenção/recolhimento com previsão.')
        base=model['base_brl'];base_source='Modelo Excel '+model_hash+' | '+model['base_celula'];base_ok=base is not None and base>0
        base_mode=st.radio('Arrecadação BASE de referência',['Manter BASE histórica do Quadro Lógico','Importar CSV de receitas municipais'],key=token+'_base')
        if base_mode.startswith('Importar'):
            st.markdown('Utilize receitas de ISS dos municípios no período de referência comparável, obtidas no [SICONFI/FINBRA](https://siconfi.tesouro.gov.br/siconfi/index.jsf) ou fonte institucional. O CSV não é consulta automática.')
            st.download_button('Modelo CSV de receitas municipais',b'municipio;ano;iss_base_brl;fonte\n',file_name='modelo_receitas_iss.csv',key=token+'_base_model')
            f=st.file_uploader('CSV de receitas selecionadas (R$)',type='csv',key=token+'_base_csv');base_ok=False
            if f:
                try:
                    base,series=baseline_csv(f.getvalue());audit['receitas']=series;base_source=f.name+' | '+sha(f.getvalue());st.dataframe(series,hide_index=True)
                    base_ok=st.checkbox('Confirmo municípios, período e classificação de receita ISS da BASE importada. A BASE histórica não será alterada.',key=token+'_base_confirm_'+sha(f.getvalue()))
                except Exception as e:st.warning(str(e))
        if base is not None:st.metric('Arrecadação BASE (R$)',f'{base:,.2f}')
        audit['base_brl']=base;audit['base_fonte']=base_source
        if base_mode.startswith('Importar') and base_ok and base!=model['base_brl']:
            st.warning('BASE importada difere da referência histórica; variações novas terão outra BASE, registrada na auditoria. Não altera as colunas históricas.')
        for year,target in ((2026,current),(2027,project)):
            st.markdown('**'+('Situação Atual — 2026' if year==2026 else 'Situação PROJETO — 2027 (total final dos contratos)')+'**')
            modes=['Não calcular','Estimar por base tributável e alíquota','Informar ISS efetivamente recolhido']
            if year==2027:modes.append('Informar ISS final previsto (documental)')
            if year==2026 and model['historico_data'] and model['historico_data'].endswith('/2026'):modes.append('Reproduzir referência histórica de 2026')
            selected=st.selectbox('Método ISS '+str(year),modes,key=token+'_mode_'+str(year));result=None;reason='Insumos fiscais não informados.';source=base_source
            try:
                if selected=='Não calcular':pass
                elif selected.startswith('Reproduzir'):
                    require_same=base_mode.startswith('Manter') and base_ok
                    if not require_same:raise ValueError('Reprodução histórica exige a BASE histórica.')
                    candidate=historic_result(model);st.caption('Data da referência: '+model['historico_data']+'; valor do modelo, não revalidação fiscal.')
                    if st.checkbox('Manter explicitamente a referência histórica desta data em 2026',key=token+'_hist'):
                        result=candidate;source+=' | Situação ATUAL original em '+model['historico_data'];reason='Referência histórica preservada; não comprovante fiscal.'
                    else:reason='Reprodução histórica não aprovada.'
                else:
                    mode='estimado' if selected.startswith('Estimar') else 'previsto' if 'previsto' in selected else 'recolhido'
                    date=st.date_input('Data de referência do ISS '+str(year),value=None,key=token+'_date_'+str(year));st.caption('Preencha todas as linhas de todos os contratos. Zero somente se comprovado. Use uma linha por município e contrato; não repita o valor total em vários municípios.')
                    import pandas as pd
                    def edit(data,cols,key,numeric):
                        df=pd.DataFrame(data)
                        for k in numeric:
                            if k in df:df[k]=pd.to_numeric(df[k],errors='coerce')
                        return st.data_editor(df,num_rows='dynamic',hide_index=True,column_config=cols,key=key).to_dict('records')
                    def num(label,fmt='%.2f'):return st.column_config.NumberColumn(label,min_value=0,format=fmt,required=True)
                    textcol=lambda label:st.column_config.TextColumn(label,required=True)
                    allocation=None
                    use_rateio=mode=='estimado' and st.radio('Forma de entrada '+str(year),['Bases por município e contrato','Ratear total tributável por município'],key=token+'_method_'+str(year)).startswith('Ratear')
                    if use_rateio:
                        st.caption('Informe totais tributáveis, não custos econômicos. O rateio usa as participações aprovadas para todos os contratos; para distribuições distintas, use bases por município e contrato.')
                        municipalities=[{k:m[k] for k in ('municipio','participacao_pct','aliquota_obra_pct','aliquota_supervisao_pct')} for m in model['municipios']] or [{'municipio':'','participacao_pct':None,'aliquota_obra_pct':None,'aliquota_supervisao_pct':None}]
                        municipal=edit(municipalities,{'municipio':textcol('Município'),'participacao_pct':num('Participação (%)','%.6f'),'aliquota_obra_pct':num('Alíquota obra (%)','%.4f'),'aliquota_supervisao_pct':num('Alíquota supervisão (%)','%.4f')},token+'_mun_'+str(year),('participacao_pct','aliquota_obra_pct','aliquota_supervisao_pct'))
                        seed=st.checkbox('Sugerir valores contratuais históricos como bases tributáveis para estimativa (confirmar incidência e abrangência)',key=token+'_seed_'+str(year))
                        contracts=[{'contrato':c['contrato'],'tipo':'','base_total_brl':c['valor_referencia'] if seed else None} for c in model['contratos']] or [{'contrato':'','tipo':'','base_total_brl':None}]
                        if hint and st.checkbox('Sugerir acumulado bruto da medição SICOP como base tributável estimativa do contrato vinculado',key=token+'_sicop_'+str(year)):
                            import re
                            def normid(v):return re.sub(r'CT-0+','CT-',str(v).upper())
                            for c in contracts:
                                if normid(c['contrato'])==normid(hint['contract']):c['base_total_brl']=hint['total']
                        entered=edit(contracts,{'contrato':textcol('Contrato'),'tipo':st.column_config.SelectboxColumn('Tipo de contrato',options=['Obra','Supervisão'],required=True),'base_total_brl':num('Total tributável (R$)')},token+'_contracts_'+str(year)+'_'+str(seed)+'_'+sha(json.dumps(contracts,sort_keys=True).encode()),('base_total_brl',))
                        edited=allocate_contracts(entered,municipal);allocation={'contratos':entered,'municipios':municipal,'historico_sugerido':seed,'medicao_sicop_referencia':hint}
                    else:
                        defaults=[]
                        for m in model['municipios']:
                            for c in model['contratos'] or [{'contrato':''}]:
                                rate=m['aliquota_obra_pct'] if m['aliquota_obra_pct']==m['aliquota_supervisao_pct'] else None
                                defaults.append({'municipio':m['municipio'],'contrato':c['contrato'],**({'base_tributavel':None,'aliquota_pct':rate} if mode=='estimado' else {'iss_brl':None})})
                        if not defaults:defaults=[{'municipio':'','contrato':'',**({'base_tributavel':None,'aliquota_pct':None} if mode=='estimado' else {'iss_brl':None})}]
                        cols={'municipio':textcol('Município'),'contrato':textcol('Contrato')}
                        if mode=='estimado':cols.update(base_tributavel=num('Base tributável (R$)'),aliquota_pct=num('Alíquota (%)','%.4f'))
                        else:cols.update(iss_brl=num('ISS (R$)'))
                        edited=edit(defaults,cols,token+'_rows_'+str(year)+'_'+mode,('base_tributavel','aliquota_pct','iss_brl'))
                    if not base_ok:raise ValueError('Arrecadação BASE não validada.')
                    if date is None:raise ValueError('Informe a data de referência.')
                    if year==2026 and date.year!=2026:raise ValueError('A situação Atual deve ter data de 2026.')
                    if year==2027 and date.year>2027:raise ValueError('Data de referência posterior à situação PROJETO 2027.')
                    candidate=calculate(base,edited,mode,year);candidate['data_referencia']=date.isoformat();candidate['rateio']=allocation
                    if allocation is not None:
                        for m in allocation['municipios']:
                            for field in ('aliquota_obra_pct','aliquota_supervisao_pct'):
                                from fiscal import optional
                                m[field]=optional(m.get(field))
                    # Verify every known original contract is covered; further contracts allowed.
                    import re
                    def canon(v):
                        q=re.fullmatch(r'CT-0*(\d+)/(\d{4})',str(v).strip(),re.I);return (int(q[1]),int(q[2])) if q else str(v).strip().lower()
                    expected={canon(r['contrato']) for r in model['contratos']};got={canon(r['contrato']) for r in edited}
                    if not expected<=got:raise ValueError('Contratos históricos ausentes: confira a abrangência e inclua-os explicitamente.')
                    st.dataframe(candidate['detalhes'],hide_index=True);st.metric('ISS adicional (R$)',f"{candidate['iss_adicional_brl']:,.2f}")
                    signature=sha(json.dumps(candidate,sort_keys=True,ensure_ascii=False).encode())
                    if st.checkbox('Confirmo abrangência dos contratos, bases/alíquotas ou valores fiscais, e data de referência.',key=token+'_approval_'+signature):
                        result=candidate;reason='';source+=' | Dados informados pelo operador em '+date.isoformat()
                    else:reason='Dados fiscais ainda não aprovados.'
            except Exception as e:reason=str(e)
            if result:
                st.metric('Arrecadação total (R$ mil)',f"{result['arrecadacao_brl']/1000:,.2f}");st.metric('Variação (%)',f"{result['variacao_pct']:.2f}%")
                audit['periodos'][str(year)]=result
            else:st.info('ISS pendente: '+reason);audit['periodos'][str(year)]={'pendencia':reason}
            target.extend(indicator_rows(result,year,source,reason))
        # Total final is cumulative; don't accept a decline silently.
        r26=audit['periodos']['2026'];r27=audit['periodos']['2027']
        if 'iss_adicional_brl' in r26 and 'iss_adicional_brl' in r27 and r27['iss_adicional_brl']+0.01<r26['iss_adicional_brl']:
            msg='ISS final inferior ao acumulado de 2026; concilie as referências antes de exportar.';st.warning(msg);audit['periodos']['2027']={'pendencia':msg,'proposta':r27};project=indicator_rows(None,2027,base_source,msg)
    return current,project,audit
