"""API do fluxo de arquivos da interface: resumo de um resultado guardado e envio de vários arquivos."""

import importlib
import io
import json
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from themis_lgpd.config import carregar

RAIZ = Path(__file__).resolve().parents[1]
PDF = (RAIZ / "exemplos" / "despacho_ficticio.pdf").read_bytes()
DOCX = (RAIZ / "exemplos" / "oficio_ficticio.docx").read_bytes()
CPF = "529.982.247-25"
TEXTO = f"Requerente Joao da Silva, CPF {CPF}, e-mail joao@exemplo.com, e de novo o CPF {CPF}."


def _modulo(monkeypatch, **env):
    env = {"THEMIS_LIMITE_REQ_MINUTO": 1000, "THEMIS_USAR_NER": 0, **env}
    for k, v in env.items():
        monkeypatch.setenv(k, str(v))
    import themis_lgpd.api.app as modulo

    return importlib.reload(modulo)


@pytest.fixture
def cliente(monkeypatch):
    with TestClient(_modulo(monkeypatch).app, base_url="http://127.0.0.1") as c:
        yield c


def _resumo(cliente, id_resultado: str, **kw) -> dict:
    r = cliente.get(f"/v1/resultados/{id_resultado}", **kw)
    assert r.status_code == 200, r.text
    return r.json()


def test_resumo_de_um_arquivo_traz_os_achados_para_a_revisao(cliente):
    r = cliente.post("/v1/arquivos/anonimizar", files={"arquivo": ("despacho.pdf", PDF)}, data={"guardar": "true"})
    resumo = _resumo(cliente, r.headers["x-themis-resultado"])
    assert resumo["nome"] == "despacho_anonimizado.pdf" and resumo["formato"] == "pdf"
    assert resumo["paginas"] == 1 and resumo["arquivos"] is None
    [(largura, altura)] = resumo["tamanhos"]  # A4 em pé, a 1,3 pixel por ponto
    assert 700 < largura < 850 and abs(altura / largura - 297 / 210) < 0.01
    assert resumo["tarjados"] == int(r.headers["x-themis-tarjados"])
    cpf = next(a for a in resumo["achados"] if a["tipo"] == "CPF")
    assert cpf == {"valor": CPF, "tipo": "CPF", "rotulo": "CPF", "acao": "tarjar", "base_legal": cpf["base_legal"],
                   "motivo": cpf["motivo"], "ocorrencias": 1}
    assert cpf["base_legal"].startswith("LGPD")


def test_resumo_agrupa_o_mesmo_trecho_e_conta_as_ocorrencias(cliente):
    id_texto = cliente.post("/v1/anonimizar", json={"texto": TEXTO, "guardar": True}).json()["id_resultado"]
    resumo = _resumo(cliente, id_texto)
    assert resumo["formato"] is None and resumo["paginas"] == 0 and resumo["tamanhos"] == []
    assert [(a["valor"], a["ocorrencias"]) for a in resumo["achados"] if a["tipo"] == "CPF"] == [(CPF, 2)]


def test_resumo_so_para_quem_criou_o_resultado(monkeypatch):
    modulo = _modulo(monkeypatch, THEMIS_CHAVES_API="chave-a,chave-b")
    with TestClient(modulo.app, base_url="http://127.0.0.1") as cliente:
        a, b = {"X-API-Key": "chave-a"}, {"X-API-Key": "chave-b"}
        id_a = cliente.post("/v1/anonimizar", json={"texto": TEXTO, "guardar": True}, headers=a).json()["id_resultado"]
        assert cliente.get(f"/v1/resultados/{id_a}", headers=b).status_code == 404
        assert _resumo(cliente, id_a, headers=a)["tarjados"] >= 2
        assert cliente.get("/v1/resultados/inexistente", headers=a).status_code == 404


def test_varios_arquivos_viram_um_zip_com_manifesto(cliente):
    arquivos = [("arquivos", ("despacho.pdf", PDF)), ("arquivos", ("despacho.pdf", PDF)),
                ("arquivos", ("oficio.docx", DOCX))]
    r = cliente.post("/v1/arquivos/lote", files=arquivos, data={"guardar": "true"})
    assert r.status_code == 200, r.text
    assert "documentos_anonimizados.zip" in r.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        manifesto = json.loads(z.read("manifesto_anonimizacao.json"))
        nomes = set(z.namelist())
    assert [a["arquivo"] for a in manifesto["arquivos"]] == ["despacho.pdf", "despacho (2).pdf", "oficio.docx"]
    assert {"despacho.pdf", "despacho (2).pdf", "oficio.docx"} <= nomes

    resumo = _resumo(cliente, r.headers["x-themis-resultado"])
    assert resumo["formato"] == "zip" and resumo["paginas"] == 0
    assert [(a["arquivo"], a["situacao"]) for a in resumo["arquivos"]] == [
        ("despacho.pdf", "anonimizado"), ("despacho (2).pdf", "anonimizado"), ("oficio.docx", "anonimizado")]
    assert resumo["tarjados"] == sum(a["tarjados"] for a in resumo["arquivos"]) == int(r.headers["x-themis-tarjados"])


def test_lote_respeita_as_opcoes(cliente):
    r = cliente.post("/v1/arquivos/lote", files=[("arquivos", ("despacho.pdf", PDF))],
                     data={"permitir": CPF, "guardar": "true"})
    resumo = _resumo(cliente, r.headers["x-themis-resultado"])
    assert CPF not in [a["valor"] for a in resumo["achados"]]
    assert cliente.post("/v1/arquivos/lote", files=[("arquivos", ("a.pdf", PDF))],
                        data={"perfil": "inexistente"}).status_code == 422


def test_lote_limita_o_numero_de_arquivos(monkeypatch):
    modulo = _modulo(monkeypatch, THEMIS_MAX_ARQUIVOS=2)
    with TestClient(modulo.app, base_url="http://127.0.0.1") as cliente:
        r = cliente.post("/v1/arquivos/lote", files=[("arquivos", (f"{i}.txt", b"texto")) for i in range(3)])
        assert r.status_code == 422 and r.json()["erro"] == "Envie no máximo 2 arquivos por vez (ou um ZIP)."


def test_lote_limita_o_tamanho_somado(monkeypatch):
    modulo = _modulo(monkeypatch, THEMIS_MAX_MB=1)
    with TestClient(modulo.app, base_url="http://127.0.0.1") as cliente:
        # Cada um cabe no limite; juntos, não (e ainda cabem na folga do envelope multipart).
        metade = b"x" * 540_000
        r = cliente.post("/v1/arquivos/lote", files=[("arquivos", ("a.txt", metade)), ("arquivos", ("b.txt", metade))])
        assert r.status_code == 413 and r.json()["erro"] == "Os arquivos somam mais de 1 MB."


def test_limite_de_arquivos_padrao(monkeypatch):
    assert carregar().max_arquivos == 50
    monkeypatch.setenv("THEMIS_DEMO", "1")
    assert carregar().max_arquivos == 10
