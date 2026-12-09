"""Interface web servida pela API (frontend React compilado em web/estatico)."""

import pytest
from fastapi.testclient import TestClient

from themis_lgpd import web
from themis_lgpd.api.app import app

pytestmark = pytest.mark.skipif(not web.disponivel(), reason="build do frontend ausente (npm run build)")


@pytest.fixture(scope="module")
def cliente():
    if not getattr(app.state, "interface_web", False):
        web.montar(app)
    return TestClient(app, base_url="http://127.0.0.1")  # Host local, exigido pelo PR 7


def test_pagina_com_csp_sem_dominios_externos(cliente):
    r = cliente.get("/")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    csp = r.headers["content-security-policy"]
    assert "script-src 'self'" in csp and "http" not in csp
    assert "https://" not in r.text  # nada de CDN na página


def test_assets_servidos_pelo_pacote(cliente):
    html = cliente.get("/").text
    caminho = html.split('src="./', 1)[1].split('"', 1)[0]
    r = cliente.get("/" + caminho)
    assert r.status_code == 200 and "javascript" in r.headers["content-type"]
    assert "fonts.googleapis" not in r.text


def test_api_continua_com_csp_fechada(cliente):
    assert cliente.get("/saude").headers["content-security-policy"].startswith("default-src 'none'")
