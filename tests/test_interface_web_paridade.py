"""Paridade com a interface Streamlit, removida na 1.1.0: cada recurso dela tem um teste no navegador.

A tabela :data:`PARIDADE` liga cada recurso de ``src/themis_lgpd/ui/app.py`` (versão 1.0) ao teste
Playwright que o cobre na nova interface. :func:`test_tabela_de_paridade_aponta_para_testes_existentes`
confere que cada teste citado existe; os recursos que nenhum outro arquivo cobria são testados aqui.
"""

import ast
import io
import re
from pathlib import Path

import pytest

from apoio.navegador import abrir_pagina
from conftest import _servidor_da_interface
from themis_lgpd import web

sync_api = pytest.importorskip("playwright.sync_api", reason="Playwright ausente (pip install playwright)")
pytestmark = pytest.mark.skipif(not web.disponivel(), reason="build do frontend ausente (npm run build)")

TESTES = Path(__file__).resolve().parent
TEXTO = "O pedido de Maria Aparecida Souza, CPF 529.982.247-25, portadora de diabetes tipo 2, sobre o Projeto Sigilo X."

#: Recurso da interface Streamlit (1.0) → teste da nova interface que o cobre.
PARIDADE = [
    # Barra lateral (agora a linha de opções acima do documento)
    ("Perfil, com a descrição do perfil escolhido", "test_interface_web_paridade.py::test_opcoes_mudam_a_analise"),
    ("Como substituir (modos)", "test_interface_web_paridade.py::test_opcoes_mudam_a_analise"),
    ("Modo HMAC escondido na demonstração", "test_interface_web_paridade.py::test_demonstracao_avisa_e_esconde_o_hmac"),
    ("Manter nomes de agentes públicos", "test_interface_web_paridade.py::test_opcoes_mudam_a_analise"),
    ("Listas Nunca tarjar e Sempre tarjar", "test_interface_web_paridade.py::test_opcoes_mudam_a_analise"),
    ("Garantias de privacidade e de revisão humana", "test_interface_web_paridade.py::test_capa_e_rodape"),
    ("Versão e código-fonte", "test_interface_web_paridade.py::test_capa_e_rodape"),
    ("Aviso da demonstração pública", "test_interface_web_paridade.py::test_demonstracao_avisa_e_esconde_o_hmac"),
    ("Limite de uso por sessão", "test_interface_web_paridade.py::test_limite_de_uso_e_avisado"),
    # Texto
    ("Colar o texto, com o limite de caracteres", "test_interface_web_paridade.py::test_campo_de_texto_e_seus_limites"),
    ("1 · Analisar, desabilitado sem texto", "test_interface_web_paridade.py::test_campo_de_texto_e_seus_limites"),
    ("2 · Revise: texto com as marcas e legenda", "test_interface_web_texto.py::test_fluxo_completo_com_revisao_e_downloads"),
    ("Marcas legíveis sem depender da cor", "test_interface_web_paridade.py::test_marcas_legiveis_sem_depender_de_cor"),
    ("Tabela de revisão: desmarcar vira alerta", "test_interface_web_texto.py::test_fluxo_completo_com_revisao_e_downloads"),
    ("Tarjar também (um trecho por linha)", "test_interface_web_texto.py::test_fluxo_completo_com_revisao_e_downloads"),
    ("3 · Gerar: resultado destacado, avisos e TXT", "test_interface_web_texto.py::test_fluxo_completo_com_revisao_e_downloads"),
    ("Análise vale só para o mesmo texto e opções", "test_interface_web_texto.py::test_mudar_o_texto_pede_nova_analise"),
    ("Conteúdo do documento nunca vira HTML", "test_interface_web_paridade.py::test_conteudo_nunca_vira_html"),
    # Relatórios
    ("Relatórios XLSX, JSON e nota de tarjamento", "test_interface_web_texto.py::test_fluxo_completo_com_revisao_e_downloads"),
    ("Relatório interno só com confirmação", "test_interface_web_texto.py::test_fluxo_completo_com_revisao_e_downloads"),
    ("Sem relatório interno na demonstração", "test_interface_web_texto.py::test_demonstracao_sem_relatorio_interno"),
    # Um arquivo
    ("Envio com os formatos e limites da configuração", "test_interface_web_arquivos.py::test_limites_da_demonstracao"),
    ("Anonimizar arquivo e números (tarjados, alertas, regiões)",
     "test_interface_web_arquivos.py::test_pdf_com_regiao_desenhada_e_revisao"),
    ("Pré-visualização paginada", "test_interface_web_paridade.py::test_previa_paginada_e_regiao_na_segunda_pagina"),
    ("Região arrastando o mouse", "test_interface_web_arquivos.py::test_pdf_com_regiao_desenhada_e_revisao"),
    ("Região por coordenadas, inválida recusada, remover",
     "test_interface_web_arquivos.py::test_pdf_com_regiao_desenhada_e_revisao"),
    ("Aviso de regiões ainda não aplicadas", "test_interface_web_paridade.py::test_previa_paginada_e_regiao_na_segunda_pagina"),
    ("Revisão: desmarcados entram em Nunca tarjar", "test_interface_web_arquivos.py::test_pdf_com_regiao_desenhada_e_revisao"),
    ("Download do arquivo e relatórios", "test_interface_web_arquivos.py::test_pdf_com_regiao_desenhada_e_revisao"),
    ("OCR de imagem digitalizada", "test_interface_web_arquivos.py::test_imagem_digitalizada_passa_por_ocr"),
    ("Erro de arquivo sem detalhes do conteúdo", "test_interface_web_paridade.py::test_arquivo_invalido_sem_detalhes"),
    # Vários arquivos
    ("Até 50 arquivos (10 na demonstração)", "test_interface_web_arquivos.py::test_limites_da_demonstracao"),
    ("ZIP com manifesto, números e tabela por arquivo",
     "test_interface_web_arquivos.py::test_varios_arquivos_em_zip_com_manifesto"),
]


