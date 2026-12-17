"""Neutralização de fórmulas no relatório CSV."""

import csv
import io
import json

import pytest

from themis_lgpd import relatorio


@pytest.mark.parametrize("prefixo", ["\t", "\r", " ", "  "])
def test_relatorio_csv_neutraliza_formula_apos_espaco(anon_sem_ner, prefixo):
    r = anon_sem_ner.anonimizar(prefixo + "=1+1 CPF 111.444.777-35")
    tabela = relatorio.para_csv([r]).lstrip("﻿")
    for linha in csv.reader(io.StringIO(tabela), delimiter=";"):
        for celula in linha:
            assert not celula.lstrip(" \t\r\n").startswith(("=", "+", "-", "@")) or celula.startswith("'"), \
                json.dumps(celula)
