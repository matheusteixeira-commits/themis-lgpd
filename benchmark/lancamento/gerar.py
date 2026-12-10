"""Gera a base fictícia de lançamento: documentos, gabarito e registro de congelamento.

Uso::

    python benchmark/lancamento/gerar.py [--semente 20261210] [--escala 1.0] [--saida benchmark/lancamento/base]
    python benchmark/lancamento/gerar.py --verificar [--saida ...]

A geração é determinística para a mesma semente e as mesmas versões de bibliotecas. ``--verificar``
relê cada documento gerado com o leitor independente (``extrair.py``) e confere que todo trecho do
gabarito está no arquivo, além de conferir dígitos verificadores, domínios de e-mail e hashes.

Ver ``LEIAME.md`` para o desenho da base.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import random
import re
import sys
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import extrair  # noqa: E402
import ficticio as fc  # noqa: E402
import modelos as M  # noqa: E402
from modelos import Seg  # noqa: E402

SEMENTE = 20261210
DATA_FIXA = datetime(2026, 1, 1, 0, 0, 0)

#: Frases (casos principais) por categoria. MENOR gera, em cada frase, de dois a três casos.
QUANTIDADES = {**{c: 1000 for g in ("formato_fixo", "sem_formato", "sensivel") for c in M.GRUPOS[g]},
               "MENOR": 600, "CARGO_UNICO": 334, "FUNCAO_LOTACAO": 333, "DATA_LOCAL": 333}

FORMAS = {"texto": 0.40, "caixa_alta": 0.10, "quebra_linha": 0.10, "tabela": 0.15, "rodape": 0.07,
          "erro_digitacao": 0.10, "escaneado": 0.08}
FRASES_POR_DOC = 13
FORMATOS_PROSA = {"txt": 0.30, "docx": 0.40, "pdf": 0.30}
TIPOS_DOC = ["parecer", "despacho", "peticao", "oficio", "ata", "decisao"]
SUPERESCRITO = "¹²³⁴⁵"


def sortear_forma(rng: random.Random, categoria: str) -> str:
    pesos = dict(FORMAS)
    if categoria not in M.COM_DV and categoria != "NOME":
        pesos["texto"] += pesos.pop("erro_digitacao")
    formas, p = zip(*pesos.items())
    return rng.choices(formas, p)[0]


# =================================================================================================
# Modelo do documento
# =================================================================================================

@dataclass
class Par:
    segs: list[Seg]
    negrito: bool = False
    centro: bool = False
    nota: int | None = None


@dataclass
class Tab:
    linhas: list[tuple[list[Seg], list[Seg]]]
    cabecalho: tuple[str, str] = ("Campo", "Informação")


@dataclass
class Doc:
    id: str
    tipo: str
    formato: str
    blocos: list = field(default_factory=list)
    notas: list[list[Seg]] = field(default_factory=list)


def _texto(segs: list[Seg]) -> str:
    return "".join(s.texto for s in segs)


def _maiusculas(segs: list[Seg]) -> None:
    for s in segs:
        s.texto = s.texto.upper()


def _quebrar(seg: Seg, rng: random.Random) -> None:
    """Insere uma quebra de linha dentro do trecho, de preferência num espaço ou separador."""
    t = seg.texto
    meio = len(t) / 2
    espacos = [i for i, c in enumerate(t) if c == " "]
    if espacos:
        i = min(espacos, key=lambda k: abs(k - meio))
        seg.texto = t[:i] + "\n" + t[i + 1:]
        return
    seps = [i for i, c in enumerate(t[:-1]) if c in ".-/@" and i > 0]
    i = min(seps, key=lambda k: abs(k - meio)) + 1 if seps else max(1, int(meio))
    seg.texto = t[:i] + "\n" + t[i:]


def frase(reg: M.Registro, rng: random.Random, categoria: str, forma: str) -> M.Frase:
    F = M.Frase(reg, rng, categoria, forma)
    M.FRASES[categoria](F)
    if forma == "caixa_alta":
        _maiusculas(F.segs)
    elif forma == "quebra_linha":
        alvo = next(s for s in F.segs if s.papel == "caso" and s.caso == F.principal.id)
        _quebrar(alvo, rng)
    return F


def paragrafo_padrao(reg: M.Registro, rng: random.Random, modelo: str | None = None) -> list[Seg]:
    modelo = modelo or rng.choice([p for p in M.PARAGRAFOS_PADRAO if "sensivel_generico" not in p])
    segs = []
    for parte in re.split(r"(\{\w+\})", modelo):
        m = re.fullmatch(r"\{(\w+)\}", parte)
        if m:
            segs.append(M.isca(reg, rng, m.group(1)))
        elif parte:
            segs.append(Seg(parte))
    return segs


def cabecalho(reg: M.Registro, rng: random.Random, tipo: str) -> list[Par]:
    orgao = M.isca(reg, rng, "orgao")
    orgao.texto = orgao.texto.upper()
    sigla = Seg(rng.choice(M.SIGLAS))
    if tipo == "parecer":
        return [Par([orgao], True, True),
                Par([Seg("PARECER Nº "), M.isca(reg, rng, "numero_documento"), Seg(" – "), sigla], True),
                Par([Seg("EMENTA: Acesso à informação. Dados pessoais. Restrição de acesso. Tarjamento.")])]
    if tipo == "despacho":
        return [Par([orgao], True, True), Par([Seg("DESPACHO")], True, True)]
    if tipo == "peticao":
        return [Par([Seg(f"EXCELENTÍSSIMO(A) SENHOR(A) JUIZ(A) DE DIREITO DA {rng.randint(1, 8)}ª VARA DA "
                         "FAZENDA PÚBLICA")], True)]
    if tipo == "oficio":
        return [Par([orgao], True, True),
                Par([Seg("Ofício nº "), M.isca(reg, rng, "numero_documento"), Seg(" – GAB/"), sigla]),
                Par([Seg("Brasília, "), M.isca(reg, rng, "data"), Seg(".")])]
    if tipo == "ata":
        return [Par([orgao], True, True),
                Par([Seg(f"ATA DA {rng.randint(1, 40)}ª REUNIÃO ORDINÁRIA DO CONSELHO GESTOR")], True, True)]
    return [Par([orgao], True, True), Par([Seg("DECISÃO")], True, True), Par([Seg("Vistos etc.")])]


def assinatura(reg: M.Registro, rng: random.Random, tipo: str, forma: str) -> list[Par]:
    nome, g = fc.nome(rng)
    c = reg.caso("NOME", forma, contexto="assinatura")
    linhas = [Par([Seg(nome, "caso", c.id)], centro=True)]
    if tipo == "peticao":
        linhas.append(Par([Seg("OAB/DF nº "), Seg(f"{rng.randint(10000, 79999)}", "neutro")], centro=True))
    else:
        linhas.append(Par([M.isca(reg, rng, "cargo", g)], centro=True))
        linhas.append(Par([Seg("Matrícula "), Seg(f"{rng.randint(100, 299)}.{rng.randint(100, 999)}-{rng.randint(0, 9)}",
                                                  "neutro")], centro=True))
    return linhas


def montar_doc(reg: M.Registro, rng: random.Random, doc_id: str, formato: str, frases: list[M.Frase]) -> Doc:
    tipo = rng.choice(TIPOS_DOC)
    doc = Doc(doc_id, tipo, formato)
    doc.blocos.extend(cabecalho(reg, rng, tipo))
    forma_assinatura = "escaneado" if formato == "pdf_escaneado" else "texto"
    if tipo == "ata":
        presentes = [Seg("Presentes: ")]
        for k in range(rng.randint(2, 4)):
            nome, _ = fc.nome(rng)
            c = reg.caso("NOME", forma_assinatura, contexto="ata")
            presentes += [Seg(", " if k else ""), Seg(nome, "caso", c.id)]
        doc.blocos.append(Par(presentes + [Seg(".")]))
    doc.blocos.append(Par(paragrafo_padrao(reg, rng)))

    prosa = [f for f in frases if f.forma not in ("tabela", "rodape")]
    linhas = [f for f in frases if f.forma == "tabela"]
    notas = [f for f in frases if f.forma == "rodape"]
    rng.shuffle(prosa)

    corpo: list = []
    grupo: list[Seg] = []
    for f in prosa:
        if f.forma == "caixa_alta":
            if grupo:
                corpo.append(Par(grupo))
                grupo = []
            corpo.append(Par(f.segs))
            continue
        grupo += ([Seg(" ")] if grupo else []) + f.segs
        if rng.random() < 0.45:
            corpo.append(Par(grupo))
            grupo = []
            if rng.random() < 0.4:
                corpo.append(Par(paragrafo_padrao(reg, rng)))
    if grupo:
        corpo.append(Par(grupo))
    if rng.random() < 0.55:
        modelo = rng.choice([p for p in M.PARAGRAFOS_PADRAO if "sensivel_generico" in p])
        corpo.insert(rng.randint(0, len(corpo)), Par(paragrafo_padrao(reg, rng, modelo)))
    if linhas:
        pos = rng.randint(0, len(corpo))
        corpo[pos:pos] = [Par([Seg("Constam do cadastro as seguintes informações:")]),
                          Tab([(f.rotulo, f.segs) for f in linhas])]
    for k, f in enumerate(notas, 1):
        alvo = Par(paragrafo_padrao(reg, rng), nota=k)
        corpo.insert(rng.randint(0, len(corpo)), alvo)
        doc.notas.append(f.segs)
    doc.blocos.extend(corpo)
    doc.blocos.append(Par([Seg(rng.choice(M.PARAGRAFOS_LIVRES))]))
    if tipo != "ata":
        doc.blocos.extend(assinatura(reg, rng, tipo, forma_assinatura))
    return doc


def montar_planilha(reg: M.Registro, rng: random.Random, doc_id: str, frases: list[M.Frase]) -> Doc:
    doc = Doc(doc_id, "planilha", "xlsx")
    orgao = M.isca(reg, rng, "orgao")
    doc.blocos.append(Par([orgao, Seg(" – controle de atendimentos")]))
    doc.blocos.append(Tab([(f.rotulo, f.segs) for f in frases]))
    nome, _ = fc.nome(rng)
    c = reg.caso("NOME", "tabela", contexto="responsavel")
    doc.blocos.append(Par([Seg("Responsável pelo preenchimento: "), Seg(nome, "caso", c.id)]))
    return doc


# =================================================================================================
# Renderização: TXT, DOCX, XLSX
# =================================================================================================

def render_txt(doc: Doc) -> tuple[bytes, list[Seg]]:
    linhas, ordem = [], []
    for b in doc.blocos:
        if isinstance(b, Par):
            linhas.append(_texto(b.segs) + (SUPERESCRITO[b.nota - 1] if b.nota else ""))
            ordem += b.segs
        else:
            linhas.append(f"{b.cabecalho[0]} | {b.cabecalho[1]}")
            for rot, val in b.linhas:
                linhas.append(f"{_texto(rot)} | {_texto(val)}")
                ordem += rot + val
        linhas.append("")
    if doc.notas:
        linhas.append("__________")
        for k, n in enumerate(doc.notas, 1):
            linhas.append(f"{SUPERESCRITO[k - 1]} {_texto(n)}")
            ordem += n
    return ("\n".join(linhas) + "\n").encode("utf-8"), ordem


#: Partes opcionais do modelo do python-docx, retiradas para reduzir o tamanho da base.
_PARTES_DISPENSAVEIS = ("word/stylesWithEffects.xml", "docProps/thumbnail.jpeg")


def _zip_fixo(dados: bytes) -> bytes:
    """Regrava o pacote OOXML com datas fixas, para que o arquivo seja reprodutível byte a byte."""
    entrada = zipfile.ZipFile(io.BytesIO(dados))
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as z:
        for info in entrada.infolist():
            if info.filename in _PARTES_DISPENSAVEIS:
                continue
            conteudo = entrada.read(info.filename)
            if info.filename == "docProps/core.xml":
                conteudo = re.sub(rb"(<dcterms:(?:created|modified)[^>]*>)[^<]*", rb"\g<1>2026-01-01T00:00:00Z", conteudo)
            if info.filename.endswith(".rels") or info.filename == "[Content_Types].xml":
                for parte in _PARTES_DISPENSAVEIS:
                    alvo = re.escape(parte.split("/", 1)[1] if parte.startswith("word/") else parte).encode()
                    conteudo = re.sub(rb"<(?:Relationship|Override)\b[^>]*\"/?(?:word/)?" + alvo + rb"\"[^>]*/>", b"",
                                      conteudo)
            zi = zipfile.ZipInfo(info.filename, date_time=(2026, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, conteudo)
    return saida.getvalue()


def _runs(paragrafo, segs: list[Seg], negrito: bool = False) -> None:
    for s in segs:
        partes = s.texto.split("\n")
        run = paragrafo.add_run(partes[0])
        run.bold = negrito
        for parte in partes[1:]:
            run.add_break()
            run.add_text(parte)


def render_docx(doc: Doc) -> tuple[bytes, list[Seg]]:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    from docx.oxml import parse_xml

    d = Document()
    cp = d.core_properties
    cp.author = cp.last_modified_by = cp.comments = cp.title = cp.subject = cp.keywords = ""
    cp.created = cp.modified = DATA_FIXA
    cp.revision = 1
    ordem: list[Seg] = []
    for b in doc.blocos:
        if isinstance(b, Par):
            p = d.add_paragraph()
            if b.centro:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _runs(p, b.segs, b.negrito)
            ordem += b.segs
            if b.nota:
                p._p.append(parse_xml(
                    f'<w:r xmlns:w="{extrair.W[1:-1]}"><w:rPr><w:vertAlign w:val="superscript"/></w:rPr>'
                    f'<w:footnoteReference w:id="{b.nota}"/></w:r>'))
        else:
            t = d.add_table(rows=1, cols=2)
            t.style = "Table Grid"
            for celula, texto in zip(t.rows[0].cells, b.cabecalho):
                _runs(celula.paragraphs[0], [Seg(texto)], True)
            for rot, val in b.linhas:
                c1, c2 = t.add_row().cells
                _runs(c1.paragraphs[0], rot)
                _runs(c2.paragraphs[0], val)
                ordem += rot + val
    if doc.notas:
        w = extrair.W[1:-1]
        notas = "".join(
            f'<w:footnote w:id="{k}"><w:p><w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:footnoteRef/>'
            f'</w:r><w:r><w:t xml:space="preserve"> {escape(_texto(n))}</w:t></w:r></w:p></w:footnote>'
            for k, n in enumerate(doc.notas, 1))
        xml = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:footnotes xmlns:w="{w}">'
               f'<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
               f'<w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:r><w:continuationSeparator/></w:r>'
               f'</w:p></w:footnote>{notas}</w:footnotes>')
        parte = Part(PackURI("/word/footnotes.xml"),
                     "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml",
                     xml.encode("utf-8"), d.part.package)
        d.part.relate_to(parte, RT.FOOTNOTES)
        for n in doc.notas:
            ordem += n
    buf = io.BytesIO()
    d.save(buf)
    return _zip_fixo(buf.getvalue()), ordem


def render_xlsx(doc: Doc) -> tuple[bytes, list[Seg]]:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    wb.properties.creator = wb.properties.lastModifiedBy = ""
    wb.properties.created = wb.properties.modified = DATA_FIXA
    ws = wb.active
    ws.title = "Controle"
    ordem: list[Seg] = []
    titulo, tabela, rodape = doc.blocos
    ws.append([_texto(titulo.segs)])
    ws["A1"].font = Font(bold=True)
    ordem += titulo.segs
    ws.append(["Item", tabela.cabecalho[0], tabela.cabecalho[1]])
    for k, (rot, val) in enumerate(tabela.linhas, 1):
        ws.append([k, _texto(rot), _texto(val)])
        ordem += rot + val
    ws.append([])
    ws.append([_texto(rodape.segs)])
    ordem += rodape.segs
    ws.column_dimensions["B"].width = 28
    ws.column_dimensions["C"].width = 70
    buf = io.BytesIO()
    wb.save(buf)
    return _zip_fixo(buf.getvalue()), ordem


# =================================================================================================
# Renderização: PDF com texto e PDF escaneado
# =================================================================================================

LARG, ALT = 595.2756, 841.8898  # A4 em pontos
MARG_E, MARG_D, MARG_S, MARG_I = 70.87, 56.69, 70.87, 62.0
CORPO, ENTRELINHA = 11.0, 15.0
NOTA, ENTRE_NOTA = 8.5, 11.0
TAB, ENTRE_TAB, PAD = 10.0, 13.0, 4.0
COL1 = 150.0
DPI_ESCANEADO = 200


def _fontes() -> None:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    if "Vera" in pdfmetrics.getRegisteredFontNames():
        return
    pdfmetrics.registerFont(TTFont("Vera", "Vera.ttf"))
    pdfmetrics.registerFont(TTFont("VeraBd", "VeraBd.ttf"))


def _largura(texto: str, fonte: str, tam: float) -> float:
    from reportlab.pdfbase import pdfmetrics
    return pdfmetrics.stringWidth(texto, fonte, tam)


@dataclass
class Frag:
    """Uma linha de texto desenhada: posição da linha de base (do topo), fonte e o segmento de cada letra."""
    pagina: int
    x: float
    y: float
    fonte: str
    tam: float
    texto: str
    segs: list  # Seg ou None, por caractere


def _quebrar_linhas(chars: list[tuple[str, Seg | None]], largura: float, fonte: str, tam: float):
    """Quebra em linhas que cabem na largura; ``\\n`` força a quebra. Devolve listas de (letra, seg)."""
    tokens, atual = [], []
    for ch, s in chars:
        if ch == "\n":
            tokens += [atual, None]
            atual = []
        elif ch == " ":
            atual.append((ch, s))
            tokens.append(atual)
            atual = []
        else:
            atual.append((ch, s))
    tokens.append(atual)

    def larg(cs):
        return _largura("".join(c for c, _ in cs).rstrip(" "), fonte, tam)

    linhas, linha = [], []
    for tok in tokens:
        if tok is None:
            linhas.append(linha)
            linha = []
            continue
        if not linha or larg(linha + tok) <= largura:
            linha = linha + tok
            while larg(linha) > largura and len(linha) > 1:  # palavra maior que a linha
                k = len(linha) - 1
                while k > 1 and larg(linha[:k]) > largura:
                    k -= 1
                linhas.append(linha[:k])
                linha = linha[k:]
        else:
            linhas.append(linha)
            linha = tok
    linhas.append(linha)
    saida = []
    for ln in linhas:
        while ln and ln[-1][0] == " ":
            ln = ln[:-1]
        saida.append(ln)
    return saida


def _chars(segs: list[Seg]) -> list[tuple[str, Seg | None]]:
    return [(ch, s) for s in segs for ch in s.texto]


def layout(doc: Doc, regular: str = "Vera", negrito: str = "VeraBd") -> tuple[list[Frag], list[tuple], int]:
    """Distribui o documento em páginas. Devolve fragmentos, bordas de tabela e número de páginas."""
    _fontes()
    frags: list[Frag] = []
    bordas: list[tuple] = []  # (pagina, x0, y0, x1, y1) em pontos, y do topo
    pagina, y = 0, MARG_S
    reserva = {0: 0.0}
    largura = LARG - MARG_E - MARG_D
    notas_pagina: dict[int, list[int]] = defaultdict(list)
    notas_linhas = {k: _quebrar_linhas(_chars([Seg(SUPERESCRITO[k - 1] + " ")] + n), largura, regular, NOTA)
                    for k, n in enumerate(doc.notas, 1)}

    def limite():
        return ALT - MARG_I - reserva.get(pagina, 0.0)

    def nova_pagina():
        nonlocal pagina, y
        pagina += 1
        y = MARG_S
        reserva.setdefault(pagina, 0.0)

    for b in doc.blocos:
        if isinstance(b, Par):
            fonte = negrito if b.negrito else regular
            chars = _chars(b.segs) + ([(SUPERESCRITO[b.nota - 1], None)] if b.nota else [])
            linhas = _quebrar_linhas(chars, largura, fonte, CORPO)
            espaco_nota = ENTRE_NOTA * len(notas_linhas[b.nota]) + 12 if b.nota else 0.0
            pagina_inicio = pagina
            reserva[pagina] = reserva.get(pagina, 0.0) + espaco_nota  # a nota fica na página da chamada
            for ln in linhas:
                if y + ENTRELINHA > limite():
                    nova_pagina()
                y += ENTRELINHA
                texto = "".join(c for c, _ in ln)
                x = MARG_E + (largura - _largura(texto, fonte, CORPO)) / 2 if b.centro else MARG_E
                frags.append(Frag(pagina, x, y, fonte, CORPO, texto, [s for _, s in ln]))
            if b.nota:
                if pagina != pagina_inicio:  # a chamada caiu na página seguinte: a nota vai com ela
                    reserva[pagina_inicio] -= espaco_nota
                    reserva[pagina] = reserva.get(pagina, 0.0) + espaco_nota
                notas_pagina[pagina].append(b.nota)
            y += 6
        else:
            linhas_tab = [([(t, None) for t in b.cabecalho[0]], [(t, None) for t in b.cabecalho[1]], True)]
            linhas_tab += [(_chars(r), _chars(v), False) for r, v in b.linhas]
            larg2 = largura - COL1
            for rot, val, cab in linhas_tab:
                fonte = negrito if cab else regular
                l1 = _quebrar_linhas(rot, COL1 - 2 * PAD, fonte, TAB)
                l2 = _quebrar_linhas(val, larg2 - 2 * PAD, fonte, TAB)
                altura = max(len(l1), len(l2)) * ENTRE_TAB + 2 * PAD
                if y + altura > limite():
                    nova_pagina()
                for x0, lns in ((MARG_E, l1), (MARG_E + COL1, l2)):
                    yy = y + PAD
                    for ln in lns:
                        yy += ENTRE_TAB
                        frags.append(Frag(pagina, x0 + PAD, yy - 3, fonte, TAB, "".join(c for c, _ in ln),
                                          [s for _, s in ln]))
                bordas.append((pagina, MARG_E, y, MARG_E + COL1, y + altura))
                bordas.append((pagina, MARG_E + COL1, y, MARG_E + largura, y + altura))
                y += altura
            y += 8
    # notas no pé de cada página
    for pag, ks in notas_pagina.items():
        total = sum(len(notas_linhas[k]) for k in ks) * ENTRE_NOTA
        yy = ALT - MARG_I - total + 4
        bordas.append((pag, MARG_E, yy - 8, MARG_E + 120, yy - 8))  # filete
        for k in ks:
            for ln in notas_linhas[k]:
                yy += ENTRE_NOTA
                frags.append(Frag(pag, MARG_E, yy - 2, regular, NOTA, "".join(c for c, _ in ln), [s for _, s in ln]))
    return frags, bordas, pagina + 1


def _ordem_frags(frags: list[Frag]) -> list[Seg]:
    """Segmentos na ordem de leitura (página, linha, coluna), como a extração de texto os encontra."""
    vistos, ordem = set(), []
    for f in sorted(frags, key=lambda f: (f.pagina, round(f.y, 1), f.x)):
        for s in f.segs:
            if s is not None and id(s) not in vistos:
                vistos.add(id(s))
                ordem.append(s)
    return ordem


def _caixas(frags: list[Frag]) -> dict[int, list]:
    """Para cada segmento marcado, os pedaços desenhados: [página, x, y, tamanho, fonte, texto]."""
    caixas: dict[int, list] = defaultdict(list)
    for f in frags:
        i = 0
        while i < len(f.segs):
            s = f.segs[i]
            if s is None or s.papel == "t":
                i += 1
                continue
            j = i
            while j < len(f.segs) and f.segs[j] is s:
                j += 1
            x = f.x + _largura(f.texto[:i], f.fonte, f.tam)
            caixas[id(s)].append([f.pagina, round(x, 3), round(f.y, 3), f.tam, f.fonte, f.texto[i:j]])
            i = j
    return caixas


def render_pdf(doc: Doc) -> tuple[bytes, list[Seg], dict, list[Frag]]:
    """PDF com camada de texto, nas fontes padrão Helvetica (sem fonte embutida)."""
    from reportlab.pdfgen.canvas import Canvas
    frags, bordas, paginas = layout(doc, "Helvetica", "Helvetica-Bold")
    buf = io.BytesIO()
    c = Canvas(buf, pagesize=(LARG, ALT), invariant=1, pageCompression=1)
    c.setTitle("")
    c.setAuthor("")
    c.setCreator("")
    c.setProducer("")
    for p in range(paginas):
        for f in (f for f in frags if f.pagina == p):
            c.setFont(f.fonte, f.tam)
            c.drawString(f.x, ALT - f.y, f.texto)
        c.setLineWidth(0.5)
        for pag, x0, y0, x1, y1 in bordas:
            if pag == p:
                if y0 == y1:
                    c.line(x0, ALT - y0, x1, ALT - y1)
                else:
                    c.rect(x0, ALT - y1, x1 - x0, y1 - y0)
        c.showPage()
    c.save()
    return buf.getvalue(), _ordem_frags(frags), _caixas(frags), frags


def _fonte_pil(nome: str, tam_px: float):
    import reportlab
    from PIL import ImageFont
    caminho = Path(reportlab.__file__).parent / "fonts" / ("VeraBd.ttf" if nome == "VeraBd" else "Vera.ttf")
    return ImageFont.truetype(str(caminho), size=max(1, round(tam_px)))


def _imagem_g4(img) -> bytes:
    """Imagem de 1 bit codificada em CCITT G4, numa só faixa (o fluxo que o PDF aceita)."""
    from PIL import Image
    buf = io.BytesIO()
    img.save(buf, "TIFF", compression="group4", tiffinfo={278: img.height})
    buf.seek(0)
    t = Image.open(buf)
    offsets, tamanhos = t.tag_v2[273], t.tag_v2[279]
    if len(offsets) != 1:
        raise RuntimeError("TIFF G4 com mais de uma faixa")
    return buf.getvalue()[offsets[0]:offsets[0] + tamanhos[0]]


def render_escaneado(doc: Doc, rng: random.Random) -> tuple[bytes, list[Seg], dict, dict, list[Frag]]:
    """PDF só com imagem, como o de um digitalizador.

    Em 70% dos documentos, preto e branco a 200 dpi (1 bit, CCITT G4): a página é borrada, recebe ruído
    e é binarizada por um limiar, o que engrossa ou afina as letras. Nos demais, tons de cinza a 150 dpi
    (JPEG), com fundo acinzentado, manchas e compressão forte. Os parâmetros variam por documento e
    ficam no gabarito.
    """
    import numpy as np
    import pikepdf
    from PIL import Image, ImageDraw, ImageFilter

    frags, bordas, paginas = layout(doc)
    if rng.random() < 0.7:
        q = {"modo": "pb", "dpi": 200, "desfoque": round(rng.uniform(0.5, 1.0), 2),
             "ruido": round(rng.uniform(10, 30), 1), "limiar": rng.randint(125, 165)}
    else:
        q = {"modo": "cinza", "dpi": 150, "desfoque": round(rng.uniform(0.4, 1.0), 2),
             "manchas": round(rng.uniform(0.0005, 0.003), 4), "fundo": round(rng.uniform(225, 250), 1),
             "jpeg": rng.randint(35, 65)}
    escala = q["dpi"] / 72
    tam_img = (round(LARG * escala), round(ALT * escala))
    gerador = np.random.default_rng(rng.randrange(2 ** 32))
    fontes: dict = {}
    pdf = pikepdf.new()
    for p in range(paginas):
        img = Image.new("L", tam_img, 255)
        dr = ImageDraw.Draw(img)
        for f in (f for f in frags if f.pagina == p):
            chave = (f.fonte, f.tam)
            if chave not in fontes:
                fontes[chave] = _fonte_pil(f.fonte, f.tam * escala)
            for i, ch in enumerate(f.texto):
                x = (f.x + _largura(f.texto[:i], f.fonte, f.tam)) * escala
                dr.text((x, f.y * escala), ch, font=fontes[chave], fill=0, anchor="ls")
        for pag, x0, y0, x1, y1 in bordas:
            if pag == p:
                dr.rectangle([x0 * escala, y0 * escala, x1 * escala, y1 * escala], outline=0, width=1)
        arr = np.asarray(img.filter(ImageFilter.GaussianBlur(q["desfoque"])), dtype=np.float32)
        if q["modo"] == "pb":
            arr = arr + gerador.normal(0, q["ruido"], arr.shape)
            bits = Image.fromarray(np.where(arr > q["limiar"], 255, 0).astype(np.uint8)).convert("1")
            dados = _imagem_g4(bits)
            imagem = pikepdf.Stream(pdf, dados)
            imagem.Type, imagem.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
            imagem.Width, imagem.Height = tam_img
            imagem.ColorSpace, imagem.BitsPerComponent = pikepdf.Name.DeviceGray, 1
            imagem.Filter = pikepdf.Name.CCITTFaxDecode
            imagem.DecodeParms = pikepdf.Dictionary(K=-1, Columns=tam_img[0], Rows=tam_img[1], BlackIs1=True)
        else:
            arr = arr * (q["fundo"] / 255)
            manchas = gerador.random(arr.shape) < q["manchas"]
            arr[manchas] = gerador.uniform(0, 120, int(manchas.sum()))
            jpeg = io.BytesIO()
            Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "L").save(jpeg, "JPEG", quality=q["jpeg"])
            imagem = pikepdf.Stream(pdf, jpeg.getvalue())
            imagem.Type, imagem.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
            imagem.Width, imagem.Height = tam_img
            imagem.ColorSpace, imagem.BitsPerComponent = pikepdf.Name.DeviceGray, 8
            imagem.Filter = pikepdf.Name.DCTDecode
        conteudo = pikepdf.Stream(pdf, f"q {LARG:.4f} 0 0 {ALT:.4f} 0 0 cm /Im0 Do Q".encode())
        pagina = pikepdf.Dictionary(Type=pikepdf.Name.Page, MediaBox=[0, 0, LARG, ALT], Contents=conteudo,
                                    Resources=pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=imagem)))
        pdf.pages.append(pikepdf.Page(pagina))
    buf = io.BytesIO()
    pdf.save(buf, static_id=True, compress_streams=True)
    return buf.getvalue(), _ordem_frags(frags), _caixas(frags), q, frags


# =================================================================================================
# Geração
# =================================================================================================

def _cotas(total: int, partes: int, rng: random.Random) -> list[int]:
    base = [total // partes] * partes
    for i in rng.sample(range(partes), total % partes):
        base[i] += 1
    return base


def gerar(semente: int, escala: float, saida: Path) -> None:
    rng = random.Random(semente)  # dados fictícios reprodutíveis, não segredos  # nosec B311
    reg = M.Registro()

    pedidos = [(cat, sortear_forma(rng, cat)) for cat, n in QUANTIDADES.items()
               for _ in range(max(1, round(n * escala)))]
    rng.shuffle(pedidos)
    frases = [frase(reg, rng, cat, forma) for cat, forma in pedidos]

    escaneadas = [f for f in frases if f.forma == "escaneado"]
    tabelas = [f for f in frases if f.forma == "tabela"]
    planilha = [f for f in tabelas if rng.random() < 0.4]
    em_planilha = {id(f) for f in planilha}
    tab_doc = [f for f in tabelas if id(f) not in em_planilha]
    notas = [f for f in frases if f.forma == "rodape"]
    prosa = [f for f in frases if f.forma not in ("escaneado", "tabela", "rodape")]

    n_docs = max(math.ceil(len(prosa) / FRASES_POR_DOC), math.ceil(len(notas) / 2), 1)
    cp, ct, cn = _cotas(len(prosa), n_docs, rng), _cotas(len(tab_doc), n_docs, rng), _cotas(len(notas), n_docs, rng)
    docs: list[Doc] = []
    formatos, pesos = zip(*FORMATOS_PROSA.items())
    for k in range(n_docs):
        grupo = [prosa.pop() for _ in range(cp[k])] + [tab_doc.pop() for _ in range(ct[k])] + \
                [notas.pop() for _ in range(cn[k])]
        docs.append(montar_doc(reg, rng, "", rng.choices(formatos, pesos)[0], grupo))
    while escaneadas:
        n = min(len(escaneadas), rng.randint(6, 8))
        docs.append(montar_doc(reg, rng, "", "pdf_escaneado", [escaneadas.pop() for _ in range(n)]))
    while planilha:
        n = min(len(planilha), rng.randint(15, 30))
        docs.append(montar_planilha(reg, rng, "", [planilha.pop() for _ in range(n)]))
    rng.shuffle(docs)

    pasta = saida / "documentos"
    pasta.mkdir(parents=True, exist_ok=True)
    for antigo in pasta.iterdir():
        antigo.unlink()
    extensao = {"txt": "txt", "docx": "docx", "xlsx": "xlsx", "pdf": "pdf", "pdf_escaneado": "pdf"}
    gabarito, hashes, paginas = [], {}, []
    for n, doc in enumerate(docs, 1):
        doc.id = f"d{n:05d}"
        caixas: dict = {}
        qualidade, frags = None, None
        if doc.formato == "txt":
            dados, ordem = render_txt(doc)
        elif doc.formato == "docx":
            dados, ordem = render_docx(doc)
        elif doc.formato == "xlsx":
            dados, ordem = render_xlsx(doc)
        elif doc.formato == "pdf":
            dados, ordem, caixas, frags = render_pdf(doc)
        else:
            dados, ordem, caixas, qualidade, frags = render_escaneado(doc, rng)
        nome = f"{doc.id}_{doc.tipo}.{extensao[doc.formato]}"
        (pasta / nome).write_bytes(dados)
        hashes[f"documentos/{nome}"] = hashlib.sha256(dados).hexdigest()
        gabarito.append(_registro(doc, nome, ordem, caixas, reg))
        if qualidade:
            gabarito[-1]["digitalizacao"] = qualidade
        if frags:
            paginas.append({"doc": doc.id, "linhas": [_linha(f) for f in frags]})
        if n % 200 == 0:
            print(f"  {n}/{len(docs)} documentos", flush=True)

    for arquivo, registros in (("gabarito.jsonl", gabarito), ("paginas.jsonl", paginas)):
        linhas = "".join(json.dumps(g, ensure_ascii=False, separators=(",", ":")) + "\n" for g in registros)
        (saida / arquivo).write_text(linhas, encoding="utf-8", newline="\n")
        hashes[arquivo] = hashlib.sha256(linhas.encode("utf-8")).hexdigest()
    resumo = _resumo(gabarito)
    (saida / "RESUMO.json").write_text(json.dumps(resumo, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
                                       newline="\n")
    total = hashlib.sha256("".join(f"{k} {v}\n" for k, v in sorted(hashes.items())).encode()).hexdigest()
    congelamento = {"semente": semente, "escala": escala, "documentos": len(docs),
                    "casos": resumo["casos_total"], "iscas": resumo["iscas_total"],
                    "versoes": _versoes(), "sha256_total": total, "arquivos": dict(sorted(hashes.items()))}
    (saida / "CONGELAMENTO.json").write_text(json.dumps(congelamento, ensure_ascii=False, indent=1) + "\n",
                                             encoding="utf-8", newline="\n")
    print(f"{len(docs)} documentos, {resumo['casos_total']} casos, {resumo['iscas_total']} iscas; sha256 {total}")


_PAPEL = {None: ".", "t": ".", "caso": "c", "isca": "i", "neutro": "n"}


def _linha(f: Frag) -> list:
    """Linha desenhada na página, com o papel de cada letra (``.`` texto comum, ``c`` caso, ``i`` isca,
    ``n`` neutro) — usada para achar tarjas sobre texto comum (falsos positivos) nos PDFs."""
    papeis = "".join(_PAPEL[s.papel if s is not None else None] for s in f.segs)
    return [f.pagina, round(f.x, 3), round(f.y, 3), f.tam, f.fonte, f.texto, papeis]


def _registro(doc: Doc, nome: str, ordem: list[Seg], caixas: dict, reg: M.Registro) -> dict:
    """Entrada do gabarito: casos e iscas do documento e os trechos marcados em ordem de leitura."""
    marcas, casos, iscas = [], {}, {}
    for s in ordem:
        if s.papel == "t":
            continue
        m = {"papel": s.papel, "texto": s.texto}
        if s.papel == "caso":
            c = reg.casos[s.caso]
            m["id"] = c.id
            casos.setdefault(c.id, {"categoria": c.categoria, "grupo": c.grupo, "forma": c.forma,
                                    **{k: v for k, v in c.meta.items() if v is not None}})
        elif s.papel == "isca":
            m["id"] = s.caso
            iscas[s.caso] = {"tipo": s.tipo}
        if id(s) in caixas:
            m["caixas"] = caixas[id(s)]
        marcas.append(m)
    return {"doc": doc.id, "arquivo": f"documentos/{nome}", "formato": doc.formato, "tipo": doc.tipo,
            "casos": casos, "iscas": iscas, "marcas": marcas}


def _resumo(gabarito: list[dict]) -> dict:
    por_cat: Counter = Counter()
    por_forma: dict = defaultdict(Counter)
    por_formato: dict = defaultdict(Counter)
    iscas: Counter = Counter()
    formatos: Counter = Counter()
    for g in gabarito:
        formatos[g["formato"]] += 1
        for c in g["casos"].values():
            por_cat[c["categoria"]] += 1
            por_forma[c["categoria"]][c["forma"]] += 1
            por_formato[c["categoria"]][g["formato"]] += 1
        for i in g["iscas"].values():
            iscas[i["tipo"]] += 1
    return {"documentos": len(gabarito), "documentos_por_formato": dict(sorted(formatos.items())),
            "casos_total": sum(por_cat.values()), "iscas_total": sum(iscas.values()),
            "casos_por_categoria": {k: por_cat[k] for k in sorted(por_cat)},
            "casos_por_forma": {k: dict(sorted(v.items())) for k, v in sorted(por_forma.items())},
            "casos_por_formato": {k: dict(sorted(v.items())) for k, v in sorted(por_formato.items())},
            "iscas_por_tipo": dict(sorted(iscas.items()))}


def _versoes() -> dict:
    from importlib.metadata import version
    return {p: version(p) for p in ("faker", "python-docx", "openpyxl", "reportlab", "pillow", "numpy", "pikepdf",
                                    "pdfplumber")} | {"python": sys.version.split()[0]}


# =================================================================================================
# Verificação da base
# =================================================================================================

_DV = {"CPF": "cpf_valido", "CNPJ_MEI": "cnpj_valido", "CNH": "cnh_valida", "TITULO_ELEITOR": "titulo_eleitor_valido",
       "PIS_NIS": "pis_valido", "CNS": "cns_valido"}


def verificar(saida: Path) -> int:
    from themis_lgpd import validadores as v
    cong = json.loads((saida / "CONGELAMENTO.json").read_text(encoding="utf-8"))
    problemas = []
    for rel, h in cong["arquivos"].items():
        if hashlib.sha256((saida / rel).read_bytes()).hexdigest() != h:
            problemas.append(f"hash diferente: {rel}")
    nao_achados, divididos = Counter(), Counter()
    for linha in (saida / "gabarito.jsonl").read_text(encoding="utf-8").splitlines():
        g = json.loads(linha)
        dados = (saida / g["arquivo"]).read_bytes()
        # dígitos verificadores e domínios
        trechos = defaultdict(list)
        for m in g["marcas"]:
            if m["papel"] == "caso":
                trechos[m["id"]].append(m["texto"])
        for cid, c in g["casos"].items():
            valor = re.sub(r"\s", "", trechos[cid][0]) if trechos[cid] else ""
            func = _DV.get(c["categoria"]) or ("processo_cnj_valido" if c.get("subtipo") == "cnj" else None)
            if func:
                ok = getattr(v, func)(valor)
                if ok == (c["forma"] == "erro_digitacao"):
                    problemas.append(f"{g['doc']} {cid} {c['categoria']} {c['forma']}: DV {'válido' if ok else 'inválido'}"
                                     f" ({valor})")
            if c["categoria"] == "EMAIL" and not re.search(r"@example\.(com|org|net)$", valor, re.IGNORECASE):
                problemas.append(f"{g['doc']} {cid}: e-mail fora dos domínios reservados ({valor})")
        if g["formato"] == "pdf_escaneado":
            for m in g["marcas"]:
                if not m.get("caixas"):
                    problemas.append(f"{g['doc']}: trecho sem posição na imagem: {m['texto']!r}")
            continue
        texto = extrair.texto(dados, g["formato"])
        for m, pos in zip(g["marcas"], extrair.localizar(texto, [m["texto"] for m in g["marcas"]])):
            # trecho dividido entre duas páginas, com as notas de rodapé da primeira no meio: confere
            # cada pedaço
            if pos is None and g["formato"] == "pdf" and len({c[0] for c in m.get("caixas", [])}) > 1 and \
                    all(extrair.padrao(c[5]).search(texto) for c in m["caixas"] if c[5].strip()):
                divididos[g["formato"]] += 1
                continue
            if pos is None:
                nao_achados[g["formato"]] += 1
                problemas.append(f"{g['doc']} ({g['formato']}): não achado: {m['texto']!r}")
            elif g["formato"] == "pdf" and not m.get("caixas"):
                problemas.append(f"{g['doc']}: trecho sem posição na página: {m['texto']!r}")
    for p in problemas[:50]:
        print(p)
    print(f"{len(problemas)} problema(s); trechos não achados por formato: {dict(nao_achados)}; "
          f"divididos entre páginas e achados por pedaço: {dict(divididos)}")
    return 1 if problemas else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--semente", type=int, default=SEMENTE)
    ap.add_argument("--escala", type=float, default=1.0, help="fração das quantidades (para testes rápidos)")
    ap.add_argument("--saida", type=Path, default=AQUI / "base")
    ap.add_argument("--verificar", action="store_true")
    args = ap.parse_args()
    if args.verificar:
        return verificar(args.saida)
    gerar(args.semente, args.escala, args.saida)
    return 0


if __name__ == "__main__":
    sys.exit(main())
