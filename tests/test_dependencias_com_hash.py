"""Os arquivos de dependências com hash correspondem a requirements/producao.txt."""

import importlib.util
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def test_versoes_de_producao_estao_nos_arquivos_com_hash():
    spec = importlib.util.spec_from_file_location("gerar_locks", RAIZ / "scripts" / "gerar_locks.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    assert modulo.conferir() == []


def test_todas_as_dependencias_tem_hash():
    for nome in ("producao.lock", "imagem.lock"):
        linhas = (RAIZ / "requirements" / nome).read_text(encoding="utf-8").splitlines()
        pacotes = [k for k, linha in enumerate(linhas) if linha[:1].isalnum()]
        assert len(pacotes) > 50, nome
        for k in pacotes:
            assert "==" in linhas[k].split(";")[0] and linhas[k + 1].lstrip().startswith("--hash=sha256:"), linhas[k]
