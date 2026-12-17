"""Anonimização de páginas HTML, o formato dos documentos produzidos no SEI e em portais.

O HTML é interpretado (entidades como ``&#46;`` e ``&eacute;`` decodificadas, comentários
descartados) e todo o texto da página entra num único fluxo de análise, como em um documento do
Office: um nome dividido entre elementos de formatação (``<b>Maria</b> Souza``) é visto inteiro.
Também são analisados os atributos que guardam texto escrito pelo autor (``title``, ``alt``,
``placeholder``, valores de formulário, ``aria-label``, atributos ``data-``), os endereços de links e
de recursos — um link com dado pessoal (``mailto:``, CPF na URL) deixa de apontar para ele — e as
imagens incorporadas em ``data:`` (OCR, QR codes e metadados).

São removidos: scripts e manipuladores de eventos (``on…``), quadros e objetos incorporados
(``iframe``, ``object``, ``embed``), que trariam conteúdo não analisado, e metadados (``<meta>``
de autor, descrição e semelhantes). A página gerada é gravada em UTF-8 e relida na verificação
final.
"""

from __future__ import annotations

import base64
import re

from ..motor import Anonimizador
from . import ArquivoInvalido, ResultadoArquivo, VazamentoDetectado
from . import xml_office as X
from .imagem import analisar_incorporadas, aviso_imagens
from .midia import formato_imagem, limpar_imagens
from .pacote import gravar_xml, ler_xml
from .verificacao import texto_visivel, valores_protegidos, valores_tarjados, verificar_ausencia

#: Elementos que iniciam um novo bloco de texto (separador de linha no fluxo).
_BLOCOS = frozenset({
    "p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "ul", "ol", "td", "th", "tr", "table", "thead", "tbody",
    "section", "article", "header", "footer", "nav", "aside", "blockquote", "pre", "dd", "dt", "dl", "title",
    "caption", "figure", "figcaption", "form", "fieldset", "legend", "address", "main", "option", "label", "hr",
})
#: Elementos removidos por inteiro: conteúdo executável ou externo, não analisável.
_REMOVER = ("script", "noscript", "iframe", "frame", "frameset", "object", "embed", "applet", "template")
#: Atributos de texto livre.
_ATRIBUTOS = ("title", "alt", "placeholder", "value", "label", "aria-label", "aria-description", "summary",
              "abbr", "download")
#: Atributos com endereço (URL).
_ENDERECOS = ("href", "src", "action", "cite", "poster", "background", "longdesc")
_DATA_URI = re.compile(r"^data:image/(?P<tipo>[\w.+-]+);base64,(?P<dados>[A-Za-z0-9+/=\s]+)$", re.IGNORECASE)


#: Imagem incorporada como ``data:`` dentro de um valor (``srcset``, ``style``, folha de estilo).
_DATA_URI_EMBUTIDO = re.compile(r"data:image/(?P<tipo>[\w.+-]+);base64,(?P<dados>[A-Za-z0-9+/=]+)", re.IGNORECASE)


def _com_imagens_embutidas(raiz):
    """Atributos e folhas de estilo com imagens ``data:``: ``(elemento, atributo, trechos)``.

    ``atributo`` é ``None`` para o texto de ``<style>``; cada trecho é ``(início, fim, tipo, base64)``.
    Em atributo de endereço, o valor inteiro é a imagem (com espaços no base64, se houver).
    """
    for el in raiz.iter():
        if not isinstance(el.tag, str):
            continue
        if el.tag == "style" and el.text:
            trechos = _trechos_data(el.text)
            if trechos:
                yield el, None, trechos
        for atributo, valor in el.attrib.items():
            m = _DATA_URI.match(valor.strip()) if atributo.lower() in _ENDERECOS else None
            if m:
                yield el, atributo, [(0, len(valor), m.group("tipo"), m.group("dados"))]
                continue
            trechos = _trechos_data(valor)
            if trechos:
                yield el, atributo, trechos


def _trechos_data(valor: str) -> list[tuple[int, int, str, str]]:
    return [(m.start(), m.end(), m.group("tipo"), m.group("dados")) for m in _DATA_URI_EMBUTIDO.finditer(valor)]


def _ler_svg(conteudo: bytes):
    """Árvore de uma imagem SVG incorporada, sem as imagens ``data:`` que ela incorpora; ``None`` se inválida."""
    try:
        svg = ler_xml(conteudo, dtd_externa=True)
    except ArquivoInvalido:
        return None
    for el in svg.iter():
        if isinstance(el.tag, str):
            for atributo, valor in el.attrib.items():
                if valor.lstrip().lower().startswith("data:"):
                    el.set(atributo, "")
    return svg


def _uri(conteudo: bytes, tipo: str | None) -> str:
    return f"data:image/{tipo or 'png'};base64,{base64.b64encode(conteudo).decode('ascii')}"


