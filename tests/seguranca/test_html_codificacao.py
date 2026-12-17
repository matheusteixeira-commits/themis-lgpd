"""Decodificação de páginas HTML e de corpos HTML de e-mail."""

from email.message import EmailMessage

from themis_lgpd.formatos import VazamentoDetectado, anonimizar_arquivo

CPF = "111.444.777-35"


def _saida(dados: bytes, nome: str, anon) -> bytes | None:
    try:
        return anonimizar_arquivo(dados, nome, anon).dados
    except VazamentoDetectado:
        return None


def _eml_html(charset: str) -> bytes:
    msg = EmailMessage()
    msg["Subject"] = "Requerimento"
    msg["From"] = "protocolo@orgao.gov.br"
    corpo = (f'<html><head><meta http-equiv="Content-Type" content="text/html; charset={charset}"></head>'
             "<body><p>Requerente: Sr. João Conceição Araújo, servidor.</p></body></html>")
    msg.set_content(corpo, subtype="html", charset=charset)
    return msg.as_bytes()


def test_corpo_html_de_email_com_charset_legado(anon):
    saida = _saida(_eml_html("iso-8859-1"), "a.eml", anon)
    if saida is None:
        return
    import email

    msg = email.message_from_bytes(saida)
    texto = " ".join(p.get_payload(decode=True).decode("utf-8", "replace") for p in msg.walk()
                     if p.get_content_type() == "text/html")
    assert "Concei" not in texto and "Ara" not in texto, texto


def test_pagina_declarando_utf16_sem_bom(anon):
    html = (f'<html><head><meta charset="utf-16"></head><body><p>Requerente Maria Souza, CPF {CPF}.</p>'
            "</body></html>").encode()
    saida = _saida(html, "a.html", anon)
    if saida is None:
        return
    revertido = saida.decode("utf-8", "ignore").encode("utf-16-le", "ignore")
    assert CPF.encode() not in revertido and CPF.encode() not in saida
