"""O manifesto do ZIP gerado não guarda resumo do conteúdo nem partes dos nomes originais."""

import hashlib
import io
import json
import warnings
import zipfile

CPF = "111.444.777-35"


def _zip(entradas: list[tuple[str, bytes]]) -> bytes:
    buf = io.BytesIO()
    with warnings.catch_warnings(), zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        warnings.simplefilter("ignore")
        for nome, dados in entradas:
            z.writestr(nome, dados)
    return buf.getvalue()


def _manifesto(dados: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        nome = next(n for n in z.namelist() if n.endswith(".json"))
        return z.read(nome).decode()


def test_manifesto_nao_publica_resumo_do_conteudo_original(anon):
    from themis_lgpd.formatos import anonimizar_arquivo

    original = f"Requerente: CPF {CPF}".encode()
    res = anonimizar_arquivo(_zip([("requerimento.txt", original)]), "a.zip", anon)
    assert hashlib.sha256(original).hexdigest() not in _manifesto(res.dados)


def test_manifesto_nao_copia_o_fim_do_nome_de_entrada_removida(anon):
    from themis_lgpd.formatos import anonimizar_arquivo

    res = anonimizar_arquivo(_zip([("Requerimento.Maria Souza CPF 123", b"\x00\x01\x02 binario"),
                                   ("ok.txt", b"Texto comum.")]), "a.zip", anon)
    manifesto = json.loads(_manifesto(res.dados))
    assert "maria" not in json.dumps(manifesto, ensure_ascii=False).lower()