def test_tabela_de_paridade_aponta_para_testes_existentes():
    existentes = {}
    for arquivo in {ref.split("::")[0] for _, ref in PARIDADE}:
        arvore = ast.parse((TESTES / arquivo).read_text(encoding="utf-8"))
        existentes[arquivo] = {n.name for n in arvore.body if isinstance(n, ast.FunctionDef)}
    faltando = [ref for _, ref in PARIDADE if ref.split("::")[1] not in existentes[ref.split("::")[0]]]
    assert faltando == []


def _analisar(p, texto: str):
    p.get_by_label("Cole o texto").fill(texto)
    p.get_by_role("button", name="1 Analisar").click()
    sync_api.expect(p.get_by_role("heading", name="2 · Revise")).to_be_focused(timeout=60_000)


def _gerar(p):
    p.get_by_role("button", name="3 Gerar versão anonimizada").click()
    sync_api.expect(p.get_by_role("heading", name="Resultado").first).to_be_focused(timeout=60_000)


def _escolher(p, campo: str, opcao: str):
    p.get_by_role("combobox", name=campo).click()
    p.get_by_role("option", name=opcao).click()


def test_opcoes_mudam_a_analise(pagina):
    p = pagina
    revisao = p.get_by_role("region", name="Texto com as marcas da revisão")

    # Perfil: a descrição acompanha, e o dado de saúde passa de tarja a alerta em "Somente identificadores".
    _analisar(p, TEXTO)
    sync_api.expect(p.get_by_role("checkbox", name="Tarjar Dado de saúde: portadora de diabetes tipo 2")).to_be_checked()
    _escolher(p, "Perfil", "Somente identificadores")
    sync_api.expect(p.get_by_text("Tarja apenas o que identifica diretamente a pessoa")).to_be_visible()
    _analisar(p, TEXTO)
    sync_api.expect(revisao.locator("mark.marca-alertar")).to_have_text(["portadora de diabetes tipo 2"])

    # Listas: "Nunca tarjar" tira o nome da análise; "Sempre tarjar" acrescenta o projeto.
    p.get_by_role("button", name="Mais opções").click()
    p.get_by_label("Nunca tarjar").fill("Maria Aparecida Souza")
    p.get_by_label("Sempre tarjar").fill("Projeto Sigilo X")
    p.get_by_label("Sempre tarjar").blur()
    p.keyboard.press("Escape")
    sync_api.expect(p.get_by_role("button", name=re.compile(r"Mais opções.*2 ativas"))).to_be_visible()
    _analisar(p, TEXTO)
    sync_api.expect(revisao.locator("mark.marca-tarjar")).to_have_text(["529.982.247-25", "Projeto Sigilo X"])

    # Modo: a tarja substitui o CPF por blocos, sem etiqueta.
    _escolher(p, "Como substituir", "tarja")
    _analisar(p, TEXTO)
    _gerar(p)
    saida = p.get_by_role("region", name="Texto anonimizado")
    sync_api.expect(saida).to_contain_text("████")
    sync_api.expect(saida).not_to_contain_text("[CPF]")
    sync_api.expect(saida).not_to_contain_text("529.982.247-25")

    # Agentes públicos em exercício da função: o nome do secretário fica.
    p.get_by_role("button", name="Mais opções").click()
    p.get_by_label("Nunca tarjar").fill("")
    p.get_by_label("Nunca tarjar").blur()
    p.get_by_label("Manter nomes de agentes públicos em exercício da função").check()
    p.keyboard.press("Escape")
    _analisar(p, "Despacho do Secretário de Estado de Saúde, João Pereira da Silva, sobre o pedido de "
                 "Maria Aparecida Souza.")
    sync_api.expect(revisao.locator("mark.marca-tarjar")).to_have_text(["Maria Aparecida Souza"])
    sync_api.expect(revisao.locator("mark.marca-manter")).to_have_text(["João Pereira da Silva"])
    assert p.problemas == []


