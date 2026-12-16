"""Os números do aviso de revisão humana acompanham o conjunto de referência."""

import json
from pathlib import Path

from themis_lgpd import qualidade

RAIZ = Path(__file__).resolve().parents[1]


def test_numeros_iguais_aos_do_benchmark():
    ouro = json.loads((RAIZ / qualidade.CONJUNTO).read_text(encoding="utf-8"))
    assert ouro["documentos"] == qualidade.DOCUMENTOS
    assert ouro["documentos_com_vazamento"] == qualidade.DOCUMENTOS_COM_ESCAPE
    assert ouro["recall_entidades"] == qualidade.RECALL_POR_DADO
    for rotulo, _descricao, recall in qualidade.ATENCAO:
        assert recall == ouro[f"recall:{rotulo}"], rotulo


def test_tipos_de_atencao_sao_os_de_menor_recall():
    ouro = json.loads((RAIZ / qualidade.CONJUNTO).read_text(encoding="utf-8"))
    recalls = sorted((v, k.split(":", 1)[1]) for k, v in ouro.items() if k.startswith("recall:"))
    assert {r for r, _d, _v in qualidade.ATENCAO} == {k for _v, k in recalls[:3]}


def test_resumo_para_a_interface():
    r = qualidade.resumo()
    assert 0 < r["documentos_com_escape"] < 1 and 0 < r["recall_por_dado"] < 1
    assert [a["rotulo"] for a in r["atencao"]] == ["DADO_SENSIVEL", "QUASI_IDENTIFICADOR", "DADO_SAUDE"]
