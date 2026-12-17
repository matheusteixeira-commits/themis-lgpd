"""Distribuição: versão em fonte única, README publicável no PyPI e verificação de saúde do contêiner."""

import http.server
import importlib.metadata
import re
import threading
from pathlib import Path

import pytest

from themis_lgpd import __version__
from themis_lgpd.cli import main

RAIZ = Path(__file__).resolve().parents[1]


def test_versao_em_fonte_unica():
    assert importlib.metadata.version("themis-lgpd") == __version__
    assert 'dynamic = ["version"]' in (RAIZ / "pyproject.toml").read_text(encoding="utf-8")


def test_readme_sem_links_relativos():
    """A página do PyPI exibe o README fora do repositório: links relativos ficariam quebrados."""
    texto = (RAIZ / "README.md").read_text(encoding="utf-8")
    relativos = re.findall(r"\]\((?!https?://|#|mailto:)([^)\s]+)\)", texto)
    assert relativos == []


@pytest.fixture
def servidor_local():
    class Saudavel(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - interface do http.server
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *args):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), Saudavel)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}/saude"
    srv.shutdown()


def test_saude_responde(servidor_local):
    assert main(["saude", "--url", servidor_local]) == 0


def test_saude_sem_servico():
    assert main(["saude", "--url", "http://127.0.0.1:9/saude", "--tempo", "0.5"]) == 1


def test_saude_so_consulta_enderecos_locais():
    assert main(["saude", "--url", "http://exemplo.gov.br/saude"]) == 1


def test_imagem_docker_usa_a_verificacao_e_dispensa_o_rapidocr():
    dockerfile = (RAIZ / "Dockerfile").read_text(encoding="utf-8")
    assert 'CMD ["themis", "saude"]' in dockerfile
    assert "pip install --require-hashes --no-deps -r /tmp/imagem.lock" in dockerfile
    imagem = (RAIZ / "requirements" / "imagem.lock").read_text(encoding="utf-8")
    assert "\nrapidocr==" not in imagem and "\nonnxruntime==" not in imagem


def test_composicao_inclui_a_api():
    compose = (RAIZ / "deploy" / "docker-compose.yml").read_text(encoding="utf-8")
    assert re.search(r"\n  api:\n(?:    .*\n)*?    profiles: \[\"api\"\]", compose)
    assert '"api", "--endereco", "0.0.0.0"' in compose


# ------------------------------------------------------------------ interface no pacote
def test_roda_contem_a_interface(tmp_path):
    """A roda leva o build do frontend (``web/estatico``): é o que ``themis interface`` serve."""
    import subprocess
    import sys
    import zipfile

    from themis_lgpd import web

    if not web.disponivel():
        pytest.skip("build do frontend ausente (npm ci && npm run build em frontend/)")
    subprocess.run([sys.executable, "-m", "pip", "wheel", str(RAIZ), "--no-deps", "--no-build-isolation",
                    "--wheel-dir", str(tmp_path), "-q"], check=True)
    [roda] = tmp_path.glob("themis_lgpd-*.whl")
    with zipfile.ZipFile(roda) as z:
        nomes = set(z.namelist())
    assert "themis_lgpd/web/estatico/index.html" in nomes
    esperados = {f"themis_lgpd/web/estatico/{p.relative_to(web.ESTATICO).as_posix()}"
                 for p in web.ESTATICO.rglob("*") if p.is_file()}
    assert esperados <= nomes, sorted(esperados - nomes)  # scripts, estilos, fontes e licenças das fontes
    assert not any(n.startswith("themis_lgpd/ui/") for n in nomes)  # o Streamlit saiu


def test_interface_sem_build_avisa_e_nao_sobe(monkeypatch, capsys):
    from themis_lgpd import web

    monkeypatch.setattr(web, "disponivel", lambda: False)
    monkeypatch.setattr(web, "servir", lambda *a, **k: pytest.fail("não deveria subir o servidor"))
    assert main(["interface"]) == 1
    assert "npm ci && npm run build" in capsys.readouterr().err


def test_interface_abre_o_navegador_so_no_endereco_local(monkeypatch):
    from themis_lgpd import web

    chamadas = []
    monkeypatch.setattr(web, "disponivel", lambda: True)
    monkeypatch.setattr(web, "servir", lambda endereco, porta, abrir_navegador: chamadas.append(
        (endereco, porta, abrir_navegador)))
    assert main(["interface"]) == 0
    assert main(["interface", "--porta", "8600", "--sem-navegador"]) == 0
    assert chamadas == [("127.0.0.1", 8501, True), ("127.0.0.1", 8600, False)]


def test_imagem_e_saude_usam_a_nova_interface():
    dockerfile = (RAIZ / "Dockerfile").read_text(encoding="utf-8")
    assert "test -f src/themis_lgpd/web/estatico/index.html" in dockerfile  # sem build, a imagem não sai
    assert "STREAMLIT" not in dockerfile.upper()
    from themis_lgpd.cli import URLS_SAUDE

    assert "http://127.0.0.1:8501/saude" in URLS_SAUDE


def test_demonstracao_atras_do_proxy_serve_a_nova_interface():
    from themis_lgpd.web import CSP_INTERFACE

    caddy = (RAIZ / "deploy" / "Caddyfile").read_text(encoding="utf-8")
    assert f'Content-Security-Policy "{CSP_INTERFACE}"' in caddy  # a mesma política, sem relaxar nada
    compose = (RAIZ / "deploy" / "docker-compose.yml").read_text(encoding="utf-8")
    interface = compose.split("\n  api:\n")[0]
    assert 'THEMIS_HOSTS: "127.0.0.1,localhost,::1,${DOMINIO}"' in interface  # o domínio do Caddy é aceito
    assert 'THEMIS_CONFIAR_PROXY: "true"' in interface  # limite de pedidos por pessoa, não pelo IP do Caddy
