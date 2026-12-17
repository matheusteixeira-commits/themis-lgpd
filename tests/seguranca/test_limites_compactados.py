"""Profundidade e orçamento de arquivos compactados e mensagens aninhados."""

import io
import json
import warnings
import zipfile
from email.message import EmailMessage

import pytest
from _limite import executar

CPF = "111.444.777-35"


def _zip(entradas: list[tuple[str, bytes]]) -> bytes:
    buf = io.BytesIO()
    with warnings.catch_warnings(), zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        warnings.simplefilter("ignore")
        for nome, dados in entradas:
            z.writestr(nome, dados)
    return buf.getvalue()


def _eml(anexos: list[tuple[str, bytes]]) -> bytes:
    msg = EmailMessage()
    msg["Subject"] = "Encaminhamento"
    msg["From"] = "protocolo@orgao.gov.br"
    msg.set_content("Segue anexo.")
    for nome, dados in anexos:
        msg.add_attachment(dados, maintype="application", subtype="zip", filename=nome)
    return msg.as_bytes()


def _alternado(niveis: int) -> bytes:
    """ZIP com dois EML, cada um com dois ZIP, e assim por diante; folhas com um CPF."""
    atual = _zip([("doc.txt", f"Requerente CPF {CPF}".encode())])
    for i in range(niveis):
        if i % 2 == 0:
            atual = _eml([("a1.zip", atual), ("a2.zip", atual)])
        else:
            atual = _zip([("m1.eml", atual), ("m2.eml", atual)])
    return atual if niveis % 2 == 0 else _zip([("m.eml", atual)])


def tarjados_em_folhas(anon, dados: bytes) -> int:
    from themis_lgpd.formatos import anonimizar_arquivo

    res = anonimizar_arquivo(dados, "a.zip", anon)
    return sum(1 for r in res.resultados for e in r.tarjadas if e.valor == CPF)


@pytest.mark.timeout(300)
def test_profundidade_vale_para_zip_e_eml_alternados():
    from themis_lgpd.formatos.compactado import PROFUNDIDADE_MAXIMA

    m = executar("test_limites_compactados:tarjados_em_folhas", _alternado(7),
                 segundos=200, mb=1500, preparo="_alvos:anonimizador")
    assert m.estourou is None, m
    assert m.resultado <= 2 ** (PROFUNDIDADE_MAXIMA + 1), m


def _manifesto(dados: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        nome = next(n for n in z.namelist() if n.endswith(".json"))
        return z.read(nome).decode()


def test_orcamento_de_bytes_vale_para_o_envio_inteiro(anon):
    from themis_lgpd.formatos import Orcamento, anonimizar_arquivo

    interno = _zip([("doc.txt", f"Requerente CPF {CPF} ".encode() * 20_000)])  # cerca de 540 kB descompactados
    externo = _zip([(f"parte{i}.zip", interno) for i in range(3)])
    res = anonimizar_arquivo(externo, "a.zip", anon, orcamento=Orcamento(bytes_descompactados=1_300_000))
    manifesto = json.loads(_manifesto(res.dados))
    removidos = [a for a in manifesto["arquivos"] if a["situacao"] == "removido"]
    assert len(removidos) >= 1 and all("descompactado" in a["motivo"] for a in removidos), manifesto
