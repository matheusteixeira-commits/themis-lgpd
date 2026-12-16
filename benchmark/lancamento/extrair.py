"""Leitura independente dos documentos da base e dos arquivos produzidos pelo Themis.

A medição não usa os leitores do Themis: o texto de cada arquivo é extraído aqui, com bibliotecas de
uso geral, para que um defeito na leitura do Themis não esconda um dado que ficou no arquivo.

* TXT: o próprio conteúdo, em UTF-8.
* DOCX: o texto de todos os elementos ``w:t``, ``w:delText`` e ``w:instrText`` do corpo, dos
  cabeçalhos, dos rodapés de página e das notas de rodapé e de fim, nessa ordem, um parágrafo por
  linha (``w:br`` vira quebra de linha; ``w:tab``, tabulação). Também as propriedades do documento.
* XLSX: o valor de todas as células de todas as planilhas, linha a linha (openpyxl).
* PDF: a camada de texto de cada página (pdfplumber). A imagem da página é conferida à parte, pela
  cobertura das tarjas (ver ``medir.py``).
"""

from __future__ import annotations

import io
import re
import zipfile
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _texto_docx_parte(xml: bytes) -> str:
    raiz = ET.fromstring(xml)  # noqa: S314  # nosec B314 — arquivos da própria base ou gerados pelo Themis
    paragrafos = []
    for p in raiz.iter(f"{W}p"):
        partes = []
        for el in p.iter():
            if el.tag in (f"{W}t", f"{W}delText", f"{W}instrText"):
                partes.append(el.text or "")
            elif el.tag in (f"{W}br", f"{W}cr"):
                partes.append("\n")
            elif el.tag == f"{W}tab":
                partes.append("\t")
        paragrafos.append("".join(partes))
    return "\n".join(paragrafos)


def texto_docx(dados: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        nomes = z.namelist()
        ordem = ["word/document.xml"]
        for prefixo in ("word/header", "word/footer"):
            ordem += sorted(n for n in nomes if n.startswith(prefixo) and n.endswith(".xml"))
        ordem += [n for n in ("word/footnotes.xml", "word/endnotes.xml", "word/comments.xml") if n in nomes]
        textos = [_texto_docx_parte(z.read(n)) for n in ordem if n in nomes]
        for n in ("docProps/core.xml", "docProps/app.xml", "docProps/custom.xml"):
            if n in nomes:
                raiz = ET.fromstring(z.read(n))  # noqa: S314  # nosec B314
                textos.append("\n".join(t.strip() for t in raiz.itertext() if t.strip()))
    return "\n".join(textos)


def texto_xlsx(dados: bytes) -> str:
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(dados), data_only=False)
    linhas = []
    for ws in wb.worksheets:
        for row in ws.iter_rows(values_only=True):
            linhas.append("\t".join("" if c is None else str(c) for c in row))
    return "\n".join(linhas)


def texto_pdf(dados: bytes) -> str:
    import pdfplumber
    with pdfplumber.open(io.BytesIO(dados)) as pdf:
        return "\n".join(p.extract_text() or "" for p in pdf.pages)


def texto(dados: bytes, formato: str) -> str:
    if formato == "txt":
        return dados.decode("utf-8")
    if formato == "docx":
        return texto_docx(dados)
    if formato == "xlsx":
        return texto_xlsx(dados)
    if formato in ("pdf", "pdf_escaneado"):
        return texto_pdf(dados)
    raise ValueError(formato)


def padrao(trecho: str) -> re.Pattern:
    """Expressão que acha o trecho admitindo espaços e quebras de linha entre quaisquer caracteres."""
    chars = [re.escape(c) for c in trecho if not c.isspace()]
    return re.compile(r"\s*".join(chars))


def localizar(texto_doc: str, marcas: list[str]) -> list[tuple[int, int] | None]:
    """Posição de cada trecho, na ordem dada, a partir do fim do anterior encontrado.

    Se o trecho não estiver adiante do cursor, procura-o no documento inteiro (primeira ocorrência).
    """
    cursor, saida = 0, []
    for trecho in marcas:
        exp = padrao(trecho)
        m = exp.search(texto_doc, cursor) or exp.search(texto_doc)
        if m is None:
            saida.append(None)
            continue
        saida.append((m.start(), m.end()))
        cursor = max(cursor, m.end()) if m.start() >= cursor else cursor
    return saida
