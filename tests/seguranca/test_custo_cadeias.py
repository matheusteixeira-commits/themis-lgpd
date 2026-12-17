"""Custo da análise: sequências de segmentos, componentes e logradouros."""

import pytest
from _limite import executar


def _n(unidade: str, alvo: int) -> int:
    return max(1, alvo // len(unidade))


GRAVES = {
    "endereco_rotulado_com_segmentos": (lambda c: "Endereço: Rua A" + ",SP" * _n(",SP", c), 40_000),
    "enumeracao_de_logradouros": (lambda c: "Ruas Alfa, " * _n("Ruas Alfa, ", c) + "e a servidora Ana Lima", 80_000),
}


@pytest.mark.lento
@pytest.mark.timeout(120)
@pytest.mark.parametrize("caso", GRAVES)
def test_texto_termina_rapido(caso):
    gerar, tamanho = GRAVES[caso]
    m = executar("_alvos:texto", gerar(tamanho), segundos=5, mb=800, preparo="_alvos:anonimizador")
    assert m.estourou is None, m


MODERADOS = {
    "componentes_de_endereco": lambda c: "Quadra 1, " * _n("Quadra 1, ", c),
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
