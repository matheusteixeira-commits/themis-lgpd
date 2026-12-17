"""Texto depois de uma referência a entidade não resolvida, em partes XML do pacote, é analisado."""

from _docx import R, corpo, docx, paragrafo, tudo

from themis_lgpd.formatos import VazamentoDetectado, anonimizar_arquivo

CPF = "111.444.777-35"
DIGITOS = b"11144477735"


def _entregue_sem(dados: bytes, anon, *proibidos: bytes) -> None:
    """Ou a verificação recusa o arquivo, ou nenhum dos valores aparece na saída."""
    try:
        res = anonimizar_arquivo(dados, "a.docx", anon)
    except VazamentoDetectado:
        return
    saida = tudo(res.dados)
    for p in proibidos:
        assert p not in saida, p


def test_texto_depois_de_referencia_de_entidade_em_svg(anon):
    svg = ('<?xml version="1.0"?><!DOCTYPE svg SYSTEM "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd">'
           '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="40">'
           f"<text x=\"0\" y=\"20\">&x;Maria Souza CPF {CPF}</text></svg>").encode()
    rel = f'<Relationship Id="rId9" Type="{R}/image" Target="media/image1.svg"/>'
    xml = corpo(paragrafo("Relatório anual."))
    _entregue_sem(docx(xml, rels_documento=rel, extras={"word/media/image1.svg": svg}), anon, CPF.encode())
