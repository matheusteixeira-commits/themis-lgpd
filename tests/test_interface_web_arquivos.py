"""Fluxo de arquivos da interface web no navegador (Playwright), com os exemplos fictícios de ``exemplos/``.

Um arquivo: anonimizar, pré-visualizar, desenhar uma região sobre a página, revisar a tabela e baixar.
Vários arquivos: ZIP com manifesto e a situação de cada um. O servidor e o navegador vêm de ``conftest.py``.
"""

import json
import urllib.request
import zipfile
from pathlib import Path

import pytest

from apoio.navegador import abrir_pagina
from themis_lgpd import web

sync_api = pytest.importorskip("playwright.sync_api", reason="Playwright ausente (pip install playwright)")
pdfium = pytest.importorskip("pypdfium2")
pytestmark = pytest.mark.skipif(not web.disponivel(), reason="build do frontend ausente (npm run build)")

EXEMPLOS = Path(__file__).resolve().parents[1] / "exemplos"
PDF = EXEMPLOS / "despacho_ficticio.pdf"
PNG = EXEMPLOS / "despacho_ficticio_digitalizado.png"
DOCX = EXEMPLOS / "oficio_ficticio.docx"
CPF = "529.982.247-25"
EMAIL = "maria.souza@exemplo.com.br"
INJECAO = "<img src=x onerror=alert(1)>.txt"


def _enviar(p, *arquivos):
    """Escolhe os arquivos (caminhos ou ``{name, mimeType, buffer}``) na aba Arquivos."""
    p.get_by_role("tab", name="Arquivos").click()
    # O Playwright não mistura caminhos e conteúdos na mesma escolha: os caminhos viram conteúdo.
    lista = [a if isinstance(a, dict) else {"name": a.name, "mimeType": "application/octet-stream",
                                            "buffer": a.read_bytes()} for a in arquivos]
    p.get_by_label("Escolher arquivos").set_input_files(lista)


def _anonimizar(p, botao: str = "Anonimizar arquivo"):
    p.get_by_role("button", name=botao).click()
    sync_api.expect(p.get_by_role("heading", name="Resultado")).to_be_focused(timeout=120_000)


def _texto_do_pdf(caminho: Path) -> str:
    documento = pdfium.PdfDocument(caminho)
    try:
        return "\n".join(documento[i].get_textpage().get_text_range() for i in range(len(documento)))
    finally:
        documento.close()


def _linha_da_data() -> tuple[float, float, float, float]:
    """Caixa, em frações da página, da linha "Goiânia, 10 de novembro de 2026." do PDF fictício, com folga."""
    documento = pdfium.PdfDocument(PDF)
    pagina = documento[0]
    largura, altura = pagina.get_size()
    texto = pagina.get_textpage()
    for i in range(texto.count_rects()):
        esquerda, base, direita, topo = texto.get_rect(i)
        if "novembro" in texto.get_text_bounded(esquerda, base, direita, topo):
            documento.close()
            return (esquerda / largura - 0.01, 1 - topo / altura - 0.008,
                    direita / largura + 0.01, 1 - base / altura + 0.008)
    raise AssertionError("linha da data não encontrada no PDF fictício")


def _arrastar(p, x0: float, y0: float, x1: float, y1: float):
    camada = p.get_by_test_id("camada-regioes")
    caixa = camada.bounding_box()
    # A página pode ser mais alta que a janela: rola até o meio do arrasto ficar no centro da tela.
    p.evaluate("y => scrollBy(0, y - innerHeight / 2)", caixa["y"] + caixa["height"] * (y0 + y1) / 2)
    caixa = camada.bounding_box()
    ponto = lambda fx, fy: (caixa["x"] + caixa["width"] * fx, caixa["y"] + caixa["height"] * fy)  # noqa: E731
    p.mouse.move(*ponto(x0, y0))
    p.mouse.down()
    p.mouse.move(*ponto((x0 + x1) / 2, (y0 + y1) / 2), steps=4)
    p.mouse.move(*ponto(x1, y1), steps=4)
    p.mouse.up()


