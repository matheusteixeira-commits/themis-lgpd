"""Rótulos de campo, palavras longas e valores por extenso não tornam a análise de texto lenta."""

import pytest
from _limite import executar


def _n(unidade: str, alvo: int) -> int:
    return max(1, alvo // len(unidade))


GRAVES = {
    "rotulo_de_campo_e_espacos": (lambda c: "Paciente com asma " + " " * c + "x", 5_000),
    "palavra_rn_longa": (lambda c: "rn" * (c // 2) + "0", 80_000),
    "valor_por_extenso": (lambda c: "R$ " + "um " * _n("um ", c), 10_000),
}


@pytest.mark.lento
@pytest.mark.timeout(120)
@pytest.mark.parametrize("caso", GRAVES)
def test_texto_termina_rapido(caso):
    gerar, tamanho = GRAVES[caso]
    m = executar("_alvos:texto", gerar(tamanho), segundos=5, mb=800, preparo="_alvos:anonimizador")
    assert m.estourou is None, m
