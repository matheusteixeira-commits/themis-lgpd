"""API para a nova interface: decisões da revisão, resultados guardados (relatórios e páginas em PNG) e
carga do modelo em segundo plano."""

import importlib
import io
import json
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

RAIZ = Path(__file__).resolve().parents[1]
CPF = "529.982.247-25"
TEXTO = (f"Requerente Joao da Silva, CPF {CPF}, telefone (61) 99999-1234, e-mail joao@exemplo.com, "
         "pede cópia do projeto Sigilo X.")
PNG = b"\x89PNG\r\n\x1a\n"


def _modulo(monkeypatch, **env):
    env = {"THEMIS_LIMITE_REQ_MINUTO": 1000, "THEMIS_USAR_NER": 0, **env}
    for k, v in env.items():
        monkeypatch.setenv(k, str(v))
    import themis_lgpd.api.app as modulo

    return importlib.reload(modulo)


def _cliente(modulo) -> TestClient:
    return TestClient(modulo.app, base_url="http://127.0.0.1")


@pytest.fixture
def api(monkeypatch):
    modulo = _modulo(monkeypatch)
    with _cliente(modulo) as cliente:
        yield modulo, cliente


def _como_na_interface(modulo, texto: str, marcar: dict, manuais: list[str]):
    """Etapas "revisar" e "gerar" de ``ui/app.py``, executadas direto sobre o motor."""
    sobrepor = modulo.PedidoTexto(texto=texto).sobrepor()
    entidades = modulo.trabalho.anonimizador(sobrepor).analisar(texto)
    for e in entidades:
        if e.acao != "manter":
            e.acao = "tarjar" if marcar.get((e.inicio, e.fim, e.tipo), e.acao == "tarjar") else "alertar"
    anon = modulo.trabalho.anonimizador({**sobrepor, "bloquear": sobrepor["bloquear"] + manuais})
    ents = entidades
    if manuais:
        decisoes = {(e.inicio, e.fim, e.tipo): e.acao for e in entidades}
        ents = anon.analisar(texto)
        for e in ents:
            e.acao = decisoes.get((e.inicio, e.fim, e.tipo), e.acao)
    return anon.anonimizar(texto, ents)


def _decisoes(entidades: list[dict], desmarcar: set[str]) -> list[dict]:
    return [{"inicio": e["inicio"], "fim": e["fim"], "tipo": e["tipo"],
             "acao": "alertar" if e["tipo"] in desmarcar else e["acao"]}
            for e in entidades if e["acao"] != "manter"]


@pytest.mark.parametrize("manuais", [[], ["Sigilo X"]])
def test_decisoes_reproduzem_a_interface(api, manuais):
    modulo, cliente = api
    entidades = cliente.post("/v1/analisar", json={"texto": TEXTO}).json()["entidades"]
    assert {"CPF", "TELEFONE"} <= {e["tipo"] for e in entidades}
    decisoes = _decisoes(entidades, {"CPF"})
    r = cliente.post("/v1/anonimizar", json={"texto": TEXTO, "decisoes": decisoes, "tarjar_tambem": manuais})
    assert r.status_code == 200
    corpo = r.json()
    marcar = {(d["inicio"], d["fim"], d["tipo"]): d["acao"] == "tarjar" for d in decisoes}
    esperado = _como_na_interface(modulo, TEXTO, marcar, manuais)
    assert corpo["texto_anonimizado"] == esperado.texto
    assert [(e["inicio"], e["fim"], e["tipo"], e["acao"]) for e in corpo["entidades"]] == \
        [(e.inicio, e.fim, e.tipo, e.acao) for e in esperado.entidades]
    assert CPF in corpo["texto_anonimizado"]  # desmarcado na revisão: fica no texto e vira alerta
    assert "99999-1234" not in corpo["texto_anonimizado"]
    assert ("Sigilo X" in corpo["texto_anonimizado"]) == (not manuais)
    assert corpo["estatisticas"]["alertas"] >= 1
    assert all("valor" not in e for e in corpo["entidades"])


def test_sem_decisoes_a_rota_continua_igual(api):
    _, cliente = api
    r = cliente.post("/v1/anonimizar", json={"texto": TEXTO}).json()
    assert CPF not in r["texto_anonimizado"] and "id_resultado" not in r


