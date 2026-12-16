"""Limites de pixels e de páginas das imagens."""

import io

import pytest
from _limite import dentro_do_limite, executar


def _terminou(m) -> bool:
    return m.estourou not in ("tempo", "memoria")


def _tiff(modo: str, lado: int, paginas: int, compressao: str) -> bytes:
    from PIL import Image

    img = Image.new(modo, (lado, lado), 1 if modo == "1" else 255)
    buf = io.BytesIO()
    img.save(buf, "TIFF", save_all=True, append_images=[img] * (paginas - 1), compression=compressao)
    return buf.getvalue()


@pytest.mark.timeout(120)
def test_paginas_de_tiff_tem_orcamento_de_pixels():
    dados = _tiff("1", 7700, 10, "group4")
    m = executar("_alvos:chamar", "themis_lgpd.formatos.imagem:_paginas_tiff", dados, 10,
                 segundos=60, mb=800, preparo="_alvos:anonimizador")
    assert dentro_do_limite(m), m


@pytest.mark.timeout(120)
def test_limpeza_de_tiff_incorporado_tem_orcamento_de_pixels():
    dados = _tiff("L", 7700, 20, "tiff_deflate")
    m = executar("_alvos:chamar", "themis_lgpd.formatos.midia:limpar_tiff", dados,
                 segundos=60, mb=800, preparo="_alvos:anonimizador")
    assert _terminou(m), m


@pytest.mark.timeout(120)
def test_limite_de_pixels_da_imagem_e_estrito():
    from PIL import Image

    buf = io.BytesIO()
    Image.new("1", (10000, 10000), 1).save(buf, "PNG")
    m = executar("_alvos:chamar", "themis_lgpd.formatos.imagem:abrir", buf.getvalue(),
                 segundos=60, mb=1500, preparo="_alvos:anonimizador")
    assert m.estourou and m.estourou.startswith("erro: ArquivoInvalido"), m
