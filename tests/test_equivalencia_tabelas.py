"""As expressões lineares das tabelas dão os mesmos achados das que substituíram."""

import random

import regex as re

from themis_lgpd.reconhecedores import documentos as D
from themis_lgpd.reconhecedores import tabelas as T

EMAIL_POR_TENTATIVA = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")


def test_complemento_e_email_equivalem_as_expressoes_anteriores():
    r = random.Random(13)
    pecas_complemento = [" ", "1", "2", ".", "-", "/", "a", "x", "\t", "  "]
    pecas_email = ["a", "b", "1", ".", "+", "-", "@", " ", "c", "_", "%", "ç", "@b.cc", "x.y", "--", ".."]
    for _ in range(20_000):
        s = "".join(r.choice(pecas_complemento) for _ in range(r.randrange(0, 14)))
        for pos in range(len(s) + 1):
            m = D._COMPLEMENTO.match(s, pos)
            assert D._complemento(s, pos) == (m.end() if m else None), repr(s)
        e = "".join(r.choice(pecas_email) for _ in range(r.randrange(0, 16)))
        assert [m.span() for m in T._EMAIL.finditer(e)] == [m.span() for m in EMAIL_POR_TENTATIVA.finditer(e)], repr(e)
