# HDM-4 | Retificação de Estudos — v1.0
Novo repositório independente. Piloto BNDES 1: SC-110 VARIAÇÃO VMD e SC-283 SEM RECAPE.

## Instalação
No GitHub, crie um repositório privado e envie app.py, core.py, requirements.txt e README.md. No Streamlit Community Cloud selecione o repositório e app.py. Não envie as bases do cliente ao repositório. Localmente: `pip install -r requirements.txt` e `streamlit run app.py`.

## Uso
Selecione o projeto, carregue BNDES 1.zip, o PDF SICOP correspondente e opcionalmente o Quadro Lógico (apenas referência de saída). Confira inventário, orçamento, tráfego, cronograma e exporte o ZIP de diagnóstico. Repita para o segundo projeto.

## Limites
Leitura de PDFs textuais com layout testado nas duas medições fornecidas; rejeita soma divergente e contrato incorreto. Leitura dos valores armazenados das planilhas, sem recalcular fórmulas. Identifica os MDBs por nome e calcula hashes; não interpreta nem modifica tabelas MDB. Não gera base retificada, não executa HDM-4, não modifica Excel nem preenche o Quadro Lógico. As hipóteses de tráfego são prévias explícitas, não decisões metodológicas. A data de início do Improvement deve ser conferida no HDM-4. Custo de supervisão e divergência de extensão devem ser resolvidos antes de aprovar custos. Não se infere custo final de uma medição sem encerramento. Não se inclui reajuste separado no valor acumulado. Não se altera nenhum arquivo de entrada.
