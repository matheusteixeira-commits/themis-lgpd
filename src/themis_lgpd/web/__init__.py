"""Interface web do Themis LGPD servida pela própria API (sem Streamlit).

O frontend (React, em ``frontend/``) é compilado no CI para ``web/estatico``, que vai dentro do pacote.
Na máquina do usuário não há Node nem CDN: a API entrega HTML, CSS, JS e fontes do próprio pacote.

A interface só é montada quando :func:`montar` é chamada (``themis interface``); a API usada por
integrações (``themis api``) continua sem página nenhuma.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

#: Pasta com o build do frontend (``npm run build`` em ``frontend/``).
ESTATICO = Path(__file__).with_name("estatico")

#: Política de conteúdo da interface: só recursos do próprio servidor, nenhum domínio externo.
#: ``img-src blob:`` serve às pré-visualizações de página geradas no navegador a partir da API.
CSP_INTERFACE = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; "
                 "img-src 'self' data: blob:; connect-src 'self'; form-action 'none'; base-uri 'none'; "
                 "frame-ancestors 'none'")


def disponivel() -> bool:
    """Informa se o build do frontend está presente no pacote."""
    return (ESTATICO / "index.html").is_file()


def montar(app: FastAPI) -> None:
    """Monta a interface em ``/`` (página) e ``/assets`` (scripts, estilos e fontes com hash no nome).

    Raises:
        RuntimeError: se o build do frontend não estiver no pacote.
    """
    if not disponivel():
        raise RuntimeError("Interface não encontrada no pacote: rode `npm run build` em frontend/.")
    app.state.interface_web = True
    app.mount("/assets", StaticFiles(directory=ESTATICO / "assets"), name="assets")

    @app.get("/", include_in_schema=False)
    def pagina() -> Response:
        return FileResponse(ESTATICO / "index.html", media_type="text/html; charset=utf-8")
