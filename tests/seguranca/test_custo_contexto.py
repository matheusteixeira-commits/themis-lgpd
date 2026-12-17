"""Custo da análise: frase, bloco e vizinhança de cada contato, endereço e veículo."""

import pytest
from _limite import executar


def _n(unidade: str, alvo: int) -> int:
    return max(1, alvo // len(unidade))


def _renavams(caracteres: int) -> str:
    from themis_lgpd.validadores import renavam_valido

    saida, i = [], 10_000_000
    while len(saida) < caracteres // 12:
        saida += [f"{i:010d}{dv}" for dv in "0123456789" if renavam_valido(f"{i:010d}{dv}")][:1]
        i += 7919
    return "RENAVAM " + " ".join(saida)


GRAVES = {
    "emails_numa_linha": (lambda c: "a@b.cc " * _n("a@b.cc ", c), 80_000),
}


@pytest.mark.lento
@pytest.mark.timeout(120)
@pytest.mark.parametrize("caso", GRAVES)
def test_texto_termina_rapido(caso):
    gerar, tamanho = GRAVES[caso]
    m = executar("_alvos:texto", gerar(tamanho), segundos=5, mb=800, preparo="_alvos:anonimizador")
    assert m.estourou is None, m


MODERADOS = {
    "enderecos_sob_timbre": lambda c: "SECRETARIA DE SAUDE\n" + "Rua A, 15\ncomplemento\n" * _n("Rua A, 15\ncomplemento\n", c),
    "renavam_sem_quebra_de_linha": _renavams,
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
