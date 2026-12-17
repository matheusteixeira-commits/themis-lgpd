"""Os percursos de endereço do reconhecedor de localização dão o mesmo resultado das versões que
percorriam a sequência inteira a cada achado."""

import itertools
import json
import random
from pathlib import Path

import pytest
import regex as re

from themis_lgpd.reconhecedores import localizacao as L

RAIZ = Path(__file__).resolve().parents[1]


def _aparar_por_varredura(texto, ini, fim):
    while True:
        while fim > ini and texto[fim - 1] in " \t.;,":
            fim -= 1
        separadores = list(L._SEPARADOR_SEGMENTO.finditer(texto, ini, fim))
        if not separadores:
            return fim
        m = separadores[-1]
        segmento = texto[m.end():fim]
        if not segmento or not (L._FORA_DO_ENDERECO.match(segmento) or L.municipio_em(texto, m.end()) == fim
                                or re.fullmatch(L._CIDADE_UF, segmento, re.IGNORECASE)
                                or L._LOCALIDADES.fullmatch(segmento)):
            return fim
        fim = m.start()


def _textos():
    for arq in itertools.chain(sorted((RAIZ / "benchmark" / "ouro").glob("ouro_*.jsonl")),
                               sorted((RAIZ / "benchmark" / "oficial" / "lotes").glob("*.jsonl"))):
        for linha in arq.read_text(encoding="utf-8").splitlines():
            yield json.loads(linha)["texto"]
    r = random.Random(9)
    pecas = [", ", " - ", " – ", ",", "SP", "DF", "Brasília", "zona rural", "Quadra 1", "Lote 2", "Casa 3",
             "Conjunto A", " ", ";", ".", "Rua A", "nº 10", "Bloco B", "no ", "da "]
    for _ in range(3000):
        yield "".join(r.choice(pecas) for _ in range(r.randrange(1, 25)))


@pytest.mark.lento
def test_componentes_e_segmentos_equivalem_a_varredura():
    for texto in _textos():
        L._fins_de_componentes.cache_clear()
        for i in range(0, len(texto), max(1, len(texto) // 300)):
            m = L._COMPONENTES_DEPOIS.match(texto, i)
            assert L._fim_dos_componentes(texto, i) == (m.end() if m else i), repr(texto[i:i + 60])
            f = min(len(texto), i + 80)
            assert L._aparar_valor(texto, i, f) == _aparar_por_varredura(texto, i, f), repr(texto[i:f])
