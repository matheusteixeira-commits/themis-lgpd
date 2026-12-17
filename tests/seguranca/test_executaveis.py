"""Programas externos são procurados só em pastas absolutas do PATH, fora da pasta atual."""

import os
import stat
import sys

import pytest

from themis_lgpd import executaveis
from themis_lgpd.formatos import conversao, ocr

NOME = "tesseract.exe" if sys.platform == "win32" else "tesseract"


def _programa(pasta, nome: str = NOME):
    pasta.mkdir(parents=True, exist_ok=True)
    caminho = pasta / nome
    caminho.write_text("#!/bin/sh\nexit 0\n")
    caminho.chmod(caminho.stat().st_mode | stat.S_IXUSR)
    return caminho


def test_pasta_atual_e_entradas_relativas_do_path_sao_ignoradas(tmp_path, monkeypatch):
    _programa(tmp_path)
    _programa(tmp_path / "bin")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", os.pathsep.join([".", "", "bin", str(tmp_path)]))
    assert executaveis.procurar("tesseract") is None


def test_pasta_absoluta_do_path_e_aceita(tmp_path, monkeypatch):
    instalado = _programa(tmp_path / "instalado")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", os.pathsep.join([".", str(tmp_path / "instalado")]))
    assert executaveis.procurar("tesseract") == str(instalado)


def test_nome_com_pasta_nao_e_procurado(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path))
    assert executaveis.procurar(os.path.join("sub", "tesseract")) is None


def test_variavel_de_ambiente_indica_o_tesseract(tmp_path, monkeypatch):
    indicado = _programa(tmp_path / "outro")
    monkeypatch.setenv("THEMIS_TESSERACT", str(indicado))
    monkeypatch.setenv("PATH", "")
    assert ocr.localizar_tesseract() == str(indicado)
    monkeypatch.setenv("THEMIS_TESSERACT", str(tmp_path / "inexistente"))
    assert ocr.localizar_tesseract() is None


def test_libreoffice_na_pasta_atual_nao_e_usado(tmp_path, monkeypatch):
    _programa(tmp_path, "soffice.exe" if sys.platform == "win32" else "soffice")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("THEMIS_SOFFICE", raising=False)
    monkeypatch.setenv("PATH", ".")
    monkeypatch.setattr(conversao, "_LOCAIS_PADRAO", ())
    assert conversao.localizar_soffice() is None


@pytest.mark.skipif(sys.platform != "win32", reason="regra própria do Windows")
def test_no_windows_so_executaveis_exe(tmp_path, monkeypatch):
    _programa(tmp_path / "instalado", "tesseract.bat")
    monkeypatch.setenv("PATH", str(tmp_path / "instalado"))
    assert executaveis.procurar("tesseract") is None
