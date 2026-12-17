"""A tarja de PDF cobre o desenho do valor, mesmo quando as métricas declaradas da fonte não correspondem a ele."""

import io
import os

import pikepdf
import pypdfium2 as pdfium
import pytest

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


def _metricas(dados: bytes, descent: int, ascent: int) -> bytes:
    pdf = pikepdf.open(io.BytesIO(dados))
    for f in pdf.pages[0].Resources.Font.values():
        if "/FontDescriptor" in f:
            f.FontDescriptor.Descent = descent
            f.FontDescriptor.Ascent = ascent
    buf = io.BytesIO()
    pdf.save(buf)
    return buf.getvalue()


def _cinza(dados: bytes):
    return pdfium.PdfDocument(dados)[0].render(scale=2).to_pil().convert("L")


def _fracao_visivel(original: bytes, saida: bytes) -> float:
    """Fração de fundo claro, na saída, dentro da caixa da tinta do número no original."""
    a = _cinza(original)
    b = _cinza(saida).resize(a.size)
    pa, pb = a.load(), b.load()
    w, h = a.size
    tinta = [(x, y) for x in range(w) for y in range(h) if pa[x, y] < 128]
    xs = sorted(x for x, _ in tinta)
    x0 = int(xs[0] + (xs[-1] - xs[0]) * 0.3)
    ys = [y for x, y in tinta if x >= x0]
    caixa = [(x, y) for x in range(x0, xs[-1] + 1) for y in range(min(ys), max(ys) + 1)]
    return sum(1 for p in caixa if pb[p] > 200) / len(caixa)


@pytest.mark.parametrize("metricas", [None, (3000, 4000), (-3000, -2000)])
def test_tarja_cobre_o_desenho_do_valor(anon, metricas):
    original = _pdf_texto(f"CPF {CPF}")
    if metricas:
        original = _metricas(original, *metricas)
    try:
        saida = anonimizar_arquivo(original, "a.pdf", anon).dados
    except VazamentoDetectado:
        return
    assert _fracao_visivel(original, saida) < 0.1
