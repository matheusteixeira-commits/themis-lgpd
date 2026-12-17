"""Atributos opcionais do DOCX que guardam data ou usuário não saem no arquivo anonimizado."""

from _docx import corpo, docx, paragrafo, tudo

from themis_lgpd.formatos import VazamentoDetectado, anonimizar_arquivo


def _entregue_sem(dados: bytes, anon, *proibidos: bytes) -> None:
    """Ou a verificação recusa o arquivo, ou nenhum dos valores aparece na saída."""
    try:
        res = anonimizar_arquivo(dados, "a.docx", anon)
    except VazamentoDetectado:
        return
    saida = tudo(res.dados)
    for p in proibidos:
        assert p not in saida, p


def test_data_do_seletor_de_data(anon):
    xml = corpo("<w:sdt><w:sdtPr><w:date w:fullDate=\"1980-05-12T00:00:00Z\"><w:dateFormat w:val=\"dd/MM/yyyy\"/>"
                "</w:date></w:sdtPr><w:sdtContent>" + paragrafo("Maria Souza, nascida em 12/05/1980")
                + "</w:sdtContent></w:sdt>")
    _entregue_sem(docx(xml), anon, b"1980-05-12")


def test_editor_de_intervalo_de_permissao(anon):
    xml = corpo('<w:permStart w:id="1" w:ed="joana.prado@orgao.gov.br"/>' + paragrafo("Relatório anual.")
                + '<w:permEnd w:id="1"/>')
    _entregue_sem(docx(xml), anon, b"joana.prado")
