"""Testes de segurança dos relatórios de tarjamento e do cofre.

O escape do conteúdo na interface é testado no navegador (``test_interface_web_paridade.py``)."""

import json

import pytest

from themis_lgpd import Anonimizador, relatorio


def test_relatorio_padrao_nao_contem_valores(anon):
    r = anon.anonimizar("Maria Aparecida Souza, CPF 529.982.247-25, e-mail maria@x.com")
    for saida in (relatorio.para_json([r]), relatorio.para_csv([r]), relatorio.nota_de_tarjamento([r])):
        assert "529.982" not in saida and "Maria" not in saida and "maria@x.com" not in saida
    dados = json.loads(relatorio.para_json([r]))
    assert dados["resumo"]["tarjados"] >= 3 and dados["resumo"]["fundamentacao"]


def test_relatorio_com_valores_so_sob_pedido_e_com_aviso(anon):
    r = anon.anonimizar("CPF 529.982.247-25")
    j = relatorio.para_json([r], incluir_valores=True)
    assert "529.982.247-25" in j and relatorio.AVISO_VALORES in j
    assert relatorio.AVISO_VALORES in relatorio.para_csv([r], incluir_valores=True)


def test_csv_do_relatorio_neutraliza_formulas():
    linha = relatorio._sem_formula({"a": "=HYPERLINK(\"http://x\")", "b": "+1", "c": "normal"})
    assert linha["a"].startswith("'=") and linha["b"].startswith("'+") and linha["c"] == "normal"


def test_xlsx_do_relatorio_abre(anon):
    import io

    import openpyxl

    r = anon.anonimizar("Maria Souza, CPF 529.982.247-25")
    wb = openpyxl.load_workbook(io.BytesIO(relatorio.para_xlsx([r])))
    assert {"Resumo", "Itens"} <= set(wb.sheetnames)


def test_cofre_reversao_com_senha():
    pytest.importorskip("cryptography")
    from themis_lgpd.cofre import criar_cofre, reverter

    texto = "Maria Aparecida Souza, CPF 529.982.247-25, pediu cópia."
    r = Anonimizador(modo="pseudonimo").anonimizar(texto)
    cofre = criar_cofre(r, "senha-bem-longa-123")
    assert b"529.982" not in cofre and b"Maria" not in cofre
    assert reverter(r.texto, cofre, "senha-bem-longa-123") == texto
    with pytest.raises(ValueError):
        reverter(r.texto, cofre, "senha-errada-000000")
    with pytest.raises(ValueError):
        criar_cofre(r, "curta")
