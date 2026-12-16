"""Limites da API: corpo sem tamanho declarado."""

import importlib

from fastapi.testclient import TestClient


def _modulo(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, str(v))
    import themis_lgpd.api.app as modulo

    return importlib.reload(modulo)


def test_corpo_json_sem_tamanho_declarado_tem_limite(monkeypatch):
    modulo = _modulo(monkeypatch, THEMIS_LIMITE_REQ_MINUTO=1000, THEMIS_USAR_NER=0, THEMIS_MAX_MB=1)

    def pedacos():
        yield b'{"texto": "'
        for _ in range(40):
            yield b"a" * (64 * 1024)
        yield b'"}'

    with TestClient(modulo.app, base_url="http://127.0.0.1") as cliente:
        r = cliente.post("/v1/anonimizar", content=pedacos(), headers={"content-type": "application/json"})
    assert r.status_code in (411, 413), r.status_code
