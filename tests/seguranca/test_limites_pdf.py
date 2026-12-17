"""Memória da prévia e da rasterização de páginas de PDF."""

import io

import pytest
from _limite import dentro_do_limite, executar


def _pdf_pagina_grande(lado_pt: int) -> bytes:
    import pikepdf

    pdf = pikepdf.new()
    pdf.add_blank_page(page_size=(lado_pt, lado_pt))
    buf = io.BytesIO()
    pdf.save(buf)
    return buf.getvalue()


@pytest.mark.timeout(120)
def test_previa_de_pagina_pdf_tem_teto_de_pixels():
    m = executar("_alvos:chamar", "themis_lgpd.formatos.previa:pagina_png", _pdf_pagina_grande(14400), "pdf", 0,
                 segundos=60, mb=800, preparo="_alvos:anonimizador")
    assert dentro_do_limite(m), m
def _pdf_a0_com_cpf(paginas: int) -> bytes:
    from reportlab.lib.pagesizes import A0
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A0)
    for i in range(paginas):
        c.setFont("Helvetica", 14)
        c.drawString(100, 3000, f"Requerente: CPF 111.444.777-35, página {i + 1}")
        c.showPage()
    c.save()
    return buf.getvalue()


@pytest.mark.timeout(300)
def test_rasterizacao_de_paginas_cabe_na_memoria():
    m = executar("_alvos:arquivo", _pdf_a0_com_cpf(8), "a.pdf",
                 segundos=240, mb=1200, preparo="_alvos:anonimizador")
    assert dentro_do_limite(m), m
