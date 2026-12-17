"""Índices de intervalos: mesmas respostas da busca linear, em entradas aleatórias."""

import random

import pytest

from themis_lgpd.intervalos import Contencao, ContencaoDinamica, Extremos, Uniao


def _intervalos(r: random.Random, n: int, vazios: bool = False) -> list[tuple[int, int]]:
    saida = []
    for _ in range(n):
        a = r.randrange(0, 60)
        saida.append((a, a + r.randrange(0 if vazios else 1, 12)))
    return saida


@pytest.mark.parametrize("semente", range(30))
def test_uniao_igual_a_busca_linear(semente):
    r = random.Random(semente)
    uniao, lista = Uniao(), []
    for a, b in _intervalos(r, 80, vazios=True):
        for x in range(-2, 75):
            for largura in (0, 1, 3, 9):
                esperado = any(p < x + largura and x < q for p, q in lista)
                assert uniao.sobrepoe(x, x + largura) == esperado, (lista, x, largura)
        uniao.inserir(a, b)
        lista.append((a, b))


@pytest.mark.parametrize("semente", range(30))
def test_contencao_igual_a_busca_linear(semente):
    r = random.Random(semente)
    lista = _intervalos(r, r.randrange(0, 40), vazios=True)
    indice = Contencao(lista)
    for a in range(-2, 75):
        assert indice.contem_ponto(a) == any(x <= a < y for x, y in lista)
        for largura in (0, 1, 4, 10):
            assert indice.contem(a, a + largura) == any(x <= a and a + largura <= y for x, y in lista)


@pytest.mark.parametrize("semente", range(30))
def test_contencao_dinamica_igual_a_busca_linear(semente):
    r = random.Random(semente)
    candidatos = _intervalos(r, 60)
    indice, lista = ContencaoDinamica(a for a, _ in candidatos), []
    for a, b in candidatos:
        assert indice.contem(a, b) == any(x <= a and b <= y for x, y in lista)
        for x in range(0, 70, 3):
            assert indice.contem(x, x + 2) == any(p <= x and x + 2 <= q for p, q in lista)
        if r.random() < 0.6:
            indice.inserir(a, b)
            lista.append((a, b))


def test_contencao_dinamica_recusa_inicio_desconhecido():
    with pytest.raises(ValueError):
        ContencaoDinamica([1, 5]).inserir(3, 4)


@pytest.mark.parametrize("semente", range(30))
def test_extremos_igual_a_busca_linear(semente):
    r = random.Random(semente)
    lista = _intervalos(r, r.randrange(0, 40), vazios=True)
    indice = Extremos(lista)
    for a in range(-2, 75):
        for largura in (0, 1, 4, 10):
            b = a + largura
            assert indice.toca(a, b) == any(a <= x < b or a < y <= b for x, y in lista)