def test_demonstracao_avisa_e_esconde_o_hmac(navegador, servidor, servidor_demo):
    p = abrir_pagina(navegador, servidor)
    p.get_by_role("combobox", name="Como substituir").click()
    sync_api.expect(p.get_by_role("option", name="hmac")).to_be_visible()
    sync_api.expect(p.get_by_text("Demonstração pública")).to_have_count(0)
    p.context.close()

    p = abrir_pagina(navegador, servidor_demo)
    sync_api.expect(p.get_by_role("note")).to_contain_text("Use só dados fictícios")
    p.get_by_role("combobox", name="Como substituir").click()
    sync_api.expect(p.get_by_role("option")).not_to_have_count(0)
    sync_api.expect(p.get_by_role("option", name="hmac")).to_have_count(0)  # a chave seria do servidor
    assert p.problemas == []
    p.context.close()


@pytest.fixture(scope="module")
def servidor_limitado():
    proc, url = _servidor_da_interface(THEMIS_LIMITE_REQ_MINUTO="2")
    yield url
    proc.kill()
    proc.wait()


def test_limite_de_uso_e_avisado(navegador, servidor_limitado):
    p = abrir_pagina(navegador, servidor_limitado)
    for _ in range(2):
        _analisar(p, TEXTO)
    p.get_by_role("button", name="1 Analisar").click()
    sync_api.expect(p.get_by_role("alert")).to_contain_text("Muitos pedidos seguidos. Aguarde um pouco e tente de novo.")
    p.context.close()


def test_campo_de_texto_e_seus_limites(pagina):
    from themis_lgpd.config import carregar

    p = pagina
    analisar = p.get_by_role("button", name="1 Analisar")
    sync_api.expect(analisar).to_be_disabled()
    p.get_by_label("Cole o texto").fill("   ")
    sync_api.expect(analisar).to_be_disabled()  # só espaços não contam
    p.get_by_label("Cole o texto").fill("CPF 529.982.247-25")
    sync_api.expect(analisar).to_be_enabled()
    sync_api.expect(p.get_by_label("Cole o texto")).to_have_attribute("maxlength", str(carregar().max_caracteres))


def test_capa_e_rodape(pagina):
    from themis_lgpd import __version__

    p = pagina
    sync_api.expect(p.get_by_role("heading", level=1)).to_have_text("Anonimização de documentos públicos")
    sync_api.expect(p.get_by_role("banner")).to_contain_text(f"v{__version__}")
    rodape = p.get_by_role("contentinfo")
    sync_api.expect(rodape).to_contain_text("Nada é gravado, registrado em log ou enviado a terceiros")
    sync_api.expect(rodape).to_contain_text("não substitui, a revisão humana")
    sync_api.expect(rodape.get_by_role("link", name="código-fonte")).to_have_attribute(
        "href", "https://github.com/matheusteixeira-commits/themis-lgpd")


#: Os mesmos ataques que a interface Streamlit testava no realce de HTML.
ATAQUES = [
    '<img src=x onerror="alert(1)"',  # tag não fechada
    "<script>alert(document.cookie)</script>",
    "![rastreio](https://atacante.example/pixel.png)",  # Markdown que viraria um pedido externo
    "[clique](javascript:alert(1))",
    "&lt;b&gt;entidade&lt;/b&gt;",
]


@pytest.mark.parametrize("ataque", ATAQUES)
def test_conteudo_nunca_vira_html(pagina, ataque):
    p = pagina
    _analisar(p, f"Maria Aparecida Souza, CPF 529.982.247-25. {ataque}")
    _gerar(p)
    for nome in ("Texto com as marcas da revisão", "Texto anonimizado"):
        regiao = p.get_by_role("region", name=nome)
        sync_api.expect(regiao).to_contain_text(ataque)  # aparece como texto, literalmente
        # Dentro do texto, só os elementos da própria interface: nenhum vindo do documento.
        assert set(regiao.evaluate("r => [...r.querySelectorAll('*')].map(e => e.tagName.toLowerCase())")) <= {
            "span", "mark"}
    assert p.problemas == []  # nenhum alert(), nenhum pedido para fora


