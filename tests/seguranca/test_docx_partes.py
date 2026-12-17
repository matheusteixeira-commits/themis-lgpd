"""Partes do DOCX lidas pelo tipo de conteúdo, com qualquer extensão no nome, são anonimizadas e verificadas."""

import pytest
from _docx import R, W, corpo, docx, paragrafo, tudo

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


def test_parte_principal_com_extensao_qualquer(anon):
    xml = corpo(paragrafo("Requerente Maria Souza, CPF " + CPF))
    _entregue_sem(docx(xml, parte="word/body.dat", com_document_xml=True), anon, CPF.encode(), DIGITOS)


def _com_marcador(texto: str) -> str:
    return corpo(f'<w:p><w:bookmarkStart w:id="0" w:name="cpf_11144477735"/>'
                 f'<w:r><w:t xml:space="preserve">{texto}</w:t></w:r><w:bookmarkEnd w:id="0"/></w:p>')


def test_premissa_marcador_em_minusculas_e_detectado(anon):
    with pytest.raises(VazamentoDetectado):
        anonimizar_arquivo(docx(_com_marcador("Requerente CPF " + CPF)), "a.docx", anon)


def test_parte_com_extensao_em_maiusculas_passa_pela_verificacao(anon):
    cabecalho = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:hdr xmlns:w="{W}"><w:p>'
                 '<w:bookmarkStart w:id="0" w:name="cpf_11144477735"/>'
                 f"<w:r><w:t>Requerente CPF {CPF}</w:t></w:r><w:bookmarkEnd w:id=\"0\"/></w:p></w:hdr>").encode()
    rel = f'<Relationship Id="rId5" Type="{R}/header" Target="header1.XML"/>'
    xml = corpo(paragrafo("Relatório.") + '<w:sectPr><w:headerReference w:type="default" r:id="rId5"/></w:sectPr>')
    _entregue_sem(docx(xml, rels_documento=rel, extras={"word/header1.XML": cabecalho}), anon, DIGITOS)


def test_verificacao_le_partes_xml_pelo_conteudo():
    from themis_lgpd.formatos.verificacao import _texto_xml

    xml = '<?xml version="1.0"?><w:hdr><w:t>CPF 111.444.777-35</w:t></w:hdr>'
    for dados in (xml.encode(), b"\xef\xbb\xbf" + xml.encode(), xml.encode("utf-16"), xml.encode("utf-16-le"),
                  xml.encode("utf-16-be")):
        assert "111.444.777-35" in _texto_xml(dados), dados[:6]
    assert _texto_xml(b"\x89PNG\r\n\x1a\n") is None
