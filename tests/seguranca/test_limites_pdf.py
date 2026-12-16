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
