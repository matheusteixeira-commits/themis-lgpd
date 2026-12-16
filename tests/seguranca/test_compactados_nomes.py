"""Nomes de saída de arquivos compactados com muitas entradas."""

import io
import warnings
import zipfile
from email.message import EmailMessage

import pytest
from _limite import dentro_do_limite, executar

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


@pytest.mark.timeout(120)
def test_nomes_repetidos_no_zip_sao_resolvidos_em_tempo_linear():
    dados = _zip([("a.txt", b"")] * 10_000)
    m = executar("_alvos:arquivo", dados, "a.zip", segundos=5, mb=1500, preparo="_alvos:anonimizador")
    assert dentro_do_limite(m), m


@pytest.mark.timeout(120)
def test_caminhos_profundos_no_zip_tem_teto():
    entradas = [("/".join(f"{e:02d}{i:04d}" for i in range(5000)) + "/x.txt", b"") for e in range(20)]
    m = executar("_alvos:arquivo", _zip(entradas), "a.zip", segundos=30, mb=1500, preparo="_alvos:anonimizador")
    assert dentro_do_limite(m), m


def test_nomes_repetidos_mantem_a_numeracao(anon):
    import json

    from themis_lgpd.formatos import anonimizar_arquivo

    nomes = ["a.txt", "A.txt", "a (2).txt", "a.txt", "pasta/a.txt", "pasta/A.TXT", "a.txt", "b.dat", "b.dat"]
    entradas = [(n, b"Texto comum." if n.lower().endswith(".txt") else b"\x00\x01") for n in nomes]
    res = anonimizar_arquivo(_zip(entradas), "x.zip", anon)
    with zipfile.ZipFile(io.BytesIO(res.dados)) as z:
        gerados = [a["arquivo"] for a in json.loads(z.read("manifesto_anonimizacao.json"))["arquivos"]]
    assert gerados == ["a.txt", "A (2).txt", "a (2) (2).txt", "a (3).txt", "pasta/a.txt", "pasta/A (2).txt",
                       "a (4).txt", "b.dat", "b (2).dat"]
