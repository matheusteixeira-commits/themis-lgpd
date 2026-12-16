"""Limites da API: vagas de análise e fila de tarefas."""

import importlib
import time

import pytest
from fastapi.testclient import TestClient


def _modulo(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, str(v))
    import themis_lgpd.api.app as modulo

    return importlib.reload(modulo)


#: Texto comum e longo: a análise, linear, leva vários segundos.
TEXTO_LONGO = "Requerente com CPF 111.444.777-35, residente em Brasília, solicita cópia do processo. " * 3_500
LENTO = TEXTO_LONGO.encode()


@pytest.mark.timeout(180)
def test_tarefa_apagada_na_fila_nao_libera_vaga_extra(monkeypatch):
    modulo = _modulo(monkeypatch, THEMIS_LIMITE_REQ_MINUTO=1000, THEMIS_USAR_NER=0, THEMIS_MAX_TAREFAS=1,
                     THEMIS_CONCORRENCIA=1)
    picos = []
    with TestClient(modulo.app, base_url="http://127.0.0.1") as cliente:
        for _ in range(4):
            r = cliente.post("/v1/tarefas", files={"arquivo": ("a.txt", LENTO, "text/plain")})
            if r.status_code == 202:
                cliente.delete(f"/v1/tarefas/{r.json()['id']}")
            time.sleep(0.3)
            picos.append(len(modulo._EXECUCOES))
    assert max(picos) <= modulo.CFG.max_tarefas, picos


@pytest.mark.timeout(180)
def test_analise_que_excede_o_tempo_libera_a_vaga(monkeypatch):
    modulo = _modulo(monkeypatch, THEMIS_LIMITE_REQ_MINUTO=1000, THEMIS_USAR_NER=0, THEMIS_CONCORRENCIA=1,
                     THEMIS_TIMEOUT_S=1, THEMIS_MAX_CARACTERES=400_000)
    lenta = TEXTO_LONGO
    with TestClient(modulo.app, base_url="http://127.0.0.1") as cliente:
        cliente.post("/v1/anonimizar", json={"texto": "aquecimento"})
        primeira = cliente.post("/v1/anonimizar", json={"texto": lenta})
        assert primeira.status_code == 503
        inicio = time.perf_counter()
        segunda = cliente.post("/v1/anonimizar", json={"texto": "CPF 111.444.777-35"})
        duracao = time.perf_counter() - inicio
    assert segunda.status_code == 200 and duracao < 5, (segunda.status_code, round(duracao, 1))
