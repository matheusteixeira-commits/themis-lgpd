"""``themis app``: detecção do WebView2, janela do pywebview e volta ao navegador.

Sem abrir janela: o pywebview é trocado por um falso, e o servidor da interface por um servidor
Uvicorn mínimo, para conferir a ordem (servidor no ar → janela → servidor encerrado ao fechar). A
janela de verdade, com o WebView2, é verificada no pacote portátil (``scripts/verificar_pacote_windows.py``).
"""

import sys
import urllib.request
from types import SimpleNamespace

import pytest
import uvicorn

from themis_lgpd import aplicativo, web
from themis_lgpd.cli import main


async def _pagina(scope, receive, send):
    if scope["type"] != "http":
        return
    await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]})
    await send({"type": "http.response.body", "body": b"ok"})


@pytest.fixture
def servidor_falso(monkeypatch):
    """Troca o servidor da interface por um mínimo e guarda o que foi criado."""
    criados = []

    def preparar(endereco, porta):
        s = uvicorn.Server(uvicorn.Config(_pagina, host=endereco, port=porta, log_level="warning"))
        criados.append(s)
        return s

    monkeypatch.setattr(web, "preparar", preparar)
    return criados


class _WebviewFalso:
    def __init__(self):
        self.settings = {"ALLOW_DOWNLOADS": False, "ALLOW_FILE_URLS": True, "OPEN_EXTERNAL_LINKS_IN_BROWSER": False,
                         "REMOTE_DEBUGGING_PORT": None}
        self.screens = [SimpleNamespace(width=1366, height=768)]
        self.janelas, self.inicio = [], None

    def create_window(self, titulo, url, **opcoes):
        # Quando a janela é criada, o servidor já responde.
        with urllib.request.urlopen(url) as r:  # noqa: S310 - endereço local do teste
            assert r.read() == b"ok"
        self.janelas.append((titulo, url, opcoes))

    def start(self, **opcoes):
        self.inicio = opcoes  # volta na hora, como se a pessoa fechasse a janela


def test_abre_a_janela_com_o_servidor_no_ar_e_encerra_ao_fechar(monkeypatch, servidor_falso):
    falso = _WebviewFalso()
    monkeypatch.setattr(aplicativo, "_pywebview", lambda: falso)
    monkeypatch.setattr(aplicativo, "webview2_instalado", lambda: True)
    assert aplicativo.abrir(porta_depuracao=9555) == 0
    [(titulo, url, opcoes)] = falso.janelas
    assert titulo == "Themis LGPD" and url.startswith("http://127.0.0.1:")
    assert (opcoes["width"], opcoes["height"]) == (1366 - 40, 768 - 80)  # cabe na tela
    assert falso.inicio == {"private_mode": True}  # nada do WebView2 fica gravado
    assert falso.settings["ALLOW_DOWNLOADS"] and not falso.settings["ALLOW_FILE_URLS"]
    assert falso.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] and falso.settings["REMOTE_DEBUGGING_PORT"] == 9555
    [servidor] = servidor_falso
    assert servidor.should_exit  # fechar a janela encerra o servidor
    with pytest.raises(OSError):
        urllib.request.urlopen(url, timeout=2)  # noqa: S310 - endereço local do teste


def test_porta_de_depuracao_fechada_por_padrao(monkeypatch, servidor_falso):
    falso = _WebviewFalso()
    monkeypatch.setattr(aplicativo, "_pywebview", lambda: falso)
    monkeypatch.setattr(aplicativo, "webview2_instalado", lambda: True)
    assert aplicativo.abrir() == 0
    assert falso.settings["REMOTE_DEBUGGING_PORT"] is None


@pytest.mark.parametrize("motivo", ["sem WebView2", "sem pywebview", "pedido"])
def test_sem_janela_abre_no_navegador(monkeypatch, servidor_falso, capsys, motivo):
    monkeypatch.setattr(aplicativo, "webview2_instalado", lambda: motivo != "sem WebView2")
    monkeypatch.setattr(aplicativo, "_pywebview", lambda: None if motivo == "sem pywebview" else _WebviewFalso())
    abertas = []

    def abrir_navegador(url):
        abertas.append(url)
        servidor_falso[0].should_exit = True  # como a pessoa fechando o terminal

    monkeypatch.setattr("webbrowser.open", abrir_navegador)
    assert aplicativo.abrir(janela=motivo != "pedido") == 0
    assert abertas and abertas[0].startswith("http://127.0.0.1:")
    saida = capsys.readouterr().out
    assert "Feche esta janela" in saida
    if motivo == "sem WebView2" and sys.platform == "win32":
        assert "WebView2" in saida  # diz por que não abriu a janela


def test_servidor_que_nao_sobe_e_avisado(monkeypatch, capsys):
    class _Quebrado:
        started = False

        def run(self):
            raise OSError("porta ocupada")

    monkeypatch.setattr(web, "preparar", lambda endereco, porta: _Quebrado())
    monkeypatch.setattr("threading.excepthook", lambda args: None)
    assert aplicativo.abrir() == 1
    assert "não iniciou" in capsys.readouterr().err


@pytest.mark.skipif(sys.platform != "win32", reason="registro do Windows")
@pytest.mark.parametrize(("valores", "esperado"), [
    ({}, False),
    ({r"SOFTWARE\WOW6432Node": "0.0.0.0"}, False),
    ({r"SOFTWARE\WOW6432Node": ""}, False),
    ({r"SOFTWARE\WOW6432Node": "131.0.2903.70"}, True),
    ({"Software": "131.0.2903.70"}, True),  # instalado só para o usuário (HKCU)
])
def test_webview2_pelo_registro(monkeypatch, valores, esperado):
    import winreg

    class _Chave:
        def __init__(self, caminho):
            self.caminho = caminho

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def abrir_chave(raiz, caminho):
        base = caminho.split("\\Microsoft\\")[0]
        if base not in valores or (base == "Software") != (raiz == winreg.HKEY_CURRENT_USER):
            raise OSError("chave inexistente")
        assert caminho.endswith(aplicativo.CLIENTE_WEBVIEW2)
        return _Chave(base)

    monkeypatch.setattr(winreg, "OpenKey", abrir_chave)
    monkeypatch.setattr(winreg, "QueryValueEx", lambda chave, nome: (valores[chave.caminho], 1))
    assert aplicativo.webview2_instalado() is esperado


def test_webview2_fora_do_windows(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert aplicativo.webview2_instalado() is False


def test_comando_app(monkeypatch):
    chamadas = []
    monkeypatch.setattr(web, "disponivel", lambda: True)
    monkeypatch.setattr(aplicativo, "abrir", lambda **k: chamadas.append(k) or 0)
    assert main(["app"]) == 0
    assert main(["app", "--navegador", "--porta", "8700"]) == 0
    assert chamadas == [
        {"janela": True, "porta": None, "porta_depuracao": None, "ocultar_console": False},
        {"janela": False, "porta": 8700, "porta_depuracao": None, "ocultar_console": False},
    ]
    monkeypatch.setattr(web, "disponivel", lambda: False)
    assert main(["app"]) == 1
