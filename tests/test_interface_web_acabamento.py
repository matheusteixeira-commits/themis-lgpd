"""Acabamento e acessibilidade da interface web no navegador (Playwright).

- axe-core (WCAG 2.2 AA e boas práticas) em cada estado, em 1400 e 390 px;
- ordem do Tab, foco visível e regiões vivas;
- botões que não mudam de largura durante o processamento e quadro da pré-visualização com a proporção
  da página antes de a imagem chegar (sem deslocamento de layout);
- sem animação em ações de teclado e com movimento reduzido.

O axe-core vem das dependências de desenvolvimento do frontend (``npm ci`` em ``frontend/``).
"""

import io
from pathlib import Path

import pytest

from apoio.navegador import abrir_pagina
from themis_lgpd import web

sync_api = pytest.importorskip("playwright.sync_api", reason="Playwright ausente (pip install playwright)")
pytestmark = pytest.mark.skipif(not web.disponivel(), reason="build do frontend ausente (npm run build)")

RAIZ = Path(__file__).resolve().parents[1]
EXEMPLOS = RAIZ / "exemplos"
AXE = RAIZ / "frontend" / "node_modules" / "axe-core" / "axe.min.js"
TEXTO = ("Eu, Maria Aparecida Souza, CPF 529.982.247-25, e-mail maria.souza@exemplo.com.br, solicito cópia "
         "do processo 00410.002123/2024-11.")
ETIQUETAS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"]
CELULAR = {"width": 390, "height": 844}

FOCO = """() => { const a = document.activeElement;
  if (!a || a === document.body) return null;
  const traco = el => { const c = getComputedStyle(el); return c.outlineStyle !== 'none' && parseFloat(c.outlineWidth) > 0
    || c.boxShadow !== 'none'; };
  // O campo de arquivo é invisível: o contorno do foco aparece no rótulo dele, que é o botão.
  const rotulo = a.id && document.querySelector('label[for="' + CSS.escape(a.id) + '"]');
  return {nome: (a.getAttribute('aria-label') || a.labels?.[0]?.innerText || a.closest('label')?.innerText
                 || a.innerText || '').trim(),
          papel: a.getAttribute('role') || a.tagName.toLowerCase(), visivel: traco(a) || !!rotulo && traco(rotulo),
          painel: a.closest('[role=tabpanel]')?.hidden ?? false}; }"""


def _axe(p) -> list[str]:
    if not AXE.exists():
        pytest.skip("axe-core ausente (npm ci em frontend/)")
    # O contraste é medido nas cores finais, não no meio de uma transição de cor.
    p.wait_for_function("() => document.getAnimations().length === 0")
    # evaluate não passa pela CSP da página, que recusaria um <script> injetado.
    p.evaluate(AXE.read_text(encoding="utf-8"))
    # Os guardas de foco da Base UI (spans com tabindex=0 e aria-hidden, nas bordas de seletores e popovers
    # abertos) existem só para devolver o foco ao componente: não são conteúdo. O axe os avalia conforme a
    # posição da lista na tela (inconclusivo num lugar, violação noutro); ficam fora, o resto da página não.
    violacoes = p.evaluate("async t => (await axe.run({exclude: [['[data-base-ui-focus-guard]']]},"
                           " {runOnly: {type: 'tag', values: t}})).violations"
                           ".map(v => v.id + ': ' + v.nodes.map(n => n.target.join(' ')).join(', '))", ETIQUETAS)
    return violacoes


def _desenhar_regiao(p):
    p.get_by_role("switch", name="Tarjar regiões manualmente").click()
    camada = p.get_by_test_id("camada-regioes")
    camada.scroll_into_view_if_needed()
    c = camada.bounding_box()
    p.mouse.move(c["x"] + c["width"] * 0.6, c["y"] + c["height"] * 0.8)
    p.mouse.down()
    p.mouse.move(c["x"] + c["width"] * 0.8, c["y"] + c["height"] * 0.85, steps=4)
    p.mouse.up()


def _anonimizar(p, botao="Anonimizar arquivo"):
    p.get_by_role("button", name=botao).click()
    sync_api.expect(p.get_by_role("tabpanel", name="Arquivos").get_by_role("heading", name="Resultado")).to_be_focused(
        timeout=120_000)


