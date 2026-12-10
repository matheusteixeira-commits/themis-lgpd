"""Verifica o pacote portátil para Windows já extraído: executa-o como um usuário o faria.

Usa apenas o próprio pacote — o ``themis.bat`` e o Python incorporável —, com o ``PATH`` reduzido às
pastas do Windows, para comprovar que nada depende de um Python instalado. Anonimiza os exemplos
fictícios (PDF e DOCX) e confere, com as bibliotecas do próprio pacote, que os dados pessoais não
estão nos arquivos gerados e que o manifesto foi gravado.

Depois abre a interface web (``themis interface``, sem navegador) e confere que ela vem inteira do pacote:
a página com o token de sessão, a CSP sem nenhum endereço externo, os scripts, estilos e fontes servidos
localmente e uma anonimização pela API da interface, que recusa pedidos sem o token.

Por fim abre o aplicativo (``themis app``, a janela do WebView2 que o ``Iniciar Themis.bat`` abre), com a
rede cortada para a janela (um proxy inexistente; só ``127.0.0.1`` responde), e o dirige pelo Playwright
conectado à porta de depuração do WebView2: anonimiza os exemplos pela própria interface (um arquivo e
os dois num ZIP), confere que não houve erro de console, violação da CSP nem pedido para fora, fecha a
janela como o botão X e exige que o processo termine. Requer o Playwright no Python que roda este script
(``pip install playwright``; o navegador dele não é usado).

Uso::

    python scripts/verificar_pacote_windows.py <pasta do pacote extraído>
"""

from __future__ import annotations

import json
import os
import re
import socket
import subprocess  # nosec B404 - executa o pacote em verificação
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

PROIBIDOS = ["529.982.247-25", "Maria Aparecida", "maria.souza@exemplo.com.br", "111.444.777-35", "João Pereira"]

CONFERIR = r"""
import sys, docx, pdfplumber
pdf, doc = sys.argv[1], sys.argv[2]
with pdfplumber.open(pdf) as p:
    texto = "\n".join(pg.extract_text() or "" for pg in p.pages)
texto += "\n" + "\n".join(par.text for par in docx.Document(doc).paragraphs)
sys.stdout.buffer.write(texto.encode("utf-8"))
"""


def _pedir(url: str, corpo: dict | None = None, token: str | None = None):
    """Resposta de um pedido local (GET, ou POST em JSON), com o token de sessão quando informado."""
    cabecalhos = {"Content-Type": "application/json"} if corpo is not None else {}
    if token:
        cabecalhos["X-Themis-Sessao"] = token
    dados = json.dumps(corpo).encode() if corpo is not None else None
    return urllib.request.urlopen(urllib.request.Request(url, dados, cabecalhos), timeout=120)  # noqa: S310  # nosec B310


