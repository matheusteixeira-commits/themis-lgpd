"""Themis LGPD como aplicativo de janela no Windows (``themis app``).

O servidor da interface sobe numa porta livre de ``127.0.0.1`` (com o token de sessão de
:func:`themis_lgpd.web.preparar`), e a página abre numa janela própria do **pywebview**, desenhada pelo
**WebView2** do Windows (o mesmo motor do Edge). Fechar a janela encerra o servidor e o processo.

Sem o WebView2 instalado (Windows antigo ou sem o runtime), sem o pywebview (instalação sem o extra
``app``) ou fora do Windows, a página abre no navegador padrão, como em ``themis interface``, e o
servidor fica no ar até o terminal ser fechado.

Privacidade: a janela usa o modo privado do pywebview (nada de cache, cookies ou armazenamento do
WebView2 fica gravado depois de fechar), e os downloads que a pessoa pede vão para a pasta de
downloads do Windows. A porta de depuração do WebView2 só é aberta com ``--porta-depuracao``, usada
para verificar o pacote portátil, e escuta só em ``127.0.0.1``.
"""

from __future__ import annotations

import socket
import sys
import threading
import time

#: Cliente do WebView2 Runtime no registro do Windows (documentação da Microsoft para detectar o runtime).
CLIENTE_WEBVIEW2 = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
TITULO = "Themis LGPD"
#: Tamanho inicial da janela: o da regra de espaço da interface, limitado à tela.
LARGURA, ALTURA = 1400, 1000


def webview2_instalado() -> bool:
    """Informa se o WebView2 Runtime está instalado (só no Windows).

    Confere, como recomenda a Microsoft, o valor ``pv`` da chave do cliente do WebView2 em
    ``HKLM\\SOFTWARE\\WOW6432Node`` (Windows de 64 bits), ``HKLM\\SOFTWARE`` e ``HKCU\\Software``:
    uma versão diferente de vazio e de ``0.0.0.0`` indica o runtime instalado.
    """
    if sys.platform != "win32":
        return False
    import winreg

    for raiz, base in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node"), (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE"),
                       (winreg.HKEY_CURRENT_USER, "Software")):
        try:
            with winreg.OpenKey(raiz, rf"{base}\{CLIENTE_WEBVIEW2}") as chave:
                versao, _ = winreg.QueryValueEx(chave, "pv")
        except OSError:
            continue
        if isinstance(versao, str) and versao.strip() not in ("", "0.0.0.0"):  # noqa: S104  # nosec B104 - versão, não endereço
            return True
    return False


def _pywebview():
    """O módulo ``webview`` (pywebview), ou ``None`` quando não está instalado ou não carrega."""
    try:
        import webview
    except Exception:  # noqa: BLE001 - qualquer falha ao carregar (pythonnet, .NET) leva ao navegador
        return None
    return webview


def porta_livre() -> int:
    """Uma porta livre em ``127.0.0.1``, escolhida pelo sistema."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _ocultar_console() -> None:
    """Esconde a janela do console de onde o aplicativo foi aberto (o ``Iniciar Themis.bat``)."""
    if sys.platform == "win32":
        import ctypes

        console = ctypes.windll.kernel32.GetConsoleWindow()
        if console:
            ctypes.windll.user32.ShowWindow(console, 0)  # SW_HIDE


def _tamanho(webview) -> tuple[int, int]:
    """Tamanho inicial da janela, sem passar da tela principal."""
    try:
        tela = webview.screens[0]
        return min(LARGURA, tela.width - 40), min(ALTURA, tela.height - 80)
    except Exception:  # noqa: BLE001 - sem informação da tela, o tamanho padrão
        return LARGURA, ALTURA


def abrir(janela: bool = True, porta: int | None = None, porta_depuracao: int | None = None,
          ocultar_console: bool = False) -> int:
    """Sobe o servidor da interface e abre a janela (ou o navegador); termina quando a janela fecha.

    Args:
        janela: Usa a janela do WebView2 quando possível; ``False`` abre direto no navegador.
        porta: Porta do servidor; ``None`` escolhe uma livre.
        porta_depuracao: Abre a porta de depuração (CDP) do WebView2 nesta porta de ``127.0.0.1``, para
            automação (verificação do pacote portátil). Nunca é aberta por padrão.
        ocultar_console: Esconde o console depois que a janela abre (usado pelo ``Iniciar Themis.bat``).

    Returns:
        ``0`` ao fechar a janela (ou ao encerrar o servidor no modo navegador); ``1`` se o servidor não subir.
    """
    import webbrowser

    from . import web

    porta = porta or porta_livre()
    url = web.endereco_da_pagina("127.0.0.1", porta)
    servidor = web.preparar("127.0.0.1", porta)
    linha = threading.Thread(target=servidor.run, name="servidor-da-interface", daemon=True)
    linha.start()
    while not servidor.started:
        if not linha.is_alive():
            print(f"✗ o servidor da interface não iniciou na porta {porta}.", file=sys.stderr)
            return 1
        time.sleep(0.05)

    webview = _pywebview() if janela and webview2_instalado() else None
    try:
        if webview is None:
            motivo = ("o WebView2 do Windows não está instalado" if janela and sys.platform == "win32"
                      and not webview2_instalado() else "a janela própria não está disponível" if janela else "")
            print(f"Themis LGPD em {url}" + (f" ({motivo}: abrindo no navegador)" if motivo else "") + ".")
            print("Feche esta janela (ou tecle Ctrl+C) para encerrar.")
            webbrowser.open(url)
            while linha.is_alive():
                linha.join(0.5)
            return 0
        webview.settings["ALLOW_DOWNLOADS"] = True  # o arquivo anonimizado e os relatórios
        webview.settings["ALLOW_FILE_URLS"] = False  # a página vem do servidor local, nunca de file://
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True  # o link do código-fonte
        if porta_depuracao:
            webview.settings["REMOTE_DEBUGGING_PORT"] = porta_depuracao
        largura, altura = _tamanho(webview)
        # Fundo na cor papel da interface: a janela não pisca em branco enquanto a página carrega.
        webview.create_window(TITULO, url, width=largura, height=altura, min_size=(400, 600), text_select=True,
                              background_color="#F3F1EC")
        if ocultar_console:
            _ocultar_console()
        webview.start(private_mode=True)  # volta quando a janela é fechada
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        servidor.should_exit = True
        linha.join(timeout=10)