def test_pdf_com_regiao_desenhada_e_revisao(pagina, tmp_path):
    p = pagina
    _enviar(p, PDF)
    sync_api.expect(p.get_by_role("list", name="Arquivos escolhidos")).to_contain_text("despacho_ficticio.pdf")
    _anonimizar(p)
    numeros = p.locator(".resultado-numeros")
    sync_api.expect(numeros).to_contain_text("0 regiões à mão")
    sync_api.expect(p.get_by_role("img", name="Página 1 de 1 do arquivo anonimizado")).to_be_visible()
    sync_api.expect(p.get_by_text("Revisão humana obrigatória")).to_be_visible()

    # Região desenhada com o mouse sobre a linha da data: fica pendente até a próxima execução.
    p.get_by_role("switch", name="Tarjar regiões manualmente").click()
    _arrastar(p, *_linha_da_data())
    regioes = p.get_by_role("list", name="Regiões marcadas")
    sync_api.expect(regioes.get_by_role("listitem")).to_have_count(1)
    sync_api.expect(regioes).to_contain_text("pendente")
    pendente = p.locator(".pendente")
    sync_api.expect(pendente).to_contain_text("regiões marcadas")

    # Uma região digitada em porcentagem entra na lista e pode ser removida.
    for rotulo, valor in (("Esquerda (%)", "60"), ("Topo (%)", "80"), ("Direita (%)", "90"), ("Base (%)", "95")):
        p.get_by_label(rotulo).fill(valor)
    p.get_by_role("button", name="Adicionar região na página 1").click()
    sync_api.expect(regioes.get_by_role("listitem")).to_have_count(2)
    p.get_by_role("button", name="Remover região: Página 1: de 60% a 90% da largura e de 80% a 95% da altura").click()
    sync_api.expect(regioes.get_by_role("listitem")).to_have_count(1)
    p.get_by_label("Esquerda (%)").fill("50")
    p.get_by_label("Direita (%)").fill("40")
    p.get_by_role("button", name="Adicionar região na página 1").click()
    sync_api.expect(p.get_by_text("A região deve ter início antes do fim")).to_be_visible()

    # Desmarcar o e-mail o põe em "Nunca tarjar" na próxima execução.
    p.get_by_role("checkbox", name=f"Tarjar E-mail: {EMAIL}").uncheck()
    sync_api.expect(pendente).to_contain_text("revisão da tabela")

    p.get_by_role("button", name="Anonimizar de novo").click()
    sync_api.expect(numeros).to_contain_text("1 região à mão", timeout=120_000)
    sync_api.expect(pendente).to_contain_text("Sem mudanças pendentes")
    sync_api.expect(p.get_by_role("button", name="Anonimizar de novo")).to_be_hidden()
    sync_api.expect(regioes).to_contain_text("aplicada")
    # O e-mail continua na tabela, desmarcado, para poder voltar à tarja.
    sync_api.expect(p.get_by_role("checkbox", name=f"Tarjar E-mail: {EMAIL}")).not_to_be_checked()

    with p.expect_download() as d:
        p.get_by_role("button", name="Baixar despacho_ficticio_anonimizado.pdf").click()
    caminho = tmp_path / "saida.pdf"
    d.value.save_as(caminho)
    texto = _texto_do_pdf(caminho)
    assert CPF not in texto and "Maria Aparecida" not in texto
    assert "novembro" not in texto  # coberto pela região desenhada
    assert "exemplo.com" in texto  # o e-mail desmarcado ficou

    with p.expect_download() as d:
        p.get_by_role("button", name="Relatório (JSON)").click()
    assert d.value.suggested_filename == "despacho_ficticio_anonimizado_relatorio_tarjamento.json"
    assert p.problemas == []


def test_imagem_digitalizada_passa_por_ocr(pagina, servidor):
    with urllib.request.urlopen(servidor + "saude") as r:  # noqa: S310 - endereço local fixo
        if not json.load(r)["ocr"]:
            pytest.skip("OCR (Tesseract) indisponível")
    p = pagina
    _enviar(p, PNG)
    _anonimizar(p)
    sync_api.expect(p.get_by_role("checkbox", name=f"Tarjar CPF: {CPF}")).to_be_checked()
    sync_api.expect(p.get_by_role("img", name="Página 1 de 1 do arquivo anonimizado")).to_be_visible()
    sync_api.expect(p.get_by_role("list", name="Avisos")).to_contain_text("OCR")
    with p.expect_download() as d:
        p.get_by_role("button", name="Baixar despacho_ficticio_digitalizado_anonimizado.png").click()
    assert d.value.suggested_filename == "despacho_ficticio_digitalizado_anonimizado.png"
    assert p.problemas == []


