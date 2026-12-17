"""Imagens incorporadas em ``data:`` no HTML, em qualquer atributo ou folha de estilo, são analisadas ou removidas."""

import base64
import io

from themis_lgpd.formatos import VazamentoDetectado, anonimizar_arquivo

CPF = "111.444.777-35"


def _saida(dados: bytes, nome: str, anon) -> bytes | None:
    try:
        return anonimizar_arquivo(dados, nome, anon).dados
    except VazamentoDetectado:
        return None


def _svg_b64() -> str:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="300" height="40"><text x="0" y="20">'
           f"Maria Souza CPF {CPF}</text></svg>")
    return base64.b64encode(svg.encode()).decode()


def test_imagem_svg_embutida_nao_sai_intacta(anon):
    b64 = _svg_b64()
    html = f'<html><body><p>Requerente: CPF {CPF}</p><img src="data:image/svg+xml;base64,{b64}"></body></html>'
    saida = _saida(html.encode(), "a.html", anon)
    assert saida is None or b64.encode() not in saida


def _png_com_autor(autor: str) -> str:
    from PIL import Image

    img = Image.new("RGB", (120, 60), "white")
    info = __import__("PIL.PngImagePlugin", fromlist=["PngInfo"]).PngInfo()
    info.add_text("Author", autor)
    buf = io.BytesIO()
    img.save(buf, "PNG", pnginfo=info)
    return base64.b64encode(buf.getvalue()).decode()


def test_imagem_em_estilo_e_srcset_nao_sai_intacta(anon):
    b64 = _png_com_autor("Maria Souza")
    html = (f'<html><body><p>Relatório.</p><div style="background-image:url(data:image/png;base64,{b64})">x</div>'
            f'<img src="logo.png" srcset="data:image/png;base64,{b64} 2x"></body></html>')
    saida = _saida(html.encode(), "a.html", anon)
    assert saida is None or b64.encode() not in saida


def test_svg_incorporado_sai_tarjado(anon):
    html = f'<html><body><p>Requerente: CPF {CPF}</p><img src="data:image/svg+xml;base64,{_svg_b64()}"></body></html>'
    res = anonimizar_arquivo(html.encode(), "a.html", anon)
    b64 = res.dados.decode().split("data:image/svg+xml;base64,")[1].split('"')[0]
    svg = base64.b64decode(b64).decode()
    assert "<text" in svg and CPF not in svg and "Maria Souza" not in svg


def test_imagem_em_folha_de_estilo_e_atributo_de_dados(anon):
    b64 = _png_com_autor("Maria Souza")
    html = (f"<html><head><style>.a{{background:url(data:image/png;base64,{b64})}}</style></head><body>"
            f'<p>Relatório.</p><img src="logo.png" data-src="data:image/png;base64,{b64}"></body></html>')
    res = anonimizar_arquivo(html.encode(), "a.html", anon)
    assert b64.encode() not in res.dados and res.dados.count(b"data:image/png;base64,") == 2


def test_imagem_em_formato_nao_analisavel_e_removida(anon):
    html = '<html><body><p>Relatório.</p><img src="data:image/x-icon;base64,AAABAAEAEBA="></body></html>'
    res = anonimizar_arquivo(html.encode(), "a.html", anon)
    assert b"x-icon" not in res.dados and any("removida" in a for a in res.avisos)