#: Amostra de marcação usada para conferir se uma codificação declarada é compatível com ASCII.
_MARCACAO = b'<meta charset="x">'


def decodificar(dados: bytes) -> str:
    """Texto da página: BOM ou ``charset`` declarado; senão UTF-8 e, por fim, Windows-1252.

    A declaração só vale para codificações compatíveis com ASCII: se ela pôde ser lida nos bytes, a
    página não está em UTF-16 nem em outra codificação incompatível (o HTML trata ``utf-16`` declarado
    sem BOM como UTF-8).
    """
    if dados.startswith(b"\xef\xbb\xbf"):
        return dados[3:].decode("utf-8")
    if dados.startswith((b"\xff\xfe", b"\xfe\xff")):
        return dados.decode("utf-16")
    declarado = re.search(rb"<meta[^>]+charset\s*=\s*[\"']?([\w-]+)", dados[:4096], re.IGNORECASE)
    if declarado:
        try:
            nome = declarado.group(1).decode("ascii")
            if _MARCACAO.decode(nome) == _MARCACAO.decode("ascii"):
                return dados.decode(nome)
        except (LookupError, UnicodeDecodeError):
            pass
    try:
        return dados.decode("utf-8")
    except UnicodeDecodeError:
        return dados.decode("cp1252", errors="replace")


def _documento(texto: str):
    import lxml.html

    parser = lxml.html.HTMLParser(remove_comments=True, remove_pis=True, no_network=True, encoding=None)
    try:
        return lxml.html.document_fromstring(texto, parser=parser)
    except Exception as erro:
        raise ArquivoInvalido("HTML inválido.") from erro


def _trechos(raiz) -> tuple[list, list[str]]:
    """Fluxo de texto da página com os trechos de origem (texto do elemento ou texto que o segue)."""
    from .odf import _Trecho

    elementos: list = []
    textos: list[str] = []

    def separar() -> None:
        if textos and textos[-1] != "\n":
            elementos.append(None)
            textos.append("\n")

    def visitar(el) -> None:
        tag = el.tag if isinstance(el.tag, str) else ""
        if tag in ("style",):
            return
        if tag in _BLOCOS:
            separar()
        if tag == "br":
            elementos.append(None)
            textos.append("\n")
        if el.text and tag not in ("style",):
            elementos.append(_Trecho(el, "text"))
            textos.append(el.text)
        for filho in el:
            visitar(filho)
            if filho.tail:
                elementos.append(_Trecho(filho, "tail"))
                textos.append(filho.tail)
        if tag in _BLOCOS:
            separar()

    visitar(raiz)
    return elementos, textos