def test_marcas_legiveis_sem_depender_de_cor(pagina):
    p = pagina
    _analisar(p, "Maria Aparecida Souza, CPF 529.982.247-25, e-mail maria@exemplo.com.")
    p.get_by_role("checkbox", name="Tarjar E-mail: maria@exemplo.com").uncheck()
    revisao = p.get_by_role("region", name="Texto com as marcas da revisão")
    # O que o leitor de tela lê junto de cada trecho: tipo, ação e base legal.
    leitura = revisao.locator(".so-leitor").all_inner_texts()
    cpf = next(t for t in leitura if "CPF" in t)
    assert "será tarjado" in cpf and "LGPD" in cpf
    assert any("E-mail: alerta para revisão" in t for t in leitura)
    # Além da cor: símbolo e rótulo visíveis, e sublinhado contínuo (tarja) ou tracejado (alerta).
    sync_api.expect(revisao.locator(".marca-rotulo").filter(has_text="CPF")).to_have_text("■ CPF")
    estilo = "e => getComputedStyle(e).borderBottomStyle"
    assert revisao.locator("mark.marca-tarjar").first.evaluate(estilo) == "solid"
    assert revisao.locator("mark.marca-alertar").evaluate(estilo) == "dashed"
    legenda = p.get_by_role("list", name="Legenda das marcas")
    for item in ("Será tarjado", "Alerta para revisão", "Mantido", "contínuo", "tracejado", "pontilhado"):
        sync_api.expect(legenda).to_contain_text(item)


def _pdf_duas_paginas() -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawString(60, 790, "Despacho publico, primeira pagina.")
    c.showPage()
    c.drawString(60, 790, "Segunda pagina do despacho.")
    c.drawString(60, 120, "Rubrica ZXQWERTY do servidor")
    c.showPage()
    c.save()
    return buf.getvalue()


def test_previa_paginada_e_regiao_na_segunda_pagina(pagina, tmp_path):
    pdfplumber = pytest.importorskip("pdfplumber")
    p = pagina
    p.get_by_role("tab", name="Arquivos").click()
    p.get_by_label("Escolher arquivos").set_input_files({"name": "despacho.pdf", "mimeType": "application/pdf",
                                                         "buffer": _pdf_duas_paginas()})
    p.get_by_role("button", name="Anonimizar arquivo").click()
    sync_api.expect(p.get_by_role("img", name="Página 1 de 2 do arquivo anonimizado")).to_be_visible(timeout=120_000)
    p.get_by_role("button", name="Próxima").click()
    sync_api.expect(p.get_by_role("img", name="Página 2 de 2 do arquivo anonimizado")).to_be_visible()
    sync_api.expect(p.get_by_role("spinbutton", name="Página")).to_have_value("2")

    p.get_by_role("switch", name="Tarjar regiões manualmente").click()
    for rotulo, valor in (("Esquerda (%)", "5"), ("Topo (%)", "82"), ("Direita (%)", "70"), ("Base (%)", "90")):
        p.get_by_label(rotulo).fill(valor)
    p.get_by_role("button", name="Adicionar região na página 2").click()
    sync_api.expect(p.locator(".pendente")).to_contain_text("Há mudanças ainda não aplicadas (regiões marcadas)")
    p.get_by_role("button", name="Anonimizar de novo").click()
    sync_api.expect(p.locator(".pendente")).to_contain_text("Sem mudanças pendentes", timeout=120_000)
    sync_api.expect(p.get_by_role("list", name="Avisos")).to_contain_text("manualmente na(s) página(s) 2")

    with p.expect_download() as d:
        p.get_by_role("button", name="Baixar despacho_anonimizado.pdf").click()
    d.value.save_as(tmp_path / "saida.pdf")
    with pdfplumber.open(tmp_path / "saida.pdf") as pdf:
        assert "ZXQWERTY" not in (pdf.pages[1].extract_text() or "")
        assert "primeira pagina" in (pdf.pages[0].extract_text() or "")
    assert p.problemas == []


def test_arquivo_invalido_sem_detalhes(pagina):
    p = pagina
    p.get_by_role("tab", name="Arquivos").click()
    falso = {"name": "falso.pdf", "mimeType": "application/pdf",
             "buffer": "Não sou PDF: CPF 529.982.247-25, segredo interno.".encode()}
    p.get_by_label("Escolher arquivos").set_input_files(falso)
    p.get_by_role("button", name="Anonimizar arquivo").click()
    alerta = p.get_by_role("tabpanel", name="Arquivos").get_by_role("alert")
    sync_api.expect(alerta).to_be_visible(timeout=60_000)
    texto = alerta.inner_text()
    assert "529.982.247-25" not in texto and "segredo" not in texto  # a mensagem não repete o conteúdo
    sync_api.expect(p.get_by_role("tabpanel", name="Arquivos").get_by_role("heading", name="Resultado")).to_have_count(0)