def test_decisao_invalida_e_recusada_sem_repetir_o_conteudo(api):
    _, cliente = api
    for corpo in ({"texto": TEXTO, "decisoes": [{"inicio": 0, "fim": 4, "tipo": "CPF", "acao": "apagar"}]},
                  {"texto": TEXTO, "decisoes": [{"inicio": -1, "fim": 4, "tipo": "CPF", "acao": "tarjar"}]},
                  {"texto": TEXTO, "tarjar_tambem": ["x" * 201]},
                  {"texto": TEXTO, "tarjar_tambem": ["Sigilo X"] * 201}):
        r = cliente.post("/v1/anonimizar", json=corpo)
        assert r.status_code == 422 and "erro" in r.json()
        assert CPF not in r.text and "Joao" not in r.text


def test_relatorios_do_texto_guardado(api):
    _, cliente = api
    r = cliente.post("/v1/anonimizar", json={"texto": TEXTO, "guardar": True}).json()
    rota = f"/v1/resultados/{r['id_resultado']}/relatorio"

    xlsx = cliente.post(rota, json={"formato": "xlsx"})
    assert xlsx.status_code == 200 and xlsx.content[:2] == b"PK"
    assert "texto_relatorio_tarjamento.xlsx" in xlsx.headers["content-disposition"]
    import openpyxl

    livro = openpyxl.load_workbook(io.BytesIO(xlsx.content))
    celulas = [str(c.value) for aba in livro for linha in aba.iter_rows() for c in linha if c.value is not None]
    assert celulas and not any(CPF in c for c in celulas)

    js = cliente.post(rota, json={"formato": "json"})
    assert js.status_code == 200 and js.headers["content-type"].startswith("application/json")
    assert json.loads(js.content)["resumo"]["tarjados"] == r["estatisticas"]["tarjadas"]
    assert CPF not in js.text

    nota = cliente.post(rota, json={"formato": "nota"})
    assert nota.status_code == 200 and nota.text.startswith("NOTA DE TARJAMENTO")
    assert "texto_nota_de_tarjamento.txt" in nota.headers["content-disposition"]
    assert CPF not in nota.text

    sem_confirmar = cliente.post(rota, json={"formato": "csv_interno"})
    assert sem_confirmar.status_code == 422 and CPF not in sem_confirmar.text
    interno = cliente.post(rota, json={"formato": "csv_interno", "confirmar_dados_pessoais": True})
    assert interno.status_code == 200 and CPF in interno.text
    assert "texto_auditoria_INTERNO.csv" in interno.headers["content-disposition"]
    assert interno.headers["cache-control"] == "no-store"

    assert cliente.post(rota, json={"formato": "pdf"}).status_code == 422


def test_relatorio_interno_nao_existe_na_demonstracao(monkeypatch):
    modulo = _modulo(monkeypatch, THEMIS_DEMO=1)
    with _cliente(modulo) as cliente:
        r = cliente.post("/v1/anonimizar", json={"texto": TEXTO, "guardar": True}).json()
        rota = f"/v1/resultados/{r['id_resultado']}/relatorio"
        interno = cliente.post(rota, json={"formato": "csv_interno", "confirmar_dados_pessoais": True})
        assert interno.status_code == 403 and CPF not in interno.text
        assert cliente.post(rota, json={"formato": "xlsx"}).status_code == 200


def test_resultado_so_para_quem_o_criou_expira_e_pode_ser_apagado(monkeypatch):
    modulo = _modulo(monkeypatch, THEMIS_CHAVES_API="chave-a,chave-b")
    a, b = {"X-API-Key": "chave-a"}, {"X-API-Key": "chave-b"}
    with _cliente(modulo) as cliente:
        id_a = cliente.post("/v1/anonimizar", json={"texto": TEXTO, "guardar": True}, headers=a).json()["id_resultado"]
        rota = f"/v1/resultados/{id_a}/relatorio"
        assert cliente.post(rota, json={"formato": "nota"}, headers=b).status_code == 404
        assert cliente.post(rota, json={"formato": "nota"}, headers=a).status_code == 200
        modulo._RESULTADOS[id_a].usado_em -= modulo.CFG.tarefa_ttl_s + 1
        assert cliente.post(rota, json={"formato": "nota"}, headers=a).status_code == 404
        assert id_a not in modulo._RESULTADOS

        id_a = cliente.post("/v1/anonimizar", json={"texto": TEXTO, "guardar": True}, headers=a).json()["id_resultado"]
        assert cliente.delete(f"/v1/resultados/{id_a}", headers=b).status_code == 404
        assert cliente.delete(f"/v1/resultados/{id_a}", headers=a).status_code == 204
        assert id_a not in modulo._RESULTADOS


