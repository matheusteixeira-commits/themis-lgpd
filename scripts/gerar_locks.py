"""Gera os arquivos de dependências com hash a partir de requirements/producao.txt.

* ``requirements/producao.lock``: todas as dependências, para o pacote portátil do Windows;
* ``requirements/imagem.lock``: sem o RapidOCR e o ONNX Runtime, que a imagem Docker não usa.

Os dois são universais (valem para Linux, Windows e macOS, x86-64 e ARM) e são instalados com
``pip install --require-hashes --no-deps``: um pacote trocado no índice, ou uma dependência transitiva nova,
interrompe a instalação. Requer o ``uv``. Uso: ``python scripts/gerar_locks.py``; ``--conferir`` confere,
sem o ``uv``, se as versões de ``producao.txt`` estão nos dois arquivos (usado no CI).
"""

from __future__ import annotations

import argparse
import re
import subprocess  # noqa: S404 - executa o uv com argumentos fixos  # nosec B404
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
REQ = RAIZ / "requirements"
FORA_DA_IMAGEM = ("rapidocr==", "onnxruntime==")
FORA = ("rapidocr", "onnxruntime")


def _compilar(entrada: Path, origem: str) -> str:
    comando = ["uv", "pip", "compile", entrada.name, "--universal", "--python-version", "3.11", "--generate-hashes",
               "--no-header", "--quiet"]
    resultado = subprocess.run(comando, cwd=entrada.parent, capture_output=True, text=True,  # noqa: S603,S607  # nosec B603 B607
                               check=True)
    return f"# Gerado por scripts/gerar_locks.py a partir de {origem}; não edite à mão.\n" + resultado.stdout


def _fixados(texto: str) -> set[tuple[str, str]]:
    """Pares (pacote, versão) fixados com ``==``, com o nome normalizado."""
    pares = set()
    for linha in texto.splitlines():
        m = re.match(r"([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^]]*\])?==([^\s;\\]+)", linha)
        if m:
            pares.add((re.sub(r"[-_.]+", "-", m.group(1)).lower(), m.group(2)))
    return pares


def conferir() -> list[str]:
    """Versões de ``producao.txt`` ausentes ou diferentes nos arquivos com hash.

    A comparação é só das versões fixadas: gerar de novo os arquivos pode mudar dependências transitivas
    publicadas depois, o que não indica erro.
    """
    pedidas = _fixados((REQ / "producao.txt").read_text(encoding="utf-8"))
    problemas = []
    for nome in ("producao.lock", "imagem.lock"):
        lock = REQ / nome
        travadas = _fixados(lock.read_text(encoding="utf-8")) if lock.exists() else set()
        esperadas = pedidas if nome == "producao.lock" else {p for p in pedidas if not p[0].startswith(FORA)}
        problemas += [f"{nome}: {p}=={v}" for p, v in sorted(esperadas - travadas)]
    return problemas


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--conferir", action="store_true",
                        help="só confere se as versões de producao.txt estão nos arquivos com hash")
    args = parser.parse_args()
    if args.conferir:
        problemas = conferir()
        for problema in problemas:
            print(f"desatualizado: {problema}", file=sys.stderr)
        if problemas:
            print("rode python scripts/gerar_locks.py", file=sys.stderr)
        return 1 if problemas else 0
    with tempfile.TemporaryDirectory() as tmp:
        imagem_in = Path(tmp) / "imagem.txt"
        linhas = (REQ / "producao.txt").read_text(encoding="utf-8").splitlines(True)
        imagem_in.write_text("".join(linha for linha in linhas if not linha.startswith(FORA_DA_IMAGEM)), encoding="utf-8")
        (REQ / "producao.lock").write_text(_compilar(REQ / "producao.txt", "requirements/producao.txt"), encoding="utf-8")
        (REQ / "imagem.lock").write_text(_compilar(imagem_in, "requirements/producao.txt, sem rapidocr e onnxruntime"),
                                         encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