def verificar_interface(pacote: Path, env: dict) -> bool:
    """Abre a interface com o Python do pacote e confere que ela é servida inteira a partir dele."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        porta = s.getsockname()[1]
    base = f"http://127.0.0.1:{porta}"
    proc = subprocess.Popen([str(pacote / "python" / "python.exe"), "-m", "themis_lgpd.cli", "interface",  # noqa: S603
                             "--sem-navegador", "--porta", str(porta)], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(240):
            try:
                with _pedir(f"{base}/saude") as r:
                    saude = json.load(r)
                break
            except (urllib.error.URLError, OSError):
                if proc.poll() is not None:
                    print("a interface terminou ao iniciar")
                    return False
                time.sleep(0.5)
        else:
            print("a interface não respondeu")
            return False
        with _pedir(f"{base}/") as r:
            csp, pagina = r.headers.get("Content-Security-Policy", ""), r.read().decode("utf-8")
        token = re.search(r'<meta name="themis-sessao" content="([^"]+)"', pagina)
        recursos = re.findall(r'(?:src|href)="([^"]+)"', pagina)
        externos = [u for u in recursos if not u.startswith(("./", "/"))]
        if not token or "http" in csp or not csp.startswith("default-src 'none'") or externos:
            print(f"página da interface incorreta: token={bool(token)} csp={csp!r} externos={externos}")
            return False
        for recurso in recursos:
            with _pedir(f"{base}/{recurso.removeprefix('./').lstrip('/')}") as r:
                r.read()
        try:
            _pedir(f"{base}/v1/anonimizar", {"texto": "CPF 529.982.247-25"})
            print("a API da interface aceitou um pedido sem o token de sessão")
            return False
        except urllib.error.HTTPError as erro:
            if erro.code != 401:
                raise
        with _pedir(f"{base}/v1/anonimizar", {"texto": "Requerente com CPF 529.982.247-25"}, token.group(1)) as r:
            resposta = json.load(r)
        if "[CPF]" not in resposta["texto_anonimizado"] or "529.982.247-25" in resposta["texto_anonimizado"]:
            print("a anonimização pela interface falhou")
            return False
        print(f"interface verificada: versão {saude['versao']}, {len(recursos)} recursos locais, CSP sem "
              "endereços externos, token de sessão exigido")
        return True
    finally:
        proc.terminate()
        proc.wait(timeout=30)


def _processos(pid: int) -> set[int]:
    """O processo ``pid`` e os descendentes dele (o ``python.exe`` de um venv abre o Python de verdade como filho)."""
    saida = subprocess.run(["powershell", "-NoProfile", "-Command",  # noqa: S603, S607
                            "Get-CimInstance Win32_Process | ForEach-Object { \"$($_.ProcessId) $($_.ParentProcessId)\" }"],
                           capture_output=True, text=True, check=True).stdout
    pais = {int(a): int(b) for a, b in (linha.split() for linha in saida.splitlines() if linha.strip())}
    grupo, mudou = {pid}, True
    while mudou:
        novos = {filho for filho, pai in pais.items() if pai in grupo} - grupo
        grupo |= novos
        mudou = bool(novos)
    return grupo


def _fechar_janela(pid: int, titulo: str) -> bool:
    """Envia WM_CLOSE, como o botão X, à janela visível de título ``titulo`` do processo ``pid`` ou de um
    descendente dele (outro programa aberto pode ter uma janela com o mesmo título)."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    nossos = _processos(pid)
    achadas = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _visitar(janela, _):
        dono = wintypes.DWORD()
        user32.GetWindowThreadProcessId(janela, ctypes.byref(dono))
        texto = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(janela, texto, 256)
        if dono.value in nossos and texto.value == titulo and user32.IsWindowVisible(janela):
            achadas.append(janela)
        return True

    user32.EnumWindows(_visitar, 0)
    for janela in achadas:
        user32.PostMessageW(janela, 0x0010, 0, 0)  # WM_CLOSE
    return bool(achadas)


