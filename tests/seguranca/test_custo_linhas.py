"""Custo da análise: verificações do começo da linha antes de cada nome e propagação."""

import pytest
from _limite import executar


def _n(unidade: str, alvo: int) -> int:
    return max(1, alvo // len(unidade))


GRAVES = {
    "linha_de_endereco_com_nomes": (lambda c: "End: " + "1 Ana Lima " * _n("1 Ana Lima ", c), 20_000),
    "nome_invertido_apos_espacos": (lambda c: " " * (c // 4) + "SILVA, Ana; " * _n("SILVA, Ana; ", c * 3 // 4), 10_000),
}


@pytest.mark.lento
@pytest.mark.timeout(120)
@pytest.mark.parametrize("caso", GRAVES)
def test_texto_termina_rapido(caso):
    gerar, tamanho = GRAVES[caso]
    m = executar("_alvos:texto", gerar(tamanho), segundos=5, mb=800, preparo="_alvos:anonimizador")
    assert m.estourou is None, m


MODERADOS = {
    "nome_repetido_numa_linha": lambda c: "Sr. Ana Lima " + "Ana Lima 1 " * _n("Ana Lima 1 ", c),
    "celula_de_instituicao": lambda c: "Ofício\n" + "Ana Lima da da da " * _n("Ana Lima da da da ", c),
    "continuacoes_de_nome_invertido": lambda c: "SILVA, Ana  " * _n("SILVA, Ana  ", c) + "\nfim",
}


@pytest.mark.lento
@pytest.mark.timeout(240)
@pytest.mark.parametrize("caso", MODERADOS)
def test_custo_cresce_linearmente(caso):
    gerar = MODERADOS[caso]
    # Menor de duas medidas por tamanho: a razão não depende da carga da máquina no momento.
    medidas = [min((executar("_alvos:texto", gerar(c), segundos=90, mb=1500, preparo="_alvos:anonimizador")
                    for _ in range(2)), key=lambda m: m.segundos)
               for c in (24_000, 96_000)]
    assert all(m.estourou is None for m in medidas), medidas
    assert medidas[1].segundos / max(medidas[0].segundos, 0.05) < 7, [round(m.segundos, 2) for m in medidas]
