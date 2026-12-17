"""Conversão pelo LibreOffice: perfil temporário restritivo e encerramento de todo o grupo no tempo máximo."""

import os
import stat
import sys
import time
from pathlib import Path

import pytest

from themis_lgpd.formatos import ArquivoInvalido, conversao


def _soffice_falso(pasta: Path, corpo: str) -> Path:
    script = pasta / "soffice"
    script.write_text("#!/bin/sh\n" + corpo)
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return script


@pytest.mark.skipif(sys.platform == "win32", reason="grupo de processos POSIX")
@pytest.mark.timeout(60)
def test_tempo_maximo_encerra_os_processos_iniciados(tmp_path, monkeypatch):
    pid = tmp_path / "filho.pid"
    script = _soffice_falso(tmp_path, f"sleep 300 &\necho $! > {pid}\nsleep 300\n")
    monkeypatch.setenv("THEMIS_SOFFICE", str(script))
    monkeypatch.setattr(conversao, "TEMPO_MAXIMO_S", 1)
    monkeypatch.setattr(conversao, "_sem_rede", lambda: ())
    with pytest.raises(ArquivoInvalido):
        conversao.converter(b"{\\rtf1 x}", "rtf")
    filho = int(pid.read_text())
    for _ in range(50):
        try:
            os.kill(filho, 0)
        except ProcessLookupError:
            return
        time.sleep(0.1)
    pytest.fail("o processo iniciado pela conversão continuou vivo")


@pytest.mark.skipif(sys.platform == "win32", reason="script de shell")
def test_perfil_temporario_tem_a_configuracao_restritiva(tmp_path, monkeypatch):
    copia = tmp_path / "perfil.xcu"
    corpo = ('perfil=$(echo "$1" | sed "s|-env:UserInstallation=file://||")\n'
             f'cp "$perfil/user/registrymodifications.xcu" {copia}\n')
    monkeypatch.setenv("THEMIS_SOFFICE", str(_soffice_falso(tmp_path, corpo)))
    monkeypatch.setattr(conversao, "_sem_rede", lambda: ())
    with pytest.raises(ArquivoInvalido):
        conversao.converter(b"{\\rtf1 x}", "rtf")
    xcu = copia.read_text()
    for chave in ("MacroSecurityLevel", "DisableActiveContent", "BlockUntrustedRefererLinks",
                  "Office.Writer/Content/Update", "Office.Calc/Content/Update"):
        assert chave in xcu, chave
