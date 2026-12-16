"""Interface web do Themis LGPD (``themis interface``), servida pela própria API.

O frontend (React, em ``frontend/``) é compilado no CI para ``web/estatico``, que vai dentro do pacote
(roda, zip do Windows e imagem Docker). Na máquina do usuário não há Node nem CDN: a API entrega HTML,
CSS, JS e fontes do próprio pacote.

A interface só é montada quando :func:`montar` é chamada (``themis interface``); a API usada por
integrações (``themis api``) continua sem página nenhuma.

Token de sessão: :func:`servir` gera um token aleatório a cada início do serviço e o entrega à página
numa ``<meta name="themis-sessao">`` do ``index.html`` (servido com ``Cache-Control: no-store``, como
toda resposta da API). A página o envia no cabeçalho ``X-Themis-Sessao``, exigido em todas as rotas
``/v1`` (ver ``THEMIS_TOKEN_SESSAO``). Assim, outro programa ou outra página aberta no mesmo computador
não consegue usar a API da interface. O token não é gravado em arquivo nem em log.
"""

from __future__ import annotations

import html
import json
import os
import secrets
from functools import cache
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

#: Pasta com o build do frontend (``npm run build`` em ``frontend/``).
ESTATICO = Path(__file__).with_name("estatico")

#: Política de conteúdo da interface: só recursos do próprio servidor, nenhum domínio externo. As páginas
#: da pré-visualização vêm da API por ``fetch`` (que leva o token de sessão) e são desenhadas num
#: ``<canvas>``, o que dispensa ``img-src blob:``.
CSP_INTERFACE = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
                 "img-src 'self'; connect-src 'self'; form-action 'none'; base-uri 'none'; "
                 "frame-ancestors 'none'")

#: Marcas do ``index.html`` onde o servidor escreve o token de sessão e os dados iniciais.
_META_SESSAO = '<meta name="themis-sessao" content="" />'
_META_DADOS = '<meta name="themis-dados" content="" />'
#: Fontes usadas acima da dobra (todas as quatro: títulos, texto, itálico da capa e dados do
#: cabeçalho), pré-carregadas para chegarem junto com o script e não trocarem depois de desenhadas.
_FONTES_INICIAIS = ("BricolageGrotesque-", "SourceSerif4-", "GeistMono-")


def disponivel() -> bool:
    """Informa se o build do frontend está presente no pacote."""
    return (ESTATICO / "index.html").is_file()


@cache
def _pagina_base() -> str:
    pagina = (ESTATICO / "index.html").read_text(encoding="utf-8")
    if _META_SESSAO not in pagina or _META_DADOS not in pagina:
        raise RuntimeError("index.html da interface sem as marcas do token de sessão e dos dados iniciais.")
    fontes = sorted(f.name for f in (ESTATICO / "assets").glob("*.woff2")
                    if f.name.startswith(_FONTES_INICIAIS))
    previa = "".join(f'<link rel="preload" href="./assets/{html.escape(n)}" as="font" type="font/woff2" crossorigin />'
                     for n in fontes)
    return pagina.replace("</head>", previa + "</head>", 1)


def pagina(token: str, dados: dict | None = None) -> str:
    """``index.html`` da interface com o token de sessão e os dados iniciais.

    Os dados que não mudam durante a sessão (versão, demonstração, OCR, perfis e modos) vão na página,
    para que a primeira renderização já tenha o layout final, sem saltos quando eles chegariam da API.

    Args:
        token: Token de sessão (vazio quando a API não exige token).
        dados: Dados iniciais da interface, em JSON numa ``<meta>``; ``None`` deixa a página buscá-los.
    """
    texto = _pagina_base().replace(_META_SESSAO, f'<meta name="themis-sessao" content="{html.escape(token)}" />')
    if dados is not None:
        conteudo = html.escape(json.dumps(dados, ensure_ascii=False, separators=(",", ":")))
        texto = texto.replace(_META_DADOS, f'<meta name="themis-dados" content="{conteudo}" />')
    return texto


