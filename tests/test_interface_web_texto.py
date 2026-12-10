"""Fluxo de texto da interface web no navegador (Playwright): analisar, revisar, gerar e baixar.

Cada módulo sobe o servidor real da interface (``themis_lgpd.web.servir``) num processo à parte, numa
porta livre, sem o modelo de linguagem. O navegador é o Chromium do Playwright ou, no Windows, o Edge.
"""

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

import pytest

from themis_lgpd import web

sync_api = pytest.importorskip("playwright.sync_api", reason="Playwright ausente (pip install playwright)")
pytestmark = pytest.mark.skipif(not web.disponivel(), reason="build do frontend ausente (npm run build)")

TEXTO = (
    "Eu, Maria Aparecida Souza, CPF 529.982.247-25, e-mail maria@exemplo.com, solicito cópia do processo "
    "00410.002123/2024-11 sobre o Projeto Sigilo X."
)
INJECAO = '<img src=x onerror=alert(1)><script>alert(2)</script>'


def _porta_livre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _servidor(**env):
    porta = _porta_livre()
    ambiente = {**os.environ, "THEMIS_USAR_NER": "0", "PYTHONIOENCODING": "utf-8", **env}
    proc = subprocess.Popen(  # noqa: S603 - o próprio interpretador, com argumentos fixos
        [sys.executable, "-c", f"from themis_lgpd.web import servir; servir(porta={porta})"],
        env=ambiente, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    url = f"http://127.0.0.1:{porta}/"
    for _ in range(300):
        try:
            with urllib.request.urlopen(url + "saude", timeout=1) as r:  # noqa: S310 - endereço local fixo
                if json.load(r)["modelo"] in ("pronto", "sob_demanda"):
                    return proc, url
        except OSError:
            pass
        if proc.poll() is not None:
            break
        time.sleep(0.1)
    proc.kill()
    pytest.fail("o servidor da interface não iniciou")


@pytest.fixture(scope="module")
def servidor():
    proc, url = _servidor()
    yield url
    proc.kill()
    proc.wait()


@pytest.fixture(scope="module")
def servidor_demo():
    proc, url = _servidor(THEMIS_DEMO="1")
    yield url
    proc.kill()
    proc.wait()


@pytest.fixture(scope="module")
def navegador():
    with sync_api.sync_playwright() as p:
        for opcoes in ({}, {"channel": "msedge"}, {"channel": "chrome"}):
            try:
                b = p.chromium.launch(**opcoes)
                break
            except sync_api.Error:
                continue
        else:
            pytest.skip("nenhum navegador do Playwright instalado (playwright install chromium)")
        yield b
        b.close()


@pytest.fixture
def pagina(navegador, servidor):
    contexto = navegador.new_context(accept_downloads=True, viewport={"width": 1400, "height": 1000})
    p = contexto.new_page()
    p.problemas = []  # erros de console, violações de CSP, diálogos e pedidos para fora da máquina
    p.on("console", lambda m: m.type == "error" and p.problemas.append(f"console: {m.text}"))
    p.on("pageerror", lambda e: p.problemas.append(f"erro: {e}"))
    p.on("dialog", lambda d: (p.problemas.append(f"diálogo: {d.message}"), d.dismiss()))
    p.on("request", lambda r: r.url.startswith(servidor) or r.url.startswith(("blob:", "data:"))
         or p.problemas.append(f"pedido externo: {r.url}"))
    p.add_init_script("document.addEventListener('securitypolicyviolation', e => "
                      "console.error('CSP ' + e.violatedDirective + ' ' + e.blockedURI))")
    p.goto(servidor)
    yield p
    contexto.close()


def _analisar(p, texto: str, teclado: bool = False):
    campo = p.get_by_label("Cole o texto")
    campo.fill(texto)
    if teclado:
        campo.press("Control+Enter")
    else:
        p.get_by_role("button", name="1 Analisar").click()
    sync_api.expect(p.get_by_role("heading", name="2 · Revise")).to_be_visible()


def _gerar(p):
    p.get_by_role("button", name="3 Gerar versão anonimizada").click()
    sync_api.expect(p.get_by_role("heading", name="Resultado")).to_be_visible()


def test_fluxo_completo_com_revisao_e_downloads(pagina, tmp_path):
    p = pagina
    _analisar(p, TEXTO, teclado=True)
    sync_api.expect(p.get_by_role("heading", name="2 · Revise")).to_be_focused()  # foco vai para a revisão
    revisao = p.get_by_role("region", name="Texto com as marcas da revisão")
    sync_api.expect(revisao.locator("mark.marca-tarjar")).to_have_count(4)
    sync_api.expect(p.get_by_role("list", name="Legenda das marcas").get_by_role("listitem")).to_have_count(3)
    sync_api.expect(p.get_by_text("Revisão humana obrigatória")).to_be_visible()
    sync_api.expect(p.get_by_text("50% tiveram algum dado pessoal que escapou")).to_be_visible()

    # Desmarcar o e-mail muda a ação para alertar, no texto e na tabela.
    p.get_by_role("checkbox", name="Tarjar E-mail: maria@exemplo.com").uncheck()
    sync_api.expect(revisao.locator("mark.marca-alertar")).to_have_text("maria@exemplo.com")
    sync_api.expect(revisao.locator("mark.marca-tarjar")).to_have_count(3)

    p.get_by_label("Tarjar também").fill("Projeto Sigilo X")
    _gerar(p)
    sync_api.expect(p.get_by_role("heading", name="Resultado")).to_be_focused()
    saida = p.get_by_role("region", name="Texto anonimizado")
    sync_api.expect(saida).to_contain_text("maria@exemplo.com")  # alerta: o trecho fica
    for dado in ("Maria Aparecida Souza", "529.982.247-25", "Projeto Sigilo X"):
        sync_api.expect(saida).not_to_contain_text(dado)
    sync_api.expect(saida.locator("mark.marca-substituida")).to_have_count(4)

    with p.expect_download() as d:
        p.get_by_role("button", name="Baixar texto anonimizado (TXT)").click()
    assert d.value.suggested_filename == "texto_anonimizado.txt"
    caminho = tmp_path / "saida.txt"
    d.value.save_as(caminho)
    conteudo = caminho.read_text(encoding="utf-8")
    assert "529.982.247-25" not in conteudo and "maria@exemplo.com" in conteudo

    for rotulo, nome in (("Relatório de tarjamento (XLSX)", "texto_relatorio_tarjamento.xlsx"),
                         ("Relatório (JSON)", "texto_relatorio_tarjamento.json"),
                         ("Nota de tarjamento (TXT)", "texto_nota_de_tarjamento.txt")):
        with p.expect_download() as d:
            p.get_by_role("button", name=rotulo).click()
        assert d.value.suggested_filename == nome
        d.value.save_as(tmp_path / nome)
    relatorio = (tmp_path / "texto_relatorio_tarjamento.json").read_text(encoding="utf-8")
    assert "529.982.247-25" not in relatorio  # o relatório publicável não traz os valores

    # O relatório interno exige a confirmação.
    p.get_by_text("Relatório interno com os valores originais").click()
    botao = p.get_by_role("button", name="Baixar relatório interno (CSV)")
    sync_api.expect(botao).to_be_disabled()
    p.get_by_label("Entendo e quero gerar").check()
    with p.expect_download() as d:
        botao.click()
    assert d.value.suggested_filename == "texto_auditoria_INTERNO.csv"
    assert p.problemas == []


def test_conteudo_do_documento_aparece_escapado(pagina):
    p = pagina
    _analisar(p, f"{INJECAO} CPF 529.982.247-25 {INJECAO}")
    revisao = p.get_by_role("region", name="Texto com as marcas da revisão")
    sync_api.expect(revisao).to_contain_text(INJECAO)
    assert revisao.locator("img, script").count() == 0
    _gerar(p)
    saida = p.get_by_role("region", name="Texto anonimizado")
    sync_api.expect(saida).to_contain_text(INJECAO)
    assert p.locator("main img, main script").count() == 0
    assert p.problemas == []  # nenhum alert(), nenhum pedido para x


def test_posicoes_com_caracteres_fora_do_plano_basico(pagina):
    p = pagina
    _analisar(p, "😀🇧🇷 Requerente: CPF 529.982.247-25, e-mail maria@exemplo.com.")
    marcas = p.get_by_role("region", name="Texto com as marcas da revisão").locator("mark")
    sync_api.expect(marcas).to_have_text(["529.982.247-25", "maria@exemplo.com"])
    _gerar(p)
    sync_api.expect(p.get_by_role("region", name="Texto anonimizado").locator("mark")).to_have_text(
        ["[CPF]", "[E-MAIL]"])


def test_mudar_o_texto_pede_nova_analise(pagina):
    p = pagina
    _analisar(p, TEXTO)
    p.get_by_label("Cole o texto").press("End")
    p.get_by_label("Cole o texto").type(" Mais um trecho.")
    sync_api.expect(p.get_by_role("heading", name="2 · Revise")).to_have_count(0)
    sync_api.expect(p.get_by_text("O texto ou as opções mudaram desde a análise")).to_be_visible()


def test_demonstracao_sem_relatorio_interno(navegador, servidor_demo):
    contexto = navegador.new_context()
    p = contexto.new_page()
    p.goto(servidor_demo)
    sync_api.expect(p.get_by_text("Demonstração pública")).to_be_visible()
    _analisar(p, TEXTO)
    _gerar(p)
    sync_api.expect(p.get_by_role("button", name="Relatório (JSON)")).to_be_visible()
    sync_api.expect(p.get_by_text("Relatório interno com os valores originais")).to_have_count(0)
    contexto.close()
