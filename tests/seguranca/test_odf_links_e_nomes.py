"""Referências a arquivos locais e nomes de imagens no ODF gerado."""

import io
import zipfile

from apoio.odf import _jpeg_com_exif, pacote
from themis_lgpd.formatos import anonimizar_arquivo

ODT = "application/vnd.oasis.opendocument.text"


def _entradas(dados: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        return {n: z.read(n) for n in z.namelist()}


def test_link_para_caminho_local_no_odf(anon):
    conteudo = ('<office:text><text:p>Ver <text:a xlink:href="file:///C:/Users/joana.prado/Documentos/laudo.pdf">'
                "anexo</text:a>.</text:p></office:text>")
    saida = b"\n".join(_entradas(anonimizar_arquivo(pacote(ODT, conteudo), "a.odt", anon).dados).values())
    assert b"joana.prado" not in saida


def test_nomes_das_partes_do_odf_sao_neutros(anon):
    conteudo = ('<office:text><text:p>Documento.</text:p><text:p><draw:frame><draw:image '
                'xlink:href="Pictures/RG_Joana_Prado.jpg"/></draw:frame></text:p></office:text>')
    dados = pacote(ODT, conteudo, extras={"Pictures/RG_Joana_Prado.jpg": _jpeg_com_exif("x")})
    saida = anonimizar_arquivo(dados, "a.odt", anon).dados
    nomes = list(_entradas(saida))
    assert not any("Joana" in n for n in nomes), nomes
    assert b"Joana" not in b"\n".join(_entradas(saida).values())
