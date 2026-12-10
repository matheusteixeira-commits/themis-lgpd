"""Verifica o pacote portátil para Windows já extraído: executa-o como um usuário o faria.

Usa apenas o próprio pacote — o ``themis.bat`` e o Python incorporável —, com o ``PATH`` reduzido às
pastas do Windows, para comprovar que nada depende de um Python instalado. Anonimiza os exemplos
fictícios (PDF e DOCX) e confere, com as bibliotecas do próprio pacote, que os dados pessoais não
estão nos arquivos gerados e que o manifesto foi gravado.

Depois abre a interface web como o ``Iniciar Themis.bat`` (sem abrir o navegador) e confere que ela vem
inteira do pacote: a página com o token de sessão, a CSP sem nenhum endereço externo, os scripts, estilos
e fontes servidos localmente e uma anonimização pela API da interface, que recusa pedidos sem o token.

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


def main() -> int:
    pacote = Path(sys.argv[1]).resolve()
    bat, python = pacote / "themis.bat", pacote / "python" / "python.exe"
    interface = pacote / "Iniciar Themis.bat"
    if not (interface.exists() and " interface " in interface.read_text(encoding="ascii")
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
    print("pacote portátil verificado: exemplos anonimizados sem vazamento, manifesto gravado, interface local")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
