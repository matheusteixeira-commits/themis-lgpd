"""Limites da API por cliente: resultados guardados e tarefas assíncronas."""

import importlib

from fastapi.testclient import TestClient


def _modulo(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, str(v))
    import themis_lgpd.api.app as modulo

    return importlib.reload(modulo)


def test_resultado_guardado_de_um_cliente_nao_e_expulso_por_outro(monkeypatch):
    modulo = _modulo(monkeypatch, THEMIS_LIMITE_REQ_MINUTO=1000, THEMIS_USAR_NER=0, THEMIS_MAX_RESULTADOS=2,
                     THEMIS_CONFIAR_PROXY="true")
    with TestClient(modulo.app, base_url="http://127.0.0.1") as cliente:
        b = cliente.post("/v1/anonimizar", json={"texto": "CPF 111.444.777-35", "guardar": True},
                         headers={"x-forwarded-for": "10.0.0.2"}).json()["id_resultado"]
        for _ in range(3):
            cliente.post("/v1/anonimizar", json={"texto": "CPF 111.444.777-35", "guardar": True},
                         headers={"x-forwarded-for": "10.0.0.1"})
        assert cliente.get(f"/v1/resultados/{b}", headers={"x-forwarded-for": "10.0.0.2"}).status_code == 200


def test_cada_cliente_usa_no_maximo_metade_das_tarefas(monkeypatch):
    modulo = _modulo(monkeypatch, THEMIS_LIMITE_REQ_MINUTO=1000, THEMIS_USAR_NER=0, THEMIS_MAX_TAREFAS=4,
                     THEMIS_CONFIAR_PROXY="true")
    arquivo = {"arquivo": ("a.txt", b"Texto.", "text/plain")}
    with TestClient(modulo.app, base_url="http://127.0.0.1") as cliente:
        a = [cliente.post("/v1/tarefas", files=arquivo, headers={"x-forwarded-for": "10.0.0.1"}).status_code
             for _ in range(3)]
        b = cliente.post("/v1/tarefas", files=arquivo, headers={"x-forwarded-for": "10.0.0.2"}).status_code
    assert a == [202, 202, 429] and b == 202


def test_usuario_sozinho_usa_o_limite_inteiro_de_resultados(monkeypatch):
    modulo = _modulo(monkeypatch, THEMIS_LIMITE_REQ_MINUTO=1000, THEMIS_USAR_NER=0, THEMIS_MAX_RESULTADOS=3)
    with TestClient(modulo.app, base_url="http://127.0.0.1") as cliente:
        for _ in range(3):
            cliente.post("/v1/anonimizar", json={"texto": "CPF 111.444.777-35", "guardar": True})
        assert len(modulo._RESULTADOS) == 3
