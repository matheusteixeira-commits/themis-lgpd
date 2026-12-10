"""Pré-visualização das páginas de um arquivo gerado.

Os formatos com páginas (PDF e imagens PNG e TIFF, inclusive com vários quadros) são os mesmos que
admitem tarja manual por região (ver :mod:`themis_lgpd.formatos.regioes`). A página é desenhada na
orientação em que é exibida, de modo que as frações de uma região marcada sobre a imagem valem para
o arquivo. Tudo acontece em memória.
"""

from __future__ import annotations

import io

#: Formatos gerados com páginas: têm pré-visualização e admitem tarja manual por região.
COM_PAGINAS = frozenset({"pdf", "png", "tiff"})

#: Escala da página do PDF na pré-visualização (1 ponto = 1,3 pixel; A4 ≈ 774 × 1094 px).
ESCALA_PDF = 1.3


def paginas(dados: bytes, formato: str) -> int:
    """Número de páginas que podem ser pré-visualizadas (0 quando o formato não tem páginas)."""
    if formato == "pdf":
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(dados)
        try:
            return len(doc)
        finally:
            doc.close()
    if formato in ("png", "tiff"):
        from PIL import Image

        with Image.open(io.BytesIO(dados)) as img:
            return getattr(img, "n_frames", 1)
    return 0


def pagina(dados: bytes, formato: str, indice: int):
    """Página ``indice`` (a partir de 0) como imagem RGB do Pillow.

    Raises:
        IndexError: a página não existe ou o formato não tem páginas.
    """
    if not 0 <= indice < paginas(dados, formato):
        raise IndexError(indice)
    if formato == "pdf":
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(dados)
        try:
            return doc[indice].render(scale=ESCALA_PDF).to_pil().convert("RGB")
        finally:
            doc.close()
    from PIL import Image

    with Image.open(io.BytesIO(dados)) as img:
        img.seek(indice)
        return img.convert("RGB")


def pagina_png(dados: bytes, formato: str, indice: int) -> bytes:
    """Página ``indice`` (a partir de 0) em PNG, para a pré-visualização na interface.

    Raises:
        IndexError: a página não existe ou o formato não tem páginas.
    """
    buf = io.BytesIO()
    pagina(dados, formato, indice).save(buf, "PNG", optimize=False)
    return buf.getvalue()
