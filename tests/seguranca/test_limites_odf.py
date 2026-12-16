"""Limites de leitura de ODF."""


import pytest
from _limite import dentro_do_limite, executar

from apoio.odf import pacote

ODT = "application/vnd.oasis.opendocument.text"


def _odt_com_espacos(contagem: str) -> bytes:
    return pacote(ODT, f'<office:text><text:p>Ofício<text:s text:c="{contagem}"/>nº 1</text:p></office:text>')


@pytest.mark.timeout(120)
def test_repeticao_de_espacos_no_odf_tem_teto():
    m = executar("_alvos:arquivo", _odt_com_espacos("200000000"), "a.odt",
                 segundos=30, mb=500, preparo="_alvos:anonimizador")
    assert dentro_do_limite(m), m


@pytest.mark.timeout(120)
def test_repeticao_de_espacos_nao_numerica_no_odf():
    m = executar("_alvos:arquivo", _odt_com_espacos("Maria Souza"), "a.odt",
                 segundos=30, mb=500, preparo="_alvos:anonimizador")
    assert m.estourou is None or "Maria" not in m.estourou, m