@pytest.mark.parametrize("tela", [None, CELULAR], ids=["1400px", "390px"])
def test_axe_sem_violacoes_em_cada_estado(navegador, servidor, tela):
    p = abrir_pagina(navegador, servidor, **({"viewport": tela} if tela else {}))
    estados = {"inicial": _axe(p)}
    p.get_by_role("button", name="Mais opções").click()
    sync_api.expect(p.get_by_role("dialog", name="Mais opções")).to_be_visible()
    estados["mais opções"] = _axe(p)
    p.keyboard.press("Escape")
    p.get_by_role("combobox", name="Perfil").click()
    sync_api.expect(p.get_by_role("listbox")).to_be_visible()
    estados["seletor aberto"] = _axe(p)
    p.keyboard.press("Escape")

    p.get_by_label("Cole o texto").fill(TEXTO)
    p.get_by_role("button", name="Analisar").click()
    sync_api.expect(p.get_by_role("heading", name="2 · Revise")).to_be_focused(timeout=60_000)
    estados["revisão"] = _axe(p)
    p.get_by_role("button", name="Gerar versão anonimizada").click()
    sync_api.expect(p.get_by_role("region", name="Texto anonimizado")).to_be_visible(timeout=60_000)
    estados["resultado do texto"] = _axe(p)

    p.get_by_role("tab", name="Arquivos").click()
    estados["arquivos"] = _axe(p)
    p.get_by_label("Escolher arquivos").set_input_files(str(EXEMPLOS / "despacho_ficticio.pdf"))
    _anonimizar(p)
    _desenhar_regiao(p)
    sync_api.expect(p.get_by_role("list", name="Regiões marcadas")).to_contain_text("pendente")
    estados["arquivo com região"] = _axe(p)
    p.get_by_label("Escolher arquivos").set_input_files([str(EXEMPLOS / "despacho_ficticio.pdf"),
                                                         str(EXEMPLOS / "oficio_ficticio.docx")])
    _anonimizar(p, "Anonimizar 2 arquivos")
    estados["vários arquivos"] = _axe(p)

    assert {estado: v for estado, v in estados.items() if v} == {}
    assert p.problemas == []
    p.context.close()


def test_ordem_do_tab_foco_visivel_e_regioes_vivas(pagina):
    p = pagina
    p.get_by_label("Cole o texto").fill(TEXTO)
    p.get_by_role("button", name="Analisar").click()
    sync_api.expect(p.get_by_role("status").filter(has_text="Análise concluída")).to_have_count(1, timeout=60_000)

    p.get_by_role("tab", name="Arquivos").click()
    p.get_by_label("Escolher arquivos").set_input_files(str(EXEMPLOS / "despacho_ficticio.pdf"))
    _anonimizar(p)
    _desenhar_regiao(p)
    previa = p.get_by_role("region", name="Pré-visualização")
    sync_api.expect(previa.get_by_role("status")).to_contain_text("Região marcada, pendente")
    sync_api.expect(p.locator(".pendente [role=status]")).to_contain_text("regiões marcadas")

    p.locator("body").click(position={"x": 2, "y": 2})
    paradas = []
    for _ in range(80):
        p.keyboard.press("Tab")
        foco = p.evaluate(FOCO)
        if foco is None:
            break
        paradas.append(foco)
    nomes = [f["nome"] for f in paradas]
    assert [f["nome"] for f in paradas if not f["visivel"]] == []  # foco visível em todas as paradas
    assert not any(f["painel"] for f in paradas)  # nada da aba escondida recebe foco
    # A ordem da jornada: os arquivos, depois perfil e substituição, depois executar.
    esperado = ["Escolher arquivos", "Retirar despacho_ficticio.pdf", "Mais opções", "Anonimizar arquivo",
                "Tarjar regiões manualmente", "Esquerda (%)", "Adicionar região na página 1", "Marcar todos",
                "Anonimizar de novo", "Baixar despacho_ficticio_anonimizado.pdf", "Relatório (JSON)"]
    posicoes = [next(i for i, n in enumerate(nomes) if n.startswith(e)) for e in esperado]
    assert posicoes == sorted(posicoes), nomes