def dados_iniciais() -> dict:
    """Versão, demonstração, OCR, carga do modelo, perfis e modos (como em ``/saude`` e ``/v1/perfis``), a
    qualidade medida, mostrada no aviso de revisão humana, e os limites de texto e de arquivos."""
    from .. import qualidade
    from ..api import app as api
    from ..lote import EXTENSOES

    saude, cfg = api.saude(), api.CFG
    return {"saude": {"versao": saude["versao"], "demo": saude["demo"], "contato": saude["contato"],
                      "ocr": saude["ocr"], "modelo": saude["modelo"]},
            "catalogo": api.listar_perfis(), "qualidade": qualidade.resumo(),
            "limites": {"max_caracteres": cfg.max_caracteres, "max_mb": cfg.max_mb, "max_paginas": cfg.max_paginas,
                        "max_arquivos": cfg.max_arquivos, "extensoes": sorted(EXTENSOES)}}


def montar(app: FastAPI) -> None:
    """Monta a interface em ``/`` (página) e ``/assets`` (scripts, estilos e fontes com hash no nome).

    Raises:
        RuntimeError: se o build do frontend não estiver no pacote.
    """
    if not disponivel():
        raise RuntimeError("Interface não encontrada no pacote: rode `npm run build` em frontend/.")
    from ..api.app import CFG

    _pagina_base.cache_clear()
    app.state.interface_web = True
    app.mount("/assets", StaticFiles(directory=ESTATICO / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    def raiz() -> HTMLResponse:
        return HTMLResponse(pagina(CFG.token_sessao, dados_iniciais()))


#: Endereços em que o servidor só atende a própria máquina: só neles a página é aberta no navegador.
_LOCAIS = ("127.0.0.1", "localhost", "::1")


def endereco_da_pagina(endereco: str, porta: int) -> str:
    """URL da página da interface num endereço e numa porta."""
    return f"http://{f'[{endereco}]' if ':' in endereco else endereco}:{porta}/"


def preparar(endereco: str = "127.0.0.1", porta: int = 8501):
    """Gera o token de sessão, monta a página na API, começa a carregar o modelo e devolve o servidor
    (``uvicorn.Server``) pronto para ``run()``, sem log de acesso e sem cabeçalho de identificação.

    O token é gerado antes de a API ser importada, porque a configuração é lida na importação.
    """
    import uvicorn

    os.environ["THEMIS_TOKEN_SESSAO"] = secrets.token_urlsafe(32)
    from ..api import app as api

    montar(api.app)
    api.iniciar_carga_do_modelo()  # a página abre já; a primeira análise espera o modelo, se preciso
    return uvicorn.Server(uvicorn.Config(api.app, host=endereco, port=porta, access_log=False,
                                         server_header=False, proxy_headers=False))


def servir(endereco: str = "127.0.0.1", porta: int = 8501, abrir_navegador: bool = False) -> None:
    """Inicia a interface local (``themis interface``) e atende até o processo ser encerrado.

    Args:
        endereco: Endereço de escuta. Use ``0.0.0.0`` só num contêiner, atrás de um proxy com HTTPS.
        porta: Porta de escuta.
        abrir_navegador: Abre a página no navegador padrão assim que o servidor estiver no ar (só quando
            ``endereco`` é local).
    """
    import threading
    import time
    import webbrowser

    servidor = preparar(endereco, porta)
    if abrir_navegador and endereco in _LOCAIS:
        url = endereco_da_pagina(endereco, porta)

        def _abrir() -> None:
            # Espera o servidor aceitar conexões; se ele não subir (porta ocupada), o processo termina antes.
            while not servidor.started:
                time.sleep(0.1)
            webbrowser.open(url)

        threading.Thread(target=_abrir, name="abrir-navegador", daemon=True).start()
    servidor.run()
