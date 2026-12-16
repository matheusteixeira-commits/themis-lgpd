"""Testes da API HTTP: respostas, limites, autenticação e ausência de conteúdo em erros e logs."""

import importlib

import pytest
from fastapi.testclient import TestClient


def _cliente(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, str(v))
    import themis_lgpd.api.app as modulo

    modulo = importlib.reload(modulo)
    return TestClient(modulo.app, base_url="http://127.0.0.1")


@pytest.fixture
def cliente(monkeypatch):
    return _cliente(monkeypatch, THEMIS_LIMITE_REQ_MINUTO=1000)


def test_anonimizar_texto(cliente):
    r = cliente.post("/v1/anonimizar", json={"texto": "Maria Souza, CPF 529.982.247-25"})
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["texto_anonimizado"] == "[NOME], CPF [CPF]"
    assert "texto_original" not in corpo and all("valor" not in e for e in corpo["entidades"])
    assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"
    assert "NOTA DE TARJAMENTO" in corpo["nota_de_tarjamento"]


def test_validacao_nao_ecoa_conteudo(cliente):
    r = cliente.post("/v1/anonimizar", json={"texto": "CPF 529.982.247-25", "perfil": "nao-existe"})
    assert r.status_code == 422 and "529.982" not in r.text


def test_limite_de_tamanho(monkeypatch):
    c = _cliente(monkeypatch, THEMIS_MAX_CARACTERES=50, THEMIS_MAX_MB=1, THEMIS_LIMITE_REQ_MINUTO=1000)
    assert c.post("/v1/anonimizar", json={"texto": "a" * 51}).status_code == 422
    grande = c.post("/v1/arquivos/anonimizar", files={"arquivo": ("a.txt", b"x" * (2 * 1024 * 1024))})
    assert grande.status_code == 413


def test_limite_de_requisicoes(monkeypatch):
    c = _cliente(monkeypatch, THEMIS_LIMITE_REQ_MINUTO=2)
    codigos = [c.post("/v1/anonimizar", json={"texto": "oi"}).status_code for _ in range(3)]
    assert codigos[:2] == [200, 200] and codigos[2] == 429


def test_chave_de_api(monkeypatch):
    c = _cliente(monkeypatch, THEMIS_CHAVES_API="segredo-1,segredo-2", THEMIS_LIMITE_REQ_MINUTO=1000)
    assert c.post("/v1/anonimizar", json={"texto": "oi"}).status_code == 401
    assert c.post("/v1/anonimizar", json={"texto": "oi"}, headers={"X-API-Key": "segredo-2"}).status_code == 200


def test_modo_demo_desliga_docs(monkeypatch):
    c = _cliente(monkeypatch, THEMIS_DEMO="true")
    assert c.get("/docs").status_code == 404
    assert c.get("/saude").json()["demo"] is True
    assert c.get("/saude").json()["contato"] is None


def test_contato_do_responsavel_na_saude(monkeypatch):
    c = _cliente(monkeypatch, THEMIS_DEMO="true", THEMIS_CONTATO="  responsavel@example.org ")
    assert c.get("/saude").json()["contato"] == "responsavel@example.org"


def test_arquivo(cliente):
    r = cliente.post("/v1/arquivos/anonimizar", files={"arquivo": ("a.txt", b"Ana Lima, CPF 529.982.247-25")},
                     data={"perfil": "lai", "modo": "etiqueta"})
    assert r.status_code == 200 and r.content.decode() == "[NOME], CPF [CPF]"
    assert r.headers["x-themis-tarjados"] == "2"


def test_arquivo_invalido(cliente):
    r = cliente.post("/v1/arquivos/anonimizar", files={"arquivo": ("a.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")})
    assert r.status_code == 422


def test_erro_interno_nao_expoe_conteudo_na_resposta_nem_no_log(monkeypatch, caplog):
    from themis_lgpd.motor import Anonimizador

    # A troca do método vale só neste processo: a análise roda na thread, sem processo de trabalho.
    cliente = _cliente(monkeypatch, THEMIS_LIMITE_REQ_MINUTO=1000, THEMIS_ISOLAR=0)

    def falhar(self, texto):
        raise ValueError(f"falha ao processar {texto}")

    monkeypatch.setattr(Anonimizador, "anonimizar", falhar)
    with caplog.at_level("DEBUG"):
        r = cliente.post("/v1/anonimizar", json={"texto": "Maria Souza, CPF 529.982.247-25"})
    assert r.status_code == 500 and "Maria" not in r.text and "529" not in r.text
    assert "Maria" not in caplog.text and "529" not in caplog.text


def test_filtro_de_log_do_servidor_reduz_excecao_ao_tipo():
    import logging
    import sys

    from themis_lgpd.api.app import _SemConteudo

    try:
        raise ValueError("Maria Souza 529.982.247-25")
    except ValueError:
        registro = logging.LogRecord("uvicorn.error", logging.ERROR, __file__, 1, "Exception in ASGI application",
                                     None, sys.exc_info())
    assert _SemConteudo().filter(registro)
    texto = logging.Formatter().format(registro)
    assert "Maria" not in texto and "529" not in texto and "ValueError" in texto