def verificar_janela(python: Path, exemplos: Path, env: dict) -> bool:
    """Abre ``themis app`` com o Python indicado, dirige a janela pelo CDP e confere que fechá-la encerra tudo."""
    from playwright.sync_api import expect, sync_playwright

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        depuracao = s.getsockname()[1]
    # Rede cortada para a janela: tudo o que não é 127.0.0.1 vai para um proxy que não existe.
    env = {**env, "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS": "--proxy-server=http://127.0.0.1:9",
           "HTTP_PROXY": "http://127.0.0.1:9", "HTTPS_PROXY": "http://127.0.0.1:9", "NO_PROXY": "127.0.0.1"}
    proc = subprocess.Popen([str(python), "-m", "themis_lgpd.cli", "app", "--porta-depuracao", str(depuracao)],  # noqa: S603
                            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
    problemas: list[str] = []
    try:
        with sync_playwright() as pw:
            # A porta de depuração responde antes de a janela ter uma página: reconecta até ela existir.
            for _ in range(240):
                try:
                    navegador = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{depuracao}")
                except Exception:  # noqa: BLE001 - a janela ainda está abrindo
                    navegador = None
                paginas = [pg for c in navegador.contexts for pg in c.pages] if navegador else []
                if paginas:
                    break
                if navegador:
                    navegador.close()
                if proc.poll() is not None:
                    print("o aplicativo terminou ao abrir:", proc.stdout.read(), sep="\n")
                    return False
                time.sleep(0.5)
            else:
                print("a janela do aplicativo não abriu (porta de depuração do WebView2 sem página)")
                return False
            p = paginas[0]
            p.wait_for_url("http://127.0.0.1:*/", timeout=60_000)  # a janela abre antes de navegar até a página
            local = p.url.split("/")[2]
            p.on("console", lambda m: m.type == "error" and problemas.append(f"console: {m.text}"))
            p.on("request", lambda r: r.url.split("/")[2] == local or problemas.append(f"pedido externo: {r.url}"))
            p.on("pageerror", lambda e: problemas.append(f"erro: {e}"))
            p.reload()  # recarrega já observada: a CSP e os pedidos da carga também contam
            expect(p.get_by_role("heading", level=1)).to_have_text("Anonimização de documentos públicos")
            p.get_by_role("tab", name="Arquivos").click()
            campo = p.get_by_label("Escolher arquivos")
            campo.set_input_files(str(exemplos / "despacho_ficticio.pdf"))
            p.get_by_role("button", name="Anonimizar arquivo").click()
            numeros = p.locator("[role=tabpanel]:not([hidden]) .resultado-numeros")
            expect(numeros).to_contain_text("tarjados", timeout=300_000)
            tarjados = int(numeros.locator("b").first.inner_text())
            expect(p.get_by_role("img", name="Página 1 de 1 do arquivo anonimizado")).to_be_visible()
            campo.set_input_files([str(exemplos / "despacho_ficticio.pdf"), str(exemplos / "oficio_ficticio.docx")])
            p.get_by_role("button", name="Anonimizar 2 arquivos").click()
            linhas = p.locator(".tabela-lote tbody tr")
            expect(linhas).to_have_count(2, timeout=300_000)
            situacoes = [t.strip() for t in linhas.locator("td[data-rotulo='Situação']").all_inner_texts()]
            if tarjados < 1 or any(not s.endswith("anonimizado") for s in situacoes) or problemas:
                print(f"janela: tarjados={tarjados} situações={situacoes} problemas={problemas}")
                return False
            navegador.close()  # só a conexão de automação; a janela continua aberta
        if not _fechar_janela(proc.pid, "Themis LGPD"):
            print("janela do aplicativo não encontrada para fechar")
            return False
        try:
            codigo = proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            print("fechar a janela não encerrou o aplicativo")
            return False
        if codigo != 0:
            print(f"o aplicativo terminou com código {codigo}:", proc.stdout.read(), sep="\n")
            return False
        print(f"janela verificada: exemplos anonimizados pela interface ({tarjados} trechos no PDF, ZIP com "
              f"{len(situacoes)} arquivos), sem pedido para fora, e fechar a janela encerrou o aplicativo")
        return True
    finally:
        if proc.poll() is None:
            proc.kill()


def main() -> int:
    pacote = Path(sys.argv[1]).resolve()
    bat, python = pacote / "themis.bat", pacote / "python" / "python.exe"
    interface = pacote / "Iniciar Themis.bat"
    if not (interface.exists() and " app --ocultar-console " in interface.read_text(encoding="ascii")
            and "themis_lgpd.cli %*" in bat.read_text(encoding="ascii")):
        print("lançadores ausentes ou trocados (Iniciar Themis.bat e themis.bat)")
        return 1
    # Caminhos internos curtos: extraído em C:\Users\<nome>\Downloads\<pasta do zip>, o pacote precisa
    # caber no limite de 260 caracteres do Windows. O bytecode (__pycache__) gerado em execução fica de
    # fora: se não couber, o Python apenas deixa de gravá-lo.
    maior = max(len(str(f.relative_to(pacote.parent))) for f in pacote.rglob("*") if "__pycache__" not in f.parts)
    print(f"maior caminho interno: {maior} caracteres")
    if maior > 150:
        print("caminho interno longo demais para extração em pastas comuns")
        return 1
    raiz_windows = os.environ.get("SYSTEMROOT", r"C:\Windows")
    env = {**os.environ, "PATH": f"{raiz_windows}\\System32;{raiz_windows}"}
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)
    with tempfile.TemporaryDirectory() as tmp:
        saida, manifesto = Path(tmp) / "saida", Path(tmp) / "custodia.jsonl"
        versao = subprocess.run(["cmd", "/c", str(bat), "--versao"], env=env, capture_output=True, text=True,  # noqa: S603, S607
                                check=True)
        print(versao.stdout.strip())
        exemplos = pacote / "exemplos"
        r = subprocess.run(["cmd", "/c", str(bat), "anonimizar", str(exemplos / "despacho_ficticio.pdf"),  # noqa: S603, S607
                            str(exemplos / "oficio_ficticio.docx"), "-o", str(saida), "--manifesto", str(manifesto)],
                           env=env, capture_output=True, text=True, encoding="utf-8")
        print(r.stderr)
        if r.returncode != 0:
            print(f"falhou com código {r.returncode}")
            return 1
        pdf, doc = saida / "despacho_ficticio_anonimizado.pdf", saida / "oficio_ficticio_anonimizado.docx"
        texto = subprocess.run([str(python), "-c", CONFERIR, str(pdf), str(doc)], env=env, capture_output=True,  # noqa: S603
                               text=True, encoding="utf-8", check=True).stdout
        vazados = [p for p in PROIBIDOS if p in texto]
        linhas = [json.loads(linha) for linha in manifesto.read_text(encoding="utf-8").splitlines()]
        print(f"manifesto: {len(linhas)} arquivo(s), situações {sorted({x['situacao'] for x in linhas})}")
        if vazados or len(linhas) != 2 or any(x["situacao"] != "ok" for x in linhas) or "[CPF]" not in texto:
            print(f"falha: vazados={vazados}")
            return 1
    if not verificar_interface(pacote, env):
        return 1
    if not verificar_janela(python, pacote / "exemplos", env):
        return 1
    print("pacote portátil verificado: exemplos anonimizados sem vazamento, manifesto gravado, interface local "
          "e aplicativo de janela")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
