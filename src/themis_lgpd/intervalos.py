"""Consultas a coleções de intervalos ``[inicio, fim)`` em tempo logarítmico.

Substituem buscas lineares (``any(...)`` sobre uma lista) feitas para cada detecção, cujo custo cresce com
o quadrado do número de detecções. Cada classe responde exatamente o que a busca linear correspondente
responderia:

* :class:`Uniao` — existe intervalo que se sobrepõe a ``[a, b)`` (``x < b and a < y``)? Admite inserções.
* :class:`Contencao` — existe intervalo que contém ``[a, b)`` (``x <= a and b <= y``) ou o ponto ``p``
  (``x <= p < y``)? Coleção fixa.
* :class:`ContencaoDinamica` — a mesma pergunta de contenção, com inserções, para inícios conhecidos de
  antemão.
* :class:`Extremos` — existe intervalo que começa em ``[a, b)`` ou termina em ``(a, b]``? Coleção fixa.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right, insort
from collections.abc import Iterable


class Uniao:
    """Intervalos para consultas de sobreposição, guardados como união de intervalos disjuntos.

    Só se fundem intervalos que se sobrepõem de fato (``[1, 3)`` e ``[3, 5)`` ficam separados), de modo que
    também a consulta de um ponto estritamente interior (``a == b``) dá a resposta da busca linear.
    """

    def __init__(self, itens: Iterable[tuple[int, int]] = ()):
        self._inicios: list[int] = []
        self._fins: list[int] = []
        self._vazios: list[int] = []  # intervalos (p, p): sobrepõem-se a [a, b) quando a < p < b
        for a, b in itens:
            self.inserir(a, b)

    def sobrepoe(self, a: int, b: int) -> bool:
        """Existe intervalo ``(x, y)`` com ``x < b and a < y``."""
        i = bisect_left(self._inicios, b) - 1
        if i >= 0 and self._fins[i] > a:
            return True
        k = bisect_right(self._vazios, a)
        return k < len(self._vazios) and self._vazios[k] < b

    def inserir(self, a: int, b: int) -> None:
        if a > b:
            raise ValueError("intervalo invertido")
        if a == b:
            insort(self._vazios, a)
            return
        # Intervalos que se sobrepõem a [a, b): início < b e fim > a.
        j = bisect_left(self._inicios, b)
        i = j
        while i > 0 and self._fins[i - 1] > a:
            i -= 1
        if i < j:
            a, b = min(a, self._inicios[i]), max(b, self._fins[j - 1])
            del self._inicios[i:j], self._fins[i:j]
        self._inicios.insert(i, a)
        self._fins.insert(i, b)


class Contencao:
    """Coleção fixa de intervalos para consultas de contenção."""

    def __init__(self, itens: Iterable[tuple[int, int]]):
        pares = sorted(itens)
        self._inicios = [a for a, _ in pares]
        self._max_fim: list[int] = []
        maior = None
        for _, b in pares:
            maior = b if maior is None or b > maior else maior
            self._max_fim.append(maior)

    def contem(self, a: int, b: int) -> bool:
        """Existe intervalo ``(x, y)`` com ``x <= a and b <= y``."""
        i = bisect_right(self._inicios, a) - 1
        return i >= 0 and self._max_fim[i] >= b

    def contem_ponto(self, p: int) -> bool:
        """Existe intervalo ``(x, y)`` com ``x <= p < y``."""
        i = bisect_right(self._inicios, p) - 1
        return i >= 0 and self._max_fim[i] > p


class ContencaoDinamica:
    """Contenção com inserções, para intervalos cujos inícios pertencem a um conjunto dado de antemão.

    Árvore de Fenwick de máximos sobre os inícios: cada inserção e cada consulta custam ``O(log n)``.
    """

    def __init__(self, inicios: Iterable[int]):
        self._chaves = sorted(set(inicios))
        self._arvore: list[float] = [float("-inf")] * (len(self._chaves) + 1)

    def inserir(self, a: int, b: int) -> None:
        i = bisect_left(self._chaves, a)
        if i == len(self._chaves) or self._chaves[i] != a:
            raise ValueError("início fora do conjunto informado")
        i += 1
        while i < len(self._arvore):
            if self._arvore[i] < b:
                self._arvore[i] = b
            i += i & -i

    def contem(self, a: int, b: int) -> bool:
        """Existe intervalo inserido ``(x, y)`` com ``x <= a and b <= y``."""
        i = bisect_right(self._chaves, a)
        maior = float("-inf")
        while i > 0:
            if self._arvore[i] > maior:
                maior = self._arvore[i]
            i -= i & -i
        return maior >= b


class Extremos:
    """Coleção fixa de intervalos: existe algum que começa em ``[a, b)`` ou termina em ``(a, b]``?"""

    def __init__(self, itens: Iterable[tuple[int, int]]):
        pares = list(itens)
        self._inicios = sorted(x for x, _ in pares)
        self._fins = sorted(y for _, y in pares)

    def toca(self, a: int, b: int) -> bool:
        """Existe intervalo ``(x, y)`` com ``a <= x < b or a < y <= b``."""
        i = bisect_left(self._inicios, a)
        if i < len(self._inicios) and self._inicios[i] < b:
            return True
        j = bisect_right(self._fins, a)
        return j < len(self._fins) and self._fins[j] <= b


__all__ = ["Contencao", "ContencaoDinamica", "Extremos", "Uniao"]
