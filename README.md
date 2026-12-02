# HDM-4 | Retificação de Estudos — v1.1.0
Piloto BNDES 1: SC-110 VARIAÇÃO VMD e SC-283 SEM RECAPE. Aplicativo independente do programa Gestão HDM-4.

## Instalação
Substituir app.py, core.py, requirements.txt e README.md; adicionar budget.py ao repositório existente de retificação. Entrypoint app.py. `pip install -r requirements.txt`; `streamlit run app.py`.

## Procedimento
1. Selecionar projeto na barra lateral. Carregar ZIP e medição SICOP correspondente. Se necessário, anexar projeto MDB, rede MDB e planilha original individualmente. Não usar RunData.mdb. Quadro Lógico é opcional e somente referência de saída.
2. Conferir abas 01–05. Informar o ano original do Improvement consultando o HDM-4. A prévia de tráfego Base permanece vegetativa, inclusive em 2027; Projeto tem duas hipóteses ainda não aprovadas. Não altera MDB.
3. Aba 06: conferir extensão, abrangência, referência monetária, grupos e fatores. Para Pomerode é criada linha 15 Serviços Diversos, fator 1,00 sujeito a confirmação; total passa à linha 16, antes da supervisão. Para Águas de Chapecó são preservados 13,53 km (SICOP 19,98 km), exigindo confirmação de aplicabilidade do valor. A medição 022 não tem marca de final e é preliminar.
4. Escolher supervisão original provisória ou informar valor acumulado medido e fonte. Mantêm-se os fatores de referência originais, inclusive 245,977/247,326 para supervisão SC-283; custo econômico 80%. Não somar reajuste automaticamente.
5. Confirmar quatro itens. Baixar pacote ZIP (Excel, JSON de auditoria e CSV) ou somente Excel. Nome PRELIMINAR se supervisão original ou medição de obra sem indicação de final. Mesmo outros resultados são para conferência, não aprovação do fiscal.
6. Abrir no Excel para recálculo, conferir totais e salvar cópia. Não usar a saída como nova entrada. Tráfego, cronograma, demais abas, MDBs e Quadros Lógicos não são retificados nesta versão.

## Implementação / limites
Leitura de valores cacheados da planilha original e revisão direcionada do XML OOXML da aba Orçamento. Preserva estilos, fórmulas compartilhadas originais, demais partes e abas; em SC-110 ajusta fórmulas dos totais e referências à linha 16, usa linha vazia existente. Remove cadeia de cálculo e habilita recálculo integral pelo Excel. Atualiza caches do orçamento para conferência imediata. Alterações de layout desconhecidas são rejeitadas. Não é editor universal de Excel, nem simulador HDM-4. Validação de MDB é de cabeçalho e nomes, não tabelas. Não publica dados contratuais no repositório.

Testes do núcleo com originais BNDES 1 e medições fornecidas, em modo supervisão provisória e valor informado de teste; conferir interface e recálculo no Excel após deploy. Nenhum dado de contrato é incluído no ZIP de código.
