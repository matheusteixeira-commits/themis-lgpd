"""Limites de leitura de planilhas."""

import io

import pytest
from _limite import dentro_do_limite, executar


def _xlsx(*celulas: str) -> bytes:
    import openpyxl

    wb = openpyxl.Workbook()
    for c in celulas:
        wb.active[c] = "x"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.mark.timeout(120)
def test_planilha_com_celulas_distantes_tem_teto():
    m = executar("_alvos:arquivo", _xlsx("A1", "Z1048576"), "a.xlsx",
                 segundos=30, mb=500, preparo="_alvos:anonimizador")
    assert dentro_do_limite(m), m


@pytest.mark.timeout(120)
def test_planilha_com_linhas_iniciais_vazias():
    m = executar("_alvos:arquivo", _xlsx("A1048576"), "a.xlsx",
                 segundos=30, mb=1500, preparo="_alvos:anonimizador")
    assert dentro_do_limite(m), m
