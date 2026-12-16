"""Leitura das caixas de JPEG 2000."""

import struct

import pytest
from _limite import executar


def _terminou(m) -> bool:
    return m.estourou not in ("tempo", "memoria")


@pytest.mark.timeout(60)
def test_caixa_jp2_com_comprimento_estendido_zero_termina():
    dados = (b"\x00\x00\x00\x0cjP  \r\n\x87\n" + struct.pack(">I", 1) + b"jp2c" + struct.pack(">Q", 0)
             + b"\x00" * 16)
    m = executar("_alvos:chamar", "themis_lgpd.formatos.midia:limpar_jp2", dados,
                 segundos=10, mb=300, preparo="_alvos:anonimizador")
    assert _terminou(m), m
