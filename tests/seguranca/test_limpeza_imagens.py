"""A limpeza de imagens mantém só os blocos que descrevem a imagem."""

import io
import struct
import zlib

from themis_lgpd.formatos import midia


def _chunk(tipo: bytes, dados: bytes) -> bytes:
    return struct.pack(">I", len(dados)) + tipo + dados + struct.pack(">I", zlib.crc32(tipo + dados))


def _webp_com_bloco(nome: bytes, dados: bytes) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (60, 60), "white").save(buf, "WEBP")
    webp = buf.getvalue()
    extra = nome + struct.pack("<I", len(dados)) + dados + b"\x00" * (len(dados) % 2)
    corpo = webp[12:] + extra
    return b"RIFF" + struct.pack("<I", 4 + len(corpo)) + b"WEBP" + corpo


def test_limpeza_de_webp_remove_blocos_desconhecidos():
    assert b"Joana Prado" not in midia.limpar_imagem(_webp_com_bloco(b"ABCD", b"Joana Prado CPF 111.444.777-35"))


def _gif_com_texto_simples(texto: bytes) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("P", (20, 20)).save(buf, "GIF")
    gif = buf.getvalue()
    extensao = b"\x21\x01\x0c" + b"\x00" * 12 + bytes([len(texto)]) + texto + b"\x00"
    return gif[:-1] + extensao + gif[-1:]


def test_limpeza_de_gif_remove_extensao_de_texto():
    assert b"Joana Prado" not in midia.limpar_imagem(_gif_com_texto_simples(b"Joana Prado"))


def test_limpeza_de_bmp_remove_dados_apos_a_imagem():
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(buf, "BMP")
    assert b"Joana Prado" not in midia.limpar_imagem(buf.getvalue() + b"Joana Prado")