def test_varios_arquivos_em_zip_com_manifesto(pagina, tmp_path):
    p = pagina
    injecao = {"name": INJECAO, "mimeType": "text/plain", "buffer": f"Requerente com CPF {CPF}.".encode()}
    _enviar(p, PDF, DOCX, injecao)
    escolhidos = p.get_by_role("list", name="Arquivos escolhidos")
    sync_api.expect(escolhidos).to_contain_text(INJECAO)  # o nome aparece como texto
    sync_api.expect(p.get_by_text("O resultado é um ZIP com os arquivos anonimizados e o manifesto")).to_be_visible()
    _anonimizar(p, "Anonimizar 3 arquivos")
    sync_api.expect(p.locator(".resultado-numeros")).to_contain_text("3 arquivos anonimizados")
    linhas = p.locator(".tabela-lote tbody tr")
    sync_api.expect(linhas).to_have_count(3)
    sync_api.expect(linhas.first).to_contain_text("despacho_ficticio.pdf")
    sync_api.expect(p.get_by_role("switch")).to_have_count(0)  # regiões só para um arquivo por vez
    assert p.locator("main img, main script").count() == 0

    with p.expect_download() as d:
        p.get_by_role("button", name="Baixar arquivos anonimizados (ZIP, com manifesto)").click()
    assert d.value.suggested_filename == "documentos_anonimizados.zip"
    d.value.save_as(tmp_path / "saida.zip")
    with zipfile.ZipFile(tmp_path / "saida.zip") as z:
        manifesto = json.loads(z.read("manifesto_anonimizacao.json"))
        conteudos = [z.read(n) for n in z.namelist() if n.endswith(".txt")]
    assert [a["situacao"] for a in manifesto["arquivos"]] == ["anonimizado"] * 3
    assert conteudos and all(CPF.encode() not in c for c in conteudos)
    assert p.problemas == []


def test_limites_da_demonstracao(navegador, servidor_demo):
    p = abrir_pagina(navegador, servidor_demo)
    botao = p.get_by_role("button", name="Anonimizar 11 arquivos")
    _enviar(p, *[{"name": f"{i}.txt", "mimeType": "text/plain", "buffer": b"texto"} for i in range(11)])
    sync_api.expect(p.get_by_text("Envie no máximo 10 arquivos por vez (ou um ZIP).")).to_be_visible()
    sync_api.expect(botao).to_be_disabled()

    p.get_by_label("Escolher arquivos").set_input_files([{"name": "programa.exe", "mimeType": "application/octet-stream",
                                                          "buffer": b"MZ"}])
    sync_api.expect(p.get_by_text("Formato não aceito: programa.exe.")).to_be_visible()

    grande = {"name": "grande.txt", "mimeType": "text/plain", "buffer": b"x" * (6 * 1024 * 1024)}
    p.get_by_label("Escolher arquivos").set_input_files([grande])
    sync_api.expect(p.get_by_text("O arquivo tem 6 MB; o limite é 5 MB.")).to_be_visible()
    sync_api.expect(p.get_by_role("button", name="Anonimizar arquivo")).to_be_disabled()
    p.get_by_role("button", name="Retirar grande.txt").click()
    sync_api.expect(p.get_by_role("list", name="Arquivos escolhidos")).to_have_count(0)
    assert p.problemas == []
    p.context.close()


def test_trocar_de_aba_mantem_o_trabalho(pagina):
    p = pagina
    p.get_by_label("Cole o texto").fill(f"CPF {CPF}")
    _enviar(p, PDF)
    p.get_by_role("tab", name="Texto").click()
    sync_api.expect(p.get_by_label("Cole o texto")).to_have_value(f"CPF {CPF}")
    p.get_by_role("tab", name="Arquivos").click()
    sync_api.expect(p.get_by_role("list", name="Arquivos escolhidos")).to_contain_text("despacho_ficticio.pdf")