def test_limite_de_resultados_apaga_o_usado_ha_mais_tempo(monkeypatch):
    modulo = _modulo(monkeypatch, THEMIS_MAX_RESULTADOS=2)
    with _cliente(modulo) as cliente:
        ids = [cliente.post("/v1/anonimizar", json={"texto": TEXTO, "guardar": True}).json()["id_resultado"]
               for _ in range(3)]
        assert list(modulo._RESULTADOS) == ids[1:]


def test_paginas_do_pdf_em_png(api):
    modulo, cliente = api
    pdf = (RAIZ / "exemplos" / "despacho_ficticio.pdf").read_bytes()
    r = cliente.post("/v1/arquivos/anonimizar", files={"arquivo": ("despacho.pdf", pdf, "application/pdf")},
                     data={"resposta": "json", "guardar": "true"})
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo["paginas"] >= 1
    rota = f"/v1/resultados/{corpo['id_resultado']}/paginas"
    pagina = cliente.get(f"{rota}/1")
    assert pagina.status_code == 200 and pagina.headers["content-type"] == "image/png"
    assert pagina.content[:8] == PNG
    with Image.open(io.BytesIO(pagina.content)) as img:
        assert 700 < img.width < 850  # A4 a 1,3 pixel por ponto
    assert cliente.get(f"{rota}/{corpo['paginas'] + 1}").status_code == 404
    assert cliente.get(f"{rota}/0").status_code == 422

    nota = cliente.post(f"/v1/resultados/{corpo['id_resultado']}/relatorio", json={"formato": "nota"})
    # Mesmo nome da interface: o do arquivo gerado, sem a extensão.
    assert f"{corpo['nome'].rsplit('.', 1)[0]}_nota_de_tarjamento.txt" in nota.headers["content-disposition"]

    cru = cliente.post("/v1/arquivos/anonimizar", files={"arquivo": ("despacho.pdf", pdf, "application/pdf")},
                       data={"guardar": "true"})
    assert cru.headers["x-themis-resultado"] in modulo._RESULTADOS
    assert int(cru.headers["x-themis-paginas"]) == corpo["paginas"]
    sem_guardar = cliente.post("/v1/arquivos/anonimizar",
                               files={"arquivo": ("despacho.pdf", pdf, "application/pdf")})
    assert "x-themis-resultado" not in sem_guardar.headers


def test_arquivo_sem_paginas_e_texto_nao_tem_previa(api):
    _, cliente = api
    docx = (RAIZ / "exemplos" / "oficio_ficticio.docx").read_bytes()
    corpo = cliente.post("/v1/arquivos/anonimizar", files={"arquivo": ("oficio.docx", docx)},
                         data={"resposta": "json", "guardar": "true"}).json()
    assert corpo["paginas"] == 0
    assert cliente.get(f"/v1/resultados/{corpo['id_resultado']}/paginas/1").status_code == 404
    id_texto = cliente.post("/v1/anonimizar", json={"texto": TEXTO, "guardar": True}).json()["id_resultado"]
    assert cliente.get(f"/v1/resultados/{id_texto}/paginas/1").status_code == 404


def test_previa_de_tiff_com_varias_paginas():
    from themis_lgpd.formatos import previa

    buf = io.BytesIO()
    quadros = [Image.new("RGB", (40, 30), cor) for cor in ("white", "black")]
    quadros[0].save(buf, "TIFF", save_all=True, append_images=quadros[1:])
    assert previa.paginas(buf.getvalue(), "tiff") == 2
    png = previa.pagina_png(buf.getvalue(), "tiff", 1)
    with Image.open(io.BytesIO(png)) as img:
        assert img.size == (40, 30) and img.getpixel((0, 0)) == (0, 0, 0)
    with pytest.raises(IndexError):
        previa.pagina_png(buf.getvalue(), "tiff", 2)
    assert previa.paginas(b"", "docx") == 0


