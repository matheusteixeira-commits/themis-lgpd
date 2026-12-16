"""As buscas de frase e de bloco do reclassificador institucional dão o mesmo resultado das versões que
percorriam a linha ou o bloco a cada achado, nos textos de benchmark e em textos aleatórios."""

import itertools
import json
import random
from pathlib import Path

import pytest

from themis_lgpd.reconhecedores import institucional as I

RAIZ = Path(__file__).resolve().parents[1]


def _frase_por_varredura(texto, inicio, fim):
    la, lb = I._linha(texto, inicio)
    antes = [m.end() for m in I._FIM_FRASE.finditer(texto, la, inicio)]
    m = I._FIM_FRASE.search(texto, fim, lb)
    return (antes[-1] if antes else la), (m.start() if m else lb)


def _bloco_por_varredura(texto, inicio):
    la, _ = I._linha(texto, inicio)
    bi = texto.rfind("\n\n", 0, la)
    linhas = texto[bi + 1 if bi >= 0 else 0:la].split("\n")
    return any(I._CAMPO_EMPRESA.match(x) for x in linhas) and not any(I._CAMPO_PESSOA.match(x) for x in linhas)


def _textos():
    for arq in itertools.chain(sorted((RAIZ / "benchmark" / "ouro").glob("ouro_*.jsonl")),
                               sorted((RAIZ / "benchmark" / "oficial" / "lotes").glob("*.jsonl"))):
        for linha in arq.read_text(encoding="utf-8").splitlines():
            yield json.loads(linha)["texto"]
    r = random.Random(5)
    pecas = ["Ana", " ", ".", "!", "?", ";", "\n", "\n\n", "Sr.", "a.", "Dr. ", "e.g.", "1.", "\t", "CNPJ: 1",
             "Razão social: X", "Nome: Y", "CPF: 2", "Rua A, 10"]
    for _ in range(3000):
        yield "".join(r.choice(pecas) for _ in range(r.randrange(1, 30)))


@pytest.mark.lento
def test_frase_e_bloco_equivalem_a_varredura():
    for texto in _textos():
        I._blocos.cache_clear()
        for i in range(0, len(texto), max(1, len(texto) // 300)):
            for f in (i, min(len(texto), i + 1), min(len(texto), i + 9)):
                assert I._frase(texto, i, f) == _frase_por_varredura(texto, i, f), repr(texto[max(0, i - 30):f])
            assert I._bloco_de_empresa(texto, i) == _bloco_por_varredura(texto, i)
