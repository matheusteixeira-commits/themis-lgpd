"""As verificações de início de linha do reconhecedor de nomes dão o mesmo resultado das expressões
regulares que substituíram, nos textos de benchmark e em casos de borda."""

import itertools
import json
from pathlib import Path

import pytest

from themis_lgpd.reconhecedores import nomes as N

RAIZ = Path(__file__).resolve().parents[1]

BORDAS = [
    "End: Rua A, 10, ", "End: Rua A 10 – ", "END.: x 1 -", "Endereço residencial: 5,", "endereço: sem número, ",
    "Residência:1,", "Domicílio : 7 —  ", "Logradouro: , ", "End: 1 Ana Lima ", "End:1\t-\t", "  End: 9, ",
    "Endereço: a, b – c 3 ", "Nome:", "", " ", "\t", "1. ", "12) ", "• ", "– ", "  1. ", "x 1. ", "1.", "\"", "“ ",
    "; ", "| ", "a  ", "a \t", "a\t ", "texto ", "12345. ", "1º ", "a|", "a|\t ", "| ", "\t\t\t", "x;",
]


def _textos():
    for arq in itertools.chain(sorted((RAIZ / "benchmark" / "ouro").glob("ouro_*.jsonl")),
                               sorted((RAIZ / "benchmark" / "oficial" / "lotes").glob("*.jsonl")),
                               sorted((RAIZ / "benchmark" / "adversarial" / "lotes").glob("*.jsonl"))):
        for linha in arq.read_text(encoding="utf-8").splitlines():
            yield json.loads(linha)["texto"]
    for borda in BORDAS:
        yield borda + "Ana Lima"
        yield "Cabeçalho\n" + borda + "SILVA, Ana"


def _posicoes(texto: str):
    for i, ch in enumerate(texto):
        if ch.isalpha() and (i == 0 or not texto[i - 1].isalnum()):
            yield i


@pytest.mark.lento
def test_linha_de_endereco_equivale_a_expressao():
    for texto in _textos():
        for i in _posicoes(texto):
            ini = texto.rfind("\n", 0, i) + 1
            assert N._linha_de_endereco(texto, i) == (N._LINHA_DE_ENDERECO.match(texto[ini:i]) is not None), \
                repr(texto[ini:i])


@pytest.mark.lento
def test_inicio_de_item_equivale_a_expressao():
    for texto in _textos():
        for i in _posicoes(texto):
            ini = texto.rfind("\n", 0, i) + 1
            assert N._inicio_de_item(texto, ini, i) == (N._INICIO_DE_ITEM.search(texto[ini:i]) is not None), \
                repr(texto[ini:i])


@pytest.mark.lento
def test_inicio_de_celula_equivale_a_expressao():
    for texto in _textos():
        for i in _posicoes(texto):
            ini = texto.rfind("\n", 0, i) + 1
            assert N._inicio_de_celula(texto, ini, i) == (N._INICIO_DE_CELULA.search(texto, ini, i) is not None), \
                repr(texto[ini:i])