def anonimizar_html(dados: bytes, anon: Anonimizador, nome: str, *, ocr: bool = True,
                    verificar: bool = True) -> ResultadoArquivo:
    """Anonimiza uma página HTML (ver a descrição do módulo).

    Raises:
        ArquivoInvalido: HTML ilegível ou imagem incorporada corrompida.
        FalhaOCR: Há imagens incorporadas, o OCR foi pedido e nenhum mecanismo está disponível.
        VazamentoDetectado: A verificação encontrou valor tarjado legível na página gerada.
    """
    import lxml.html

    raiz = _documento(decodificar(dados))
    removidos = 0
    for el in list(raiz.iter(*_REMOVER)):
        el.drop_tree()  # preserva o texto que segue o elemento
        removidos += 1
    metas = 0
    for meta in list(raiz.iter("meta")):
        if meta.get("charset") is None and (meta.get("name") or meta.get("property") or meta.get("itemprop")) \
                and (meta.get("name") or "").lower() != "viewport":
            meta.drop_tree()
            metas += 1
    for el in raiz.iter():
        if isinstance(el.tag, str):
            for atributo in [a for a in el.attrib if a.lower().startswith("on")]:
                del el.attrib[atributo]

    from .odf import _aplicador_fluxo, _gravar

    elementos, textos = _trechos(raiz)
    textos = X.corrigir_codificacao(elementos, textos, _gravar)
    unidades: list[X.Unidade] = []
    if any(t.strip() for el, t in zip(elementos, textos) if el is not None):

        unidades.append(X.Unidade("".join(textos), _aplicador_fluxo(elementos, textos, anon)))

    imagens_dados: dict[str, bytes] = {}
    svgs: dict[str, object] = {}
    portadores: dict[tuple[object, str | None], list[tuple[int, int, str]]] = {}
    descartadas = 0
    for el, atributo, trechos in _com_imagens_embutidas(raiz):
        for a, b, tipo, b64 in trechos:
            chave = f"imagem{len(imagens_dados) + len(svgs) + descartadas + 1}"
            try:
                conteudo = base64.b64decode(b64)
            except ValueError as erro:
                raise ArquivoInvalido("Imagem incorporada ao HTML corrompida.") from erro
            if formato_imagem(conteudo):
                imagens_dados[chave] = conteudo
            elif tipo.lower() == "svg+xml" and (svg := _ler_svg(conteudo)) is not None:
                svgs[chave] = svg
                unidades += X.unidades(svg, anon)
            else:
                chave, descartadas = "", descartadas + 1
            portadores.setdefault((el, atributo), []).append((a, b, chave))
    for el in raiz.iter():
        if not isinstance(el.tag, str):
            continue
        for atributo in list(el.attrib):
            valor = el.get(atributo) or ""
            nome_attr = atributo.lower()
            if (el, atributo) in portadores:
                continue
            if nome_attr in _ENDERECOS:
                if valor and not valor.startswith("#"):
                    neutro = "#" if nome_attr == "href" else ""
                    unidades.append(X.Unidade(valor, X.aplicador(lambda _t, el=el, at=atributo, n=neutro:
                                                                  el.set(at, n))))
            elif (nome_attr in _ATRIBUTOS or nome_attr.startswith("data-")) and X.tem_conteudo(valor):
                unidades.append(X.Unidade(valor, X.aplicador(lambda t, el=el, at=atributo: el.set(at, t))))
            elif nome_attr == "content" and el.tag == "meta" and X.tem_conteudo(valor):
                unidades.append(X.Unidade(valor, X.aplicador(lambda t, el=el: el.set("content", t))))

    imagens = analisar_incorporadas(imagens_dados, sorted(imagens_dados), anon.modo, ocr=ocr)
    for analise, _f in imagens.values():
        unidades += analise.unidades()
    resultados = X.analisar(unidades, anon)

    novas: dict[str, bytes] = {}
    tarjadas = 0
    for chave, (analise, formato) in imagens.items():
        if analise.tarjada:
            analise.desenhar()
            if verificar:
                analise.verificar(resultados, anon.permitir)
            novas[chave] = analise.codificar(formato)
            tarjadas += 1
    novas.update(limpar_imagens(imagens_dados, [c for c in imagens_dados if c not in novas]))
    uris = {}
    for chave, conteudo in imagens_dados.items():
        conteudo = novas.get(chave, conteudo)
        uris[chave] = _uri(conteudo, formato_imagem(conteudo))
    uris.update({chave: _uri(gravar_xml(svg), "svg+xml") for chave, svg in svgs.items()})
    for (el, atributo), trechos in portadores.items():
        valor = el.text if atributo is None else el.get(atributo)
        for a, b, chave in sorted(trechos, reverse=True):
            valor = valor[:a] + uris.get(chave, "") + valor[b:]
        if atributo is None:
            el.text = valor
        else:
            el.set(atributo, valor)

    cabeca = raiz.find("head")
    if cabeca is not None and cabeca.find("meta[@charset]") is None:
        cabeca.insert(0, lxml.html.Element("meta", charset="utf-8"))
    saida = b"<!DOCTYPE html>\n" + lxml.html.tostring(raiz, encoding="utf-8", method="html")

    avisos: list[str] = []
    if removidos:
        avisos.append(f"{removidos} script(s), quadro(s) ou objeto(s) incorporado(s) removido(s) sem análise.")
    if metas:
        avisos.append(f"{metas} metadado(s) da página (<meta>) removido(s).")
    if descartadas:
        avisos.append(f"{descartadas} imagem(ns) incorporada(s) em formato não analisável removida(s).")
    avisos += aviso_imagens(len(imagens), tarjadas, ocr)
    if verificar:
        _verificar(saida, resultados, anon)
    return ResultadoArquivo(saida, "html", nome, resultados, avisos)


def texto_html(dados: bytes) -> str:
    """Todo o texto e todos os valores de atributo da página (verificação final)."""
    raiz = _documento(decodificar(dados))
    partes: list[str] = []
    for el in raiz.iter():
        if isinstance(el.tag, str):
            partes += [el.text or "", el.tail or ""]
            partes += [v for a, v in el.attrib.items() if not v.startswith("data:image/")]
            # O texto das imagens SVG incorporadas é legível por qualquer navegador.
            for valor in [el.text or "", *el.attrib.values()]:
                for _a, _b, tipo, b64 in _trechos_data(valor):
                    if tipo.lower() == "svg+xml":
                        svg = base64.b64decode(b64).decode("utf-8", errors="ignore")
                        partes += [re.sub(r"<[^>]*>", " ", svg), *re.findall(r'=\s*"([^"]*)"', svg)]
    return "\n".join(p for p in partes if p and p.strip())


def _verificar(saida: bytes, resultados, anon: Anonimizador) -> None:
    sobras = verificar_ausencia(texto_html(saida), valores_tarjados(resultados),
                                valores_protegidos(resultados, anon.permitir), texto_visivel(resultados))
    if sobras:
        raise VazamentoDetectado(f"{len(sobras)} trecho(s) tarjado(s) ainda legível(is) na página gerada.")
