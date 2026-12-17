"""Custo da análise: tabelas largas e células longas."""

import pytest
from _limite import executar

GRAVES = {
    "tabela_alinhada_larga": (lambda c: "CPF" + "  A" * (c // 12) + "\n" + ("x" + "  x" * (c // 12) + "\n") * 3, 80_000),
    "email_em_celula": (lambda c: "CPF|E-mail\nx|" + "a" * c + "@\n", 80_000),
}


@pytest.mark.lento
@pytest.mark.timeout(120)
@pytest.mark.parametrize("caso", GRAVES)
def test_texto_termina_rapido(caso):
    gerar, tamanho = GRAVES[caso]
    m = executar("_alvos:texto", gerar(tamanho), segundos=5, mb=800, preparo="_alvos:anonimizador")
    assert m.estourou is None, m


MODERADOS = {
    "cabecalho_com_muitas_colunas": lambda c: "   ".join(["CPF"] * (c // 12)) + "   NOME\n" + "   ".join(["x"] * (c // 12)) + "\n",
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
@pytest.mark.timeout(120)
def test_cabecalho_de_tabela_largo_cabe_na_memoria():
    texto = "CPF" + "|" * 10_000 + "\n" + "a|\n" * 3_300
    m = executar("_alvos:texto", texto, segundos=30, mb=500, preparo="_alvos:anonimizador")
    assert m.estourou is None, m


def complemento_em_tabela_alinhada(_anon, digitos: int) -> int:
    from themis_lgpd.reconhecedores.documentos import ColunasIdentificadoras

    return len(ColunasIdentificadoras()._alinhadas("CPF   NOME   CARGO\nX   " + "1" * digitos + "a   Z\n"))


@pytest.mark.lento
@pytest.mark.timeout(120)
def test_complemento_de_celula_em_tabela_alinhada():
    m = executar("test_custo_tabelas:complemento_em_tabela_alinhada", 200_000, segundos=2, mb=500,
                 preparo="_alvos:anonimizador")
    assert m.estourou is None, m
