"""Fixtures compartilhados: instâncias do anonimizador (o modelo de linguagem é carregado uma vez) e a
interface web no navegador (servidor real e Playwright)."""

import pytest

from apoio.navegador import abrir_pagina
from themis_lgpd import Anonimizador


@pytest.fixture(scope="session")
def anon() -> Anonimizador:
    return Anonimizador()


@pytest.fixture(scope="session")
def anon_maxima() -> Anonimizador:
    return Anonimizador("maxima")


@pytest.fixture(scope="session")
def anon_sem_ner() -> Anonimizador:
    return Anonimizador(usar_ner=False)


# ------------------------------------------------------------------ interface web no navegador (Playwright)
def _porta_livre() -> int:
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _servidor_da_interface(**env):
    """Sobe o servidor real da interface (``themis_lgpd.web.servir``) num processo à parte, sem o modelo."""
    import json
    import os
    import subprocess
    import sys
    import time
    import urllib.request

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
    proc, url = _servidor_da_interface()
    yield url
    proc.kill()
    proc.wait()


@pytest.fixture(scope="module")
def servidor_demo():
    proc, url = _servidor_da_interface(THEMIS_DEMO="1", THEMIS_CONTATO="responsavel@example.org, segunda@example.org")
    yield url
    proc.kill()
    proc.wait()


@pytest.fixture(scope="module")
def navegador():
    """Chromium do Playwright ou, no Windows, o Edge ou o Chrome instalados."""
    sync_api = pytest.importorskip("playwright.sync_api", reason="Playwright ausente (pip install playwright)")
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
    p = abrir_pagina(navegador, servidor)
    yield p
    p.context.close()
