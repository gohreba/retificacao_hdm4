"""Cadastro por contrato BNDES e perfis de cronograma verificados nos relatórios originais."""
from core import PROJECTS
CATALOG={
 'BNDES 1':{'SC-110':PROJECTS['SC-110']['name'],'SC-283':PROJECTS['SC-283']['name']},
 'BNDES 2':{'B2_SC-283':'SC-283 | Chapecó – Arvoredo','B2_SC-150_SC-390':'SC-150/SC-390 | Capinzal – Piratuba','B2_SC-465':'SC-465 | Macieira – Arroio Trinta','B2_SC-156':'SC-156 | Divisa SC/PR – São Domingos (Mariópolis)'},
 'BNDES 3':{'B3_SC-305':'SC-305 | São Lourenço do Oeste – Campo Erê','B3_SC-492':'SC-492 | Romelândia – São Miguel da Boa Vista','B3_SC-120':'SC-120 | Curitibanos – Lebon Régis'}}
# Effective first year with capital in original HDM-4 reports; NOT EFF_YEAR.
EFFECTIVE_START={'SC-110':{'7':2022,'8':2022},'SC-283':{'2':2023,'3':2022,'4':2022,'5':2022}}
def effective_start(code,sid):return EFFECTIVE_START.get(code,{}).get(str(sid))
