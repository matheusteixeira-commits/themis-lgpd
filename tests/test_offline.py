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


def test_interface_nao_consulta_o_ip_da_maquina(sem_rede, monkeypatch):
    """O lançador da interface desativa as consultas do Streamlit a checkip.amazonaws.com e a 8.8.8.8."""
    net_util = pytest.importorskip("streamlit.net_util")
    from themis_lgpd.ui import iniciar

    monkeypatch.setattr(net_util, "get_external_ip", net_util.get_external_ip)  # restaurado ao fim do teste
    monkeypatch.setattr(net_util, "get_internal_ip", net_util.get_internal_ip)
    iniciar.desativar_consultas()
    assert net_util.get_external_ip() is None and net_util.get_internal_ip() is None
    assert sem_rede == []


def test_cli_inicia_a_interface_pelo_lancador(monkeypatch):
    import subprocess  # nosec B404

    from themis_lgpd import cli

    chamadas = []
    monkeypatch.setattr(subprocess, "call", lambda cmd: chamadas.append(cmd) or 0)
    assert cli.main(["interface"]) == 0
    cmd = chamadas[0]
    assert cmd[1:4] == ["-m", "themis_lgpd.ui.iniciar", "run"]
    assert cmd[cmd.index("--browser.gatherUsageStats") + 1] == "false"
