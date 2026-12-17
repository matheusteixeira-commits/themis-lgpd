"""Trechos longos de espaços ou tabulações não tornam a análise de texto lenta."""

import pytest
from _limite import executar


GRAVES = {
    "documento_e_espacos": (lambda c: "documento" + " " * c + "x", 10_000),
    "processo_e_espacos": (lambda c: "processo" + " " * c + "x", 10_000),
    "telefone_e_espacos": (lambda c: "tel" + " " * c + "x", 60_000),
    "linha_de_espacos": (lambda c: " " * c + "x\n", 10_000),
    "linha_em_branco_longa": (lambda c: "GOVERNO DO ESTADO DE X\ncontato a@b.cc\n" + " " * c + "\nfim", 10_000),
    "tabulacoes_antes_de_nome": (lambda c: "\t" * c + "1 Jose\nSilva\n", 10_000),
}


@pytest.mark.lento
@pytest.mark.timeout(120)
@pytest.mark.parametrize("caso", GRAVES)
def test_texto_termina_rapido(caso):
    gerar, tamanho = GRAVES[caso]
    m = executar("_alvos:texto", gerar(tamanho), segundos=5, mb=800, preparo="_alvos:anonimizador")
    assert m.estourou is None, m
