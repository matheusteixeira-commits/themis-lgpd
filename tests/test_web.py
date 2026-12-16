"""Interface web servida pela API (frontend React compilado em web/estatico)."""

import html
import importlib
import json
import re

import pytest
from fastapi.testclient import TestClient

from themis_lgpd import web

pytestmark = pytest.mark.skipif(not web.disponivel(), reason="build do frontend ausente (npm run build)")


def _app(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, str(v))
    import themis_lgpd.api.app as modulo

    modulo = importlib.reload(modulo)
    web.montar(modulo.app)
    return modulo


@pytest.fixture
def cliente(monkeypatch):
    modulo = _app(monkeypatch, THEMIS_TOKEN_SESSAO="token-ficticio-de-teste", THEMIS_USAR_NER=0)
    return TestClient(modulo.app, base_url="http://127.0.0.1")  # Host local, exigido pela API


def _meta(pagina: str, nome: str) -> str:
    return html.unescape(re.search(rf'<meta name="{nome}" content="([^"]*)"', pagina).group(1))


def test_pagina_com_csp_sem_dominios_externos(cliente):
    r = cliente.get("/")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    csp = r.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "http" not in csp and "data:" not in csp
    # A pré-visualização desenha as páginas num <canvas>: imagens só do próprio servidor, sem blob:.
    assert "img-src 'self';" in csp and "blob:" not in csp
    assert "https://" not in r.text  # nada de CDN na página
    assert r.headers["cache-control"] == "no-store"  # a página leva o token de sessão


def test_token_de_sessao_vai_na_pagina_e_e_exigido_pela_api(cliente):
    pagina = cliente.get("/").text
    assert _meta(pagina, "themis-sessao") == "token-ficticio-de-teste"
    assert cliente.get("/v1/perfis").status_code == 401
    assert cliente.get("/v1/perfis", headers={"X-Themis-Sessao": "token-ficticio-de-teste"}).status_code == 200


def test_dados_iniciais_vao_na_pagina_com_escape(cliente):
    dados = json.loads(_meta(cliente.get("/").text, "themis-dados"))
    assert dados["saude"]["versao"] and dados["saude"]["demo"] is False and dados["saude"]["contato"] is None
    assert dados["catalogo"]["padrao"] in [p["nome"] for p in dados["catalogo"]["perfis"]]
    assert "etiqueta" in dados["catalogo"]["modos"]
    assert dados["saude"]["modelo"] in {"sob_demanda", "carregando", "pronto", "falhou"}
    assert dados["qualidade"]["documentos"] > 0 and len(dados["qualidade"]["atencao"]) == 3
    limites = dados["limites"]
    assert (limites["max_mb"], limites["max_paginas"], limites["max_arquivos"]) == (50, 500, 50)
    assert {".pdf", ".png", ".docx", ".zip"} <= set(limites["extensoes"])
    marcado = web.pagina("x", {"texto": '"><script>alert(1)</script>'})
    assert "<script>alert(1)" not in marcado and "&lt;script&gt;" in marcado


def test_fontes_pre_carregadas_existem_no_pacote(cliente):
    pagina = cliente.get("/").text
    fontes = re.findall(r'<link rel="preload" href="\./(assets/[^"]+\.woff2)" as="font"', pagina)
    assert len(fontes) == 4
    for caminho in fontes:
        r = cliente.get("/" + caminho)
        assert r.status_code == 200 and r.headers["content-security-policy"].startswith("default-src 'none'; script")


def test_assets_servidos_pelo_pacote(cliente):
    pagina = cliente.get("/").text
    caminho = pagina.split('src="./', 1)[1].split('"', 1)[0]
    r = cliente.get("/" + caminho)
    assert r.status_code == 200 and "javascript" in r.headers["content-type"]
    assert "fonts.googleapis" not in r.text


def test_api_continua_com_csp_fechada(cliente):
    assert cliente.get("/saude").headers["content-security-policy"].startswith("default-src 'none'; frame")
