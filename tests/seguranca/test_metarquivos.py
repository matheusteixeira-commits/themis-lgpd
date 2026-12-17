"""Texto de metarquivos EMF/WMF: posição das tarjas e texto em glifos."""

import struct

from apoio.metarquivos import emf
from apoio.odf import pacote
from themis_lgpd.formatos import anonimizar_arquivo
from themis_lgpd.formatos import metarquivo as M

CPF = "111.444.777-35"


def _emf_utf16(texto: str) -> bytes:
    """EMF com a contagem de caracteres em unidades UTF-16, como gravam os programas."""
    dados = bytearray(emf([texto]))
    i = 0
    while i + 8 <= len(dados):
        tipo, tamanho = struct.unpack_from("<II", dados, i)
        if tipo == 84:
            struct.pack_into("<I", dados, i + 8 + 28 + 8, len(texto.encode("utf-16-le")) // 2)
        i += tamanho
    return bytes(dados)


def test_tarja_em_metarquivo_com_caracteres_fora_do_plano_basico():
    meta = M.ler(_emf_utf16("\U0001F600\U0001F600 CPF " + CPF))
    inicio = meta.texto.index(CPF)
    meta.mascarar(inicio, inicio + len(CPF))
    relido = M.ler(bytes(meta.dados)).texto
    assert not any(c.isdigit() for c in relido[inicio:inicio + len(CPF)]), relido


def _emf_com_opcoes(texto: str, opcoes: int) -> bytes:
    """EMF com um EMR_EXTTEXTOUTW cujo campo de opções é ``opcoes``."""
    dados = bytearray(emf([texto]))
    i = 0
    while i + 8 <= len(dados):
        tipo, tamanho = struct.unpack_from("<II", dados, i)
        if tipo == 84:
            struct.pack_into("<I", dados, i + 8 + 28 + 16, opcoes)  # cabeçalho do registro + EMRTEXT.fOptions
        i += tamanho
    return bytes(dados)


def test_texto_em_indices_de_glifo_e_marcado_ilegivel():
    meta = M.ler(_emf_com_opcoes("\x14\x15\x16\x17", 0x10))
    assert meta.ilegivel or not meta.trechos


def _emf_driver_string_sem_cmap() -> bytes:
    """EMF com um EmfPlusDrawDriverString de glifos (sem consulta ao CMAP)."""
    base = bytearray(emf([], emfplus="x"))
    glifos = 4
    corpo = struct.pack("<IIII", 0, 0, 0, glifos) + b"\x05\x00" * glifos + b"\x00" * (8 * glifos)
    corpo += b"\x00" * (-len(corpo) % 4)
    registro = struct.pack("<HHII", 0x4036, 0, 12 + len(corpo), len(corpo)) + corpo
    i = 0
    while i + 8 <= len(base):
        tipo, tamanho = struct.unpack_from("<II", base, i)
        if tipo == 70:
            comentario = struct.pack("<I", 4 + len(registro)) + b"EMF+" + registro
            comentario += b"\x00" * (-len(comentario) % 4)
            novo = struct.pack("<II", 70, 8 + len(comentario)) + comentario
            base[i:i + tamanho] = novo
            struct.pack_into("<I", base, 48, len(base))  # nBytes do cabeçalho
            break
        i += tamanho
    return bytes(base)


def test_premissa_driver_string_sem_cmap_e_ilegivel():
    assert M.ler(_emf_driver_string_sem_cmap()).ilegivel


def test_odf_avisa_sobre_metarquivo_ilegivel(anon):
    conteudo = ('<office:text><text:p>Relatório.</text:p><text:p><draw:frame><draw:image '
                'xlink:href="Pictures/grafico.emf"/></draw:frame></text:p></office:text>')
    dados = pacote("application/vnd.oasis.opendocument.text", conteudo,
                   extras={"Pictures/grafico.emf": _emf_driver_string_sem_cmap()})
    res = anonimizar_arquivo(dados, "a.odt", anon)
    assert any("glifo" in a for a in res.avisos), res.avisos
