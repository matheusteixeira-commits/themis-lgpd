"""Fluxo de texto da interface web no navegador (Playwright): analisar, revisar, gerar e baixar.

Cada módulo sobe o servidor real da interface (``themis_lgpd.web.servir``) num processo à parte, numa
porta livre, sem o modelo de linguagem. O navegador é o Chromium do Playwright ou, no Windows, o Edge
(ver os fixtures em ``conftest.py``).
"""

import re

import pytest

from apoio.navegador import abrir_pagina
from themis_lgpd import web

sync_api = pytest.importorskip("playwright.sync_api", reason="Playwright ausente (pip install playwright)")
pytestmark = pytest.mark.skipif(not web.disponivel(), reason="build do frontend ausente (npm run build)")

TEXTO = (
    "Eu, Maria Aparecida Souza, CPF 529.982.247-25, e-mail maria@exemplo.com, solicito cópia do processo "
    "00410.002123/2024-11 sobre o Projeto Sigilo X."
)
INJECAO = '<img src=x onerror=alert(1)><script>alert(2)</script>'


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
    p = abrir_pagina(navegador, servidor_demo)
    # No topo, só um link discreto; o aviso fica no rodapé.
    sync_api.expect(p.get_by_role("link", name="demonstração pública")).to_have_attribute("href", "#demonstracao")
    sync_api.expect(p.locator(".capa").get_by_text("Use só dados fictícios")).to_have_count(0)
    sync_api.expect(p.locator("footer #demonstracao").get_by_text("Use só dados fictícios")).to_be_attached()
    # Quem quer uso real encontra onde instalar e o pacote do Windows.
    sync_api.expect(p.get_by_role("link", name="instale o Themis no seu computador")).to_have_attribute(
        "href", re.compile(r"github\.com/matheusteixeira-commits/themis-lgpd#instale"))
    sync_api.expect(p.get_by_role("link", name="Baixar para Windows")).to_have_attribute(
        "href", re.compile(r"/releases/latest$"))
    # As assinaturas levam à página de cada autor.
    sync_api.expect(p.get_by_role("link", name="matheus oliveira")).to_have_attribute(
        "href", "https://matheustoliveira.com.br/")
    sync_api.expect(p.get_by_role("link", name="Gilson Maciel")).to_have_attribute("href", "https://gilsonmaciel.com.br/")
    # Aviso de privacidade fechado; aberto, mostra o tratamento e o contato do responsável.
    aviso = p.get_by_text("Nada é armazenado, registrado em log ou compartilhado", exact=False)
    sync_api.expect(aviso).to_be_hidden()
    p.get_by_text("Aviso de privacidade").click()
    sync_api.expect(aviso).to_be_visible()
    sync_api.expect(p.get_by_text("Contato dos responsáveis")).to_be_visible()
    for email in ("responsavel@example.org", "segunda@example.org"):
        sync_api.expect(p.get_by_role("link", name=email)).to_have_attribute("href", f"mailto:{email}")
    _analisar(p, TEXTO)
    _gerar(p)
    sync_api.expect(p.get_by_role("button", name="Relatório (JSON)")).to_be_visible()
    sync_api.expect(p.get_by_text("Relatório interno com os valores originais")).to_have_count(0)
    assert p.problemas == []
    p.context.close()


def test_jornada_entrada_depois_opcoes_depois_executar(navegador, servidor):
    """Na tela, a ordem é a da jornada: escolher texto ou arquivos, colar ou enviar, escolher o perfil e a
    substituição, executar. As opções aparecem só na aba ativa, sem campos duplicados na página.

    Compara a ordem no documento (e não coordenadas, que mudam durante a troca de aba), dentro do painel
    visível, depois que a troca terminou."""
    p = abrir_pagina(navegador, servidor)

    def em_ordem(*alvos):
        elementos = [a.element_handle() for a in alvos]
        return all(p.evaluate("([a, b]) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING)",
                              [a, b]) for a, b in zip(elementos, elementos[1:]))

    painel = p.locator("[role=tabpanel]:not([hidden])")
    perfil = painel.get_by_role("combobox", name="Perfil")
    sync_api.expect(perfil).to_be_visible()
    sync_api.expect(p.get_by_role("combobox", name="Perfil")).to_have_count(1)
    assert em_ordem(p.get_by_role("tab", name="Texto"), painel.get_by_label("Cole o texto"), perfil,
                    painel.get_by_role("button", name="Analisar"))

    p.get_by_role("tab", name="Arquivos").click()
    sync_api.expect(p.get_by_role("button", name="Anonimizar arquivo")).to_be_visible()
    sync_api.expect(painel.get_by_label("Cole o texto")).to_have_count(0)  # a troca de painel terminou
    perfil = painel.get_by_role("combobox", name="Perfil")
    sync_api.expect(perfil).to_be_visible()
    sync_api.expect(p.get_by_role("combobox", name="Perfil")).to_have_count(1)
    assert em_ordem(painel.get_by_text("ou arraste para cá"), perfil,
                    painel.get_by_role("button", name="Anonimizar arquivo"))
    assert p.problemas == []
    p.context.close()


def test_lateral_em_tela_larga_sem_deslocamento_ao_trocar_de_aba(navegador, servidor):
    """Em 1400 px, as opções e o botão de executar ficam numa lateral à direita da entrada; a entrada termina
    na linha do botão; trocar de aba não muda a altura do bloco (nada abaixo dele se desloca)."""
    p = abrir_pagina(navegador, servidor)
    visivel = "[role=tabpanel]:not([hidden]) "

    def medidas(alvo_entrada: str, botao: str) -> tuple[float, float, float]:
        sync_api.expect(p.locator(visivel + alvo_entrada)).to_be_visible()
        entrada = p.locator(visivel + alvo_entrada).bounding_box()
        lateral = p.locator(visivel + ".lateral").bounding_box()
        acao = p.locator(visivel + ".lateral").get_by_role("button", name=botao).bounding_box()
        assert lateral["x"] >= entrada["x"] + entrada["width"]  # a lateral fica à direita da entrada
        assert entrada["width"] > 2.5 * lateral["width"]  # a entrada ocupa cerca de 3/4
        return entrada["y"] + entrada["height"], acao["y"] + acao["height"], \
            p.locator(visivel + ".entrada-e-opcoes").bounding_box()["height"]

    base_texto, base_botao, altura_texto = medidas(".entrada .area", "Analisar")
    assert abs(base_texto - base_botao) <= 1
    p.get_by_role("tab", name="Arquivos").click()
    sync_api.expect(p.locator(visivel).get_by_label("Cole o texto")).to_have_count(0)
    _, _, altura_arquivos = medidas(".entrada .soltar", "Anonimizar arquivo")
    assert abs(altura_texto - altura_arquivos) <= 1
    assert p.problemas == []
    p.context.close()
