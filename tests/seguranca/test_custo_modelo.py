"""Trechos longos sem espaço não tornam lenta a análise pelo modelo de linguagem."""

import pytest
from _limite import executar


def _n(unidade: str, alvo: int) -> int:
    return max(1, alvo // len(unidade))


MODERADOS = {
    "trecho_sem_espaco": lambda c: "Ofício nº 1\n" + "x" * c,
    "complemento_em_tabela_alinhada": lambda c: "CPF   NOME   CARGO\nX   " + "1" * c + "a   Z\n",
    "titulo_com_maiusculas": lambda c: "Paciente com diabetes.\n" + "DEFgh" * _n("DEFgh", c),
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