def test_tamanhos_das_paginas_conferem_com_a_previa():
    """A interface reserva o espaço de cada página com estes tamanhos: devem ser os da imagem desenhada."""
    import pypdfium2 as pdfium

    from themis_lgpd.formatos import previa

    doc = pdfium.PdfDocument.new()
    doc.new_page(595, 842)  # A4 em pé
    doc.new_page(612, 792).set_rotation(90)  # carta, deitada pela rotação
    buf = io.BytesIO()
    doc.save(buf)
    doc.close()
    pdf = buf.getvalue()
    tamanhos = previa.tamanhos(pdf, "pdf")
    assert len(tamanhos) == previa.paginas(pdf, "pdf") == 2
    assert tamanhos[1][0] > tamanhos[1][1]  # deitada
    for i, (largura, altura) in enumerate(tamanhos):
        with Image.open(io.BytesIO(previa.pagina_png(pdf, "pdf", i))) as img:
            assert abs(img.width - largura) <= 1 and abs(img.height - altura) <= 1

    tiff = io.BytesIO()
    Image.new("RGB", (40, 30)).save(tiff, "TIFF", save_all=True, append_images=[Image.new("RGB", (20, 50))])
    assert previa.tamanhos(tiff.getvalue(), "tiff") == [(40, 30), (20, 50)]
    assert previa.tamanhos(b"", "docx") == []


# ------------------------------------------------------------------ carga do modelo
@pytest.fixture
def carga(monkeypatch):
    """Módulo da API com o estado da carga do modelo zerado e um anonimizador controlado pelo teste.

    Carga na thread do próprio servidor, sem processos de trabalho (``THEMIS_ISOLAR=0``): a troca do
    anonimizador vale só neste processo.
    """
    modulo = _modulo(monkeypatch, THEMIS_ISOLAR=0)
    trabalho = modulo.trabalho
    monkeypatch.setattr(trabalho, "_ESTADO_MODELO", "sob_demanda")
    liberar = threading.Event()

    class Lento:
        def __init__(self, **_):
            assert liberar.wait(10)

        def analisar(self, _texto):
            return []

    monkeypatch.setattr(trabalho, "Anonimizador", Lento)
    yield modulo, liberar
    liberar.set()
    trabalho._CARGA_LIVRE.set()


def test_carga_do_modelo_em_segundo_plano(carga):
    modulo, liberar = carga
    with _cliente(modulo) as cliente:
        assert cliente.get("/saude").json()["modelo"] == "sob_demanda"
        thread = modulo.iniciar_carga_do_modelo()
        assert thread is not None
        assert cliente.get("/saude").json()["modelo"] == "carregando"
        assert not modulo.trabalho._CARGA_LIVRE.is_set()  # análises esperam a carga
        assert modulo.iniciar_carga_do_modelo() is None  # nunca duas cargas ao mesmo tempo
        liberar.set()
        thread.join(10)
        assert cliente.get("/saude").json()["modelo"] == "pronto"
        assert modulo.trabalho._CARGA_LIVRE.is_set()
        assert modulo.iniciar_carga_do_modelo() is None


def test_falha_na_carga_nao_trava_as_analises(carga, monkeypatch, caplog):
    modulo, _ = carga

    class Quebrado:
        def __init__(self, **_):
            raise RuntimeError("Modelo ausente; trecho fictício que não pode ir ao log")

    monkeypatch.setattr(modulo.trabalho, "Anonimizador", Quebrado)
    thread = modulo.iniciar_carga_do_modelo()
    thread.join(10)
    assert modulo.trabalho.estado_modelo() == "falhou"
    assert modulo.trabalho._CARGA_LIVRE.is_set()
    assert "RuntimeError" in caplog.text and "fictício" not in caplog.text


def test_com_varios_processos_a_carga_fica_nos_processos(monkeypatch):
    modulo = _modulo(monkeypatch, THEMIS_PROCESSOS=2)
    assert modulo.iniciar_carga_do_modelo() is None
