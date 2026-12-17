"""Texto com codificação corrompida (mojibake) é corrigido sem perder as tarjas que dependem do documento inteiro."""

import pytest
from _docx import R, W, corpo, docx, paragrafo, tudo

from themis_lgpd.formatos import VazamentoDetectado, anonimizar_arquivo

CPF = "111.444.777-35"
LINHAS = ["Evolução clínica.", "EvoluÃ§Ã£o clÃ­nica."]


def _entregue_sem(dados: bytes, nome: str, anon, *proibidos: bytes) -> bytes | None:
    """Ou a verificação recusa o arquivo, ou nenhum dos valores aparece na saída."""
    try:
        res = anonimizar_arquivo(dados, nome, anon)
    except VazamentoDetectado:
        return None
    saida = tudo(res.dados) if nome.endswith(".docx") else res.dados
    for p in proibidos:
        assert p not in saida, p
    return saida


def _laudo(primeira_linha: str) -> bytes:
    cabecalho = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:hdr xmlns:w="{W}">'
                 + "".join(paragrafo(t) for t in ("Paciente: Maria Souza", f"CPF: {CPF}",
                                                  "Data de nascimento: 12/05/1980"))
                 + "</w:hdr>").encode()
    rel = f'<Relationship Id="rId5" Type="{R}/header" Target="header1.xml"/>'
    xml = corpo(paragrafo(primeira_linha) + paragrafo("Glicemia de jejum: 180 mg/dL; PA 150x95 mmHg.")
                + '<w:sectPr><w:headerReference w:type="default" r:id="rId5"/></w:sectPr>')
    return docx(xml, rels_documento=rel, extras={"word/header1.xml": cabecalho})


@pytest.mark.parametrize("primeira_linha", LINHAS)
def test_correcao_de_codificacao_mantem_as_tarjas_do_documento(anon, primeira_linha):
    saida = _entregue_sem(_laudo(primeira_linha), "a.docx", anon, b"180 mg/dL", b"150x95")
    assert saida is not None and "Evolução clínica.".encode() in saida


@pytest.mark.parametrize("primeira_linha", LINHAS)
def test_correcao_de_codificacao_em_html(anon, primeira_linha):
    html = ("<html><body><p>Paciente: Maria Souza</p><p>CPF: " + CPF + "</p><p>Data de nascimento: 12/05/1980</p>"
            f"<p>{primeira_linha}</p><p>Glicemia de jejum: 180 mg/dL; PA 150x95 mmHg.</p></body></html>")
    saida = _entregue_sem(html.encode(), "a.html", anon, b"180 mg/dL", b"150x95")
    assert saida is not None and "Ã".encode() not in saida
