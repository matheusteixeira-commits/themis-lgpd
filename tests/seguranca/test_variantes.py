"""Variantes tipográficas de um valor tarjado são tarjadas e reconhecidas pela verificação final."""

import pytest

from themis_lgpd.formatos import VazamentoDetectado, anonimizar_arquivo
from themis_lgpd.formatos.verificacao import verificar_ausencia

BASE = "Requerente: Sr. Xavantinho Quaresma, servidor.\ntabela {} 2024\n"
VARIANTES = {
    "comum": "Xavantinho Quaresma",
    "cirilico": "Xаvantinho Quаresma",
    "largura_total": "Ｘａｖａｎｔｉｎｈｏ Ｑｕａｒｅｓｍａ",
}


@pytest.mark.parametrize("variante", VARIANTES)
def test_variante_de_valor_tarjado_e_propagada(anon, variante):
    texto = BASE.format(VARIANTES[variante])
    assert VARIANTES[variante] not in anon.anonimizar(texto).texto


@pytest.mark.parametrize("variante", VARIANTES)
def test_variante_de_valor_tarjado_nao_passa_pelo_arquivo(anon, variante):
    texto = BASE.format(VARIANTES[variante])
    try:
        saida = anonimizar_arquivo(texto.encode(), "a.txt", anon).dados.decode()
    except VazamentoDetectado:
        return
    assert VARIANTES[variante] not in saida


def test_verificacao_reconhece_variante_tipografica():
    assert verificar_ausencia("Assinado: Xаvantinho Quаresma", {"Xavantinho Quaresma": "NOME"})
