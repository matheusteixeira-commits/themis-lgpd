"""Custo da análise: buscas em coleções de intervalos (índices ordenados)."""

import pytest
from _limite import executar


def _n(unidade: str, alvo: int) -> int:
    return max(1, alvo // len(unidade))


GRAVES = {
    "enumeracao_de_cpfs": (lambda c: "CPFs " + ", ".join(["111.111.111-11"] * _n("111.111.111-11, ", c)), 20_000),
    "enumeracao_de_placas": (lambda c: "As viaturas de placas " + ", ".join(["ABC1D23"] * _n("ABC1D23, ", c)), 80_000),
    "placas_em_linhas_com_barra": (lambda c: "|ABC1D23\n" * _n("|ABC1D23\n", c), 80_000),
}


@pytest.mark.lento
@pytest.mark.timeout(120)
@pytest.mark.parametrize("caso", GRAVES)
def test_texto_termina_rapido(caso):
    gerar, tamanho = GRAVES[caso]
    m = executar("_alvos:texto", gerar(tamanho), segundos=5, mb=800, preparo="_alvos:anonimizador")
    assert m.estourou is None, m


MODERADOS = {
    "cpfs_separados_por_espaco": lambda c: "CPF " + "111.111.111-11 " * _n("111.111.111-11 ", c),
    "cpf_repetido_por_linha": lambda c: "CPF 111.444.777-35\n" + "111.444.777-35\n" * _n("111.444.777-35\n", c),
    "tabela_de_valores": lambda c: "Nome | Valor\n" + "| R$ 1,00 " * _n("| R$ 1,00 ", c),
    "rodapes_repetidos": lambda c: "Secretaria de Saúde\n" + "tel 3333-4444 - DF\n" * _n("tel 3333-4444 - DF\n", c),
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


@pytest.mark.lento
@pytest.mark.timeout(240)
def test_permitir_e_bloquear_com_muitas_ocorrencias():
    m = executar("_alvos:texto", "a b " * 20_000, segundos=5, mb=800, preparo="_alvos:anonimizador_permitir_bloquear")
    assert m.estourou is None, m
