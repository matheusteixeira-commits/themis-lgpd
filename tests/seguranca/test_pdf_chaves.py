"""Chaves fora da norma no catálogo e nas páginas não saem no PDF gerado, nem nas páginas copiadas sem tarja."""

import io
import os

import pikepdf

from themis_lgpd.formatos import VazamentoDetectado, anonimizar_arquivo

CPF = "111.444.777-35"


def _pdf_texto(texto: str) -> bytes:
    import reportlab
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(TTFont("Vera", os.path.join(os.path.dirname(reportlab.__file__), "fonts", "Vera.ttf")))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(600, 200))
    c.setFont("Vera", 24)
    c.drawString(40, 100, texto)
    c.showPage()
    c.save()
    return buf.getvalue()


def test_chave_fora_do_padrao_em_pagina_sem_tarja(anon):
    pdf = pikepdf.open(io.BytesIO(_pdf_texto("Relatório anual de atividades.")))
    pdf.pages[0].obj[pikepdf.Name("/Responsavel")] = pikepdf.String(f"Joana Prado CPF {CPF}")
    buf = io.BytesIO()
    pdf.save(buf)
    try:
        saida = anonimizar_arquivo(buf.getvalue(), "a.pdf", anon).dados
    except VazamentoDetectado:
        return
    with pikepdf.open(io.BytesIO(saida)) as novo:
        textos = [str(v) for obj in novo.objects for v in (obj.values() if isinstance(obj, pikepdf.Dictionary) else [])
                  if isinstance(v, pikepdf.String)]
    assert not any("Joana" in t for t in textos), textos


def test_chave_fora_do_padrao_no_catalogo(anon):
    pdf = pikepdf.open(io.BytesIO(_pdf_texto("Relatório anual de atividades.")))
    pdf.Root[pikepdf.Name("/Responsavel")] = pikepdf.String(f"Joana Prado CPF {CPF}")
    buf = io.BytesIO()
    pdf.save(buf)
    saida = anonimizar_arquivo(buf.getvalue(), "a.pdf", anon).dados
    with pikepdf.open(io.BytesIO(saida)) as novo:
        assert "/Responsavel" not in novo.Root
