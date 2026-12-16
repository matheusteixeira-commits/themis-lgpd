"""Garantia de funcionamento 100% offline: nenhuma conexão de rede durante carga e anonimização."""

import socket

import pytest


@pytest.fixture
def sem_rede(monkeypatch):
    tentativas = []

    def bloqueado(*args, **kwargs):
        tentativas.append(args)
        raise OSError("rede bloqueada pelo teste")

    monkeypatch.setattr(socket.socket, "connect", bloqueado)
    monkeypatch.setattr(socket.socket, "connect_ex", bloqueado)
    monkeypatch.setattr(socket, "create_connection", bloqueado)
    monkeypatch.setattr(socket, "getaddrinfo", bloqueado)
    return tentativas


def test_carga_e_anonimizacao_sem_rede(sem_rede):
    from themis_lgpd import Anonimizador
    from themis_lgpd.analisador import obter_analisador

    obter_analisador.cache_clear()  # recria o AnalyzerEngine (Presidio + spaCy) com a rede bloqueada
    r = Anonimizador().anonimizar(
        "Maria Souza, maria.souza@gmail.com, perfil https://instagram.com/maria.souza e site https://www.df.gov.br"
    )
    assert "maria.souza" not in r.texto and "Maria" not in r.texto
    assert sem_rede == []  # nenhuma tentativa de conexão (ex.: tldextract, download de modelo)


def test_ocr_sem_rede(sem_rede):
    """O RapidOCR usa os modelos incluídos no pacote; nenhum download é tentado."""
    pytest.importorskip("rapidocr")
    from PIL import Image, ImageDraw

    from themis_lgpd.formatos import ocr

    ocr._rapidocr.cache_clear()
    imagem = Image.new("RGB", (600, 80), "white")
    ImageDraw.Draw(imagem).text((10, 20), "CPF 529.982.247-25", fill="black", font_size=32)
    texto = " ".join(p.texto for p in ocr._via_rapidocr(imagem))
    assert "529" in texto
    assert sem_rede == []


def test_rapidocr_usa_os_modelos_do_pacote(sem_rede):
    """Cada modelo é indicado pelo caminho no pacote: o RapidOCR não tem o que baixar."""
    pytest.importorskip("rapidocr")
    from themis_lgpd.formatos import ocr

    ocr._rapidocr.cache_clear()
    try:
        motor = ocr._rapidocr()
        assert motor is not None
        for etapa, nome in ocr.MODELOS_RAPIDOCR.items():
            assert motor.cfg[etapa].model_path.endswith(nome)
    finally:
        ocr._rapidocr.cache_clear()
    assert sem_rede == []


def test_rapidocr_sem_modelo_fica_indisponivel_sem_baixar(sem_rede, monkeypatch):
    """Modelo ausente: OCR indisponível (falha fechada), nunca download de modelscope.cn."""
    pytest.importorskip("rapidocr")
    from themis_lgpd.formatos import ocr

    monkeypatch.setitem(ocr.MODELOS_RAPIDOCR, "Det", "modelo_inexistente.onnx")
    ocr._rapidocr.cache_clear()
    try:
        assert ocr._rapidocr() is None
    finally:
        ocr._rapidocr.cache_clear()
    assert sem_rede == []