def test_botoes_nao_mudam_de_largura_ao_processar(pagina):
    p = pagina
    retidos = []
    p.route("**/v1/analisar", lambda rota: retidos.append(rota))
    p.route("**/v1/arquivos/anonimizar", lambda rota: retidos.append(rota))
    medir = """async nome => { const b = [...document.querySelectorAll('[role=tabpanel]:not([hidden]) button')]
        .find(x => x.innerText.includes(nome));
      const antes = b.getBoundingClientRect().width; b.click();
      await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
      return [antes, b.getBoundingClientRect().width, b.getAttribute('aria-busy')]; }"""

    p.get_by_label("Cole o texto").fill(TEXTO)
    antes, durante, ocupado = p.evaluate(medir, "Analisar")
    assert ocupado == "true" and antes == durante
    sync_api.expect(p.get_by_role("button", name="1 Analisando…")).to_be_disabled()
    retidos.pop().continue_()
    sync_api.expect(p.get_by_role("heading", name="2 · Revise")).to_be_visible(timeout=60_000)

    p.get_by_role("tab", name="Arquivos").click()
    p.get_by_label("Escolher arquivos").set_input_files(str(EXEMPLOS / "despacho_ficticio.pdf"))
    antes, durante, ocupado = p.evaluate(medir, "Anonimizar arquivo")
    assert ocupado == "true" and antes == durante
    retidos.pop().continue_()
    sync_api.expect(p.get_by_role("tabpanel", name="Arquivos").get_by_role("heading", name="Resultado")).to_be_visible(
        timeout=120_000)


def test_previa_reserva_a_proporcao_da_pagina_antes_da_imagem(pagina, tmp_path):
    pdfium = pytest.importorskip("pypdfium2")
    documento = pdfium.PdfDocument.new()
    documento.new_page(842, 595)  # A4 deitado
    buf = io.BytesIO()
    documento.save(buf)
    documento.close()

    p = pagina
    retidas = []
    p.route("**/v1/resultados/*/paginas/*", lambda rota: retidas.append(rota))
    p.get_by_role("tab", name="Arquivos").click()
    p.get_by_label("Escolher arquivos").set_input_files({"name": "deitado.pdf", "mimeType": "application/pdf",
                                                         "buffer": buf.getvalue()})
    _anonimizar(p)
    folha = p.locator(".previa-folha")
    sync_api.expect(folha).to_have_attribute("aria-busy", "true")
    # O passo novo entra subindo alguns pixels (transform, sem mexer no layout): mede-se depois da entrada.
    p.wait_for_function("() => document.getAnimations().length === 0")
    caixa = folha.bounding_box()
    assert abs(caixa["width"] / caixa["height"] - 842 / 595) < 0.02  # deitada, antes de a imagem chegar
    retidas.pop().continue_()
    sync_api.expect(folha).to_have_attribute("aria-busy", "false")
    assert folha.bounding_box() == caixa  # a imagem não mudou o tamanho do quadro


def test_sem_animacao_no_teclado_e_movimento_reduzido(navegador, servidor):
    p = abrir_pagina(navegador, servidor)
    transicao = "() => getComputedStyle(document.querySelector('.abas-indicador')).transitionProperty"
    assert p.evaluate(transicao) == "clip-path"
    p.get_by_role("tab", name="Texto").focus()
    p.keyboard.press("ArrowRight")  # troca de aba pelo teclado: sem animação
    assert p.evaluate(transicao) == "none"
    p.get_by_role("tab", name="Texto").click()  # o clique devolve as transições
    assert p.evaluate(transicao) == "clip-path"
    p.context.close()

    p = abrir_pagina(navegador, servidor, reduced_motion="reduce")
    assert p.evaluate(transicao) == "none"  # o fio da aba não desliza
    # A cor continua mudando com suavidade: movimento reduzido não é movimento zero.
    assert "color" in p.evaluate("() => getComputedStyle(document.querySelector('.aba')).transitionProperty")
    # A tarja da capa não varre; o texto de apoio só aparece, sem subir.
    assert p.evaluate("() => getComputedStyle(document.querySelector('.tarja-entrada'), '::after').animationName"
                      ) == "none"
    assert p.evaluate("() => getComputedStyle(document.querySelector('.apoio')).animationName") == "aparecer"
    p.context.close()