def test_rota_de_arquivos_valida_perfil_e_usa_formato_unico_de_erro(cliente):
    r = cliente.post("/v1/arquivos/anonimizar", files={"arquivo": ("a.txt", b"CPF 529.982.247-25")},
                     data={"perfil": "nao-existe"})
    assert r.status_code == 422 and "erro" in r.json() and "529" not in r.text
    invalido = cliente.post("/v1/arquivos/anonimizar", files={"arquivo": ("a.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1")})
    assert invalido.status_code == 422 and "erro" in invalido.json()


def test_arquivo_enviado_nao_vai_para_o_disco(cliente, monkeypatch):
    """O Starlette gravaria em pasta temporária, sem tarja, todo arquivo acima de 1 MB."""
    import starlette.formparsers as formparsers

    gravados = []

    class Espiao(formparsers.SpooledTemporaryFile):
        def rollover(self):
            gravados.append(True)
            super().rollover()

    monkeypatch.setattr(formparsers, "SpooledTemporaryFile", Espiao)
    r = cliente.post("/v1/arquivos/anonimizar", files={"arquivo": ("a.bin", b"\x00" * (3 * 1024 * 1024))})
    assert r.status_code in (415, 422) and gravados == []


def test_arquivo_sem_content_length_recusado(cliente):
    corpo = (b"--limite\r\nContent-Disposition: form-data; name=\"arquivo\"; filename=\"a.txt\"\r\n\r\n"
             b"CPF 529.982.247-25\r\n--limite--\r\n")
    r = cliente.post("/v1/arquivos/anonimizar", content=iter([corpo]),  # iterador: envio em partes, sem tamanho
                     headers={"content-type": "multipart/form-data; boundary=limite"})
    assert r.status_code == 411 and "529" not in r.text


def test_host_fora_da_lista_e_recusado(monkeypatch):
    c = _cliente(monkeypatch, THEMIS_LIMITE_REQ_MINUTO=1000)
    for host in ("atacante.exemplo", "127.0.0.1.atacante.exemplo", "testserver"):
        r = c.get("/v1/perfis", headers={"Host": host})
        assert r.status_code == 400 and r.json() == {"erro": "Endereço não autorizado."}
    for host in ("127.0.0.1:8000", "localhost", "LOCALHOST:8501", "[::1]:8000"):
        assert c.get("/v1/perfis", headers={"Host": host}).status_code == 200
    c = _cliente(monkeypatch, THEMIS_HOSTS="themis.exemplo.gov.br")
    assert c.get("/v1/perfis", headers={"Host": "themis.exemplo.gov.br"}).status_code == 200
    assert c.get("/v1/perfis", headers={"Host": "127.0.0.1"}).status_code == 400
    c = _cliente(monkeypatch, THEMIS_HOSTS="*")
    assert c.get("/v1/perfis", headers={"Host": "qualquer.exemplo"}).status_code == 200


def test_origem_de_outro_site_e_recusada(cliente):
    corpo = {"texto": "CPF 529.982.247-25"}
    r = cliente.post("/v1/anonimizar", json=corpo, headers={"Origin": "https://atacante.exemplo"})
    assert r.status_code == 403 and "529" not in r.text
    assert cliente.post("/v1/anonimizar", json=corpo, headers={"Origin": "null"}).status_code == 403
    assert cliente.post("/v1/anonimizar", json=corpo, headers={"Origin": "http://127.0.0.1"}).status_code == 200
    assert cliente.post("/v1/anonimizar", json=corpo).status_code == 200  # CLI, curl: sem Origin
    assert cliente.get("/v1/perfis", headers={"Origin": "https://atacante.exemplo"}).status_code == 200


def test_origem_autorizada_por_cors(monkeypatch):
    c = _cliente(monkeypatch, THEMIS_CORS_ORIGENS="https://portal.exemplo.gov.br", THEMIS_LIMITE_REQ_MINUTO=1000)
    r = c.post("/v1/anonimizar", json={"texto": "CPF 529.982.247-25"},
               headers={"Origin": "https://portal.exemplo.gov.br"})
    assert r.status_code == 200


def test_token_de_sessao(monkeypatch):
    c = _cliente(monkeypatch, THEMIS_TOKEN_SESSAO="token-de-teste-ficticio", THEMIS_LIMITE_REQ_MINUTO=1000)
    assert c.get("/v1/perfis").status_code == 401
    assert c.get("/v1/perfis", headers={"X-Themis-Sessao": "outro"}).status_code == 401
    assert c.get("/v1/perfis", headers={"X-Themis-Sessao": "token-de-teste-ficticio"}).status_code == 200
    assert c.get("/saude").status_code == 200  # verificação de saúde sem token


def test_telemetria_do_fastapi_desligada(monkeypatch):
    """Desde o FastAPI 0.166 há telemetria OpenTelemetry embutida, ligada por padrão e configurável pelo
    ambiente; o Themis a desliga por inteiro, mesmo com FASTAPI_OTEL_AUTO_CONFIGURE=true."""
    c = _cliente(monkeypatch, FASTAPI_OTEL_AUTO_CONFIGURE="true")
    config = getattr(c.app, "_telemetry", None)
    if config is None:
        pytest.skip("FastAPI sem telemetria embutida (anterior à 0.166)")
    assert not any(config[k] for k in ("tracing", "metrics", "logs", "operation_spans", "auto_configure"))
    assert not c.app._native_telemetry.enabled()
