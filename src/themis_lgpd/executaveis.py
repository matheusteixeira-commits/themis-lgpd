"""Busca de programas externos (Tesseract, LibreOffice) no ``PATH``.

``shutil.which`` consulta a pasta atual no Windows antes do ``PATH``, mesmo com o ``PATH`` informado, e
aceita entradas relativas: um programa de mesmo nome deixado na pasta de trabalho, ou na pasta de um
lote de documentos, seria executado no lugar do instalado. Aqui só valem pastas absolutas do ``PATH``,
fora da pasta atual, e, no Windows, só arquivos ``.exe``.
"""

from __future__ import annotations

import os
import sys


def procurar(nome: str) -> str | None:
    """Caminho do programa ``nome`` (sem pasta) nas pastas absolutas do ``PATH``, ou ``None``."""
    if os.path.dirname(nome):
        return None
    windows = sys.platform == "win32"
    arquivo = nome if not windows or nome.lower().endswith(".exe") else nome + ".exe"
    atual = os.path.normcase(os.path.abspath(os.getcwd()))
    for pasta in os.environ.get("PATH", "").split(os.pathsep):
        pasta = pasta.strip().strip('"')
        if not pasta or not os.path.isabs(pasta) or os.path.normcase(os.path.abspath(pasta)) == atual:
            continue
        candidato = os.path.join(pasta, arquivo)
        if os.path.isfile(candidato) and os.access(candidato, os.X_OK):
            return candidato
    return None
