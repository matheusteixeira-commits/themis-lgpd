"""API HTTP do Themis LGPD.

Proteções aplicadas por padrão:

* limite de tamanho do corpo (HTTP 413), de requisições por cliente (HTTP 429), de análises
  simultâneas e de tempo de processamento (HTTP 503);
* chave de API opcional (cabeçalho ``X-API-Key``), comparada em tempo constante;
* CORS fechado, a menos que origens sejam configuradas, e sem credenciais;
* proteção contra páginas da web abertas no mesmo computador: o cabeçalho ``Host`` precisa ser um nome
  autorizado (``THEMIS_HOSTS``; por padrão, só o próprio computador), o que impede o *DNS rebinding*;
  requisições que alteram estado com ``Origin`` de outro site são recusadas (HTTP 403); e, com
  ``THEMIS_TOKEN_SESSAO``, toda rota ``/v1`` exige o token no cabeçalho ``X-Themis-Sessao``;
* respostas com ``Cache-Control: no-store`` e cabeçalhos de segurança;
* nenhum conteúdo enviado é devolvido em mensagens de erro nem registrado em log — inclusive pelo
  servidor ASGI, cujos registros de exceção são reduzidos ao tipo do erro (ver :class:`_SemConteudo`);
* nenhum dado é gravado em disco: textos e arquivos existem apenas em memória durante a requisição;
  o resultado de uma tarefa assíncrona fica em memória até o download ou até expirar
  (``THEMIS_TAREFA_TTL_S``) e só pode ser obtido com a mesma chave de API que criou a tarefa. O mesmo
  vale para um resultado guardado para a revisão na interface (``guardar``), que serve à
  pré-visualização de páginas e aos relatórios e expira após o mesmo prazo sem uso.

A configuração é lida de variáveis de ambiente (ver :mod:`themis_lgpd.config`); a configuração do
órgão (perfis, listas, reconhecedores próprios), de ``THEMIS_CONFIG`` (ver
:mod:`themis_lgpd.configuracao`). Com ``THEMIS_PROCESSOS`` maior que 1, as análises são distribuídas
entre processos de trabalho (ver :mod:`themis_lgpd.api.trabalho`).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import io
import json
import logging
import multiprocessing
import secrets
import threading
import time
import zipfile
from collections import Counter, defaultdict, deque
from concurrent.futures import Future, ProcessPoolExecutor
from dataclasses import dataclass, field
from functools import partial
from typing import Literal
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, Form, HTTPException, Path, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field, ValidationError, field_validator
from starlette.concurrency import run_in_threadpool
from starlette.formparsers import MultiPartParser

from .. import __version__, isolamento, relatorio
from ..catalogo import CATEGORIAS, TIPOS
from ..config import carregar
from ..formatos import ArquivoInvalido, FalhaOCR, ResultadoArquivo, VazamentoDetectado, previa
from ..formatos.compactado import MANIFESTO
from ..formatos.regioes import interpretar
from ..motor import Resultado
from ..operadores import MODOS
from ..perfis import PERFIS
from . import trabalho

log = logging.getLogger("themis.api")
CFG = carregar()
#: Tamanho máximo de uma requisição: o arquivo mais a folga do envelope multipart.
LIMITE_REQUISICAO = CFG.max_mb * 1024 * 1024 + 64 * 1024
#: Arquivo enviado fica em memória até o limite aceito. O padrão do Starlette grava em disco, numa pasta
#: temporária e sem tarja, todo arquivo acima de 1 MB. Requisições maiores são recusadas antes da leitura
#: (ver :func:`protecoes`).
MultiPartParser.spool_max_size = LIMITE_REQUISICAO
#: Configuração do órgão; um erro nela impede o início do serviço (falhar fechado).
trabalho.orgao.cache_clear()  # releitura a cada carga do módulo; os processos de trabalho leem a sua
ORGAO = trabalho.orgao()


class _SemConteudo(logging.Filter):
    """Reduz registros de exceção ao tipo do erro.

    O Starlette relança toda exceção não tratada depois de responder, para que o servidor a registre;
    o uvicorn registra então a mensagem e o rastreamento completos. Mensagens de exceção de
    bibliotecas de terceiros podem citar trechos do documento processado, por isso só o tipo é mantido.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if record.exc_info:
            tipo = record.exc_info[0].__name__ if record.exc_info[0] else "desconhecido"
            record.msg, record.args = "Erro interno (%s)", (tipo,)
            record.exc_info, record.exc_text, record.stack_info = None, None, None
        return True


for _nome in ("uvicorn.error", "uvicorn", "gunicorn.error"):
    logging.getLogger(_nome).addFilter(_SemConteudo())

app = FastAPI(
    title="Themis LGPD",
    version=__version__,
    description="Anonimização de documentos públicos brasileiros (LGPD/LAI). Nada é gravado em disco.",
    docs_url="/docs" if CFG.docs else None,
    redoc_url=None,
    openapi_url="/openapi.json" if CFG.docs else None,
    # Desde o FastAPI 0.166, a telemetria OpenTelemetry vem embutida e entra em ação se a máquina tiver um
    # provedor configurado ou FASTAPI_OTEL_AUTO_CONFIGURE=true; os logs dela guardam mensagens de exceção
    # e podem levar o corpo do pedido. O Themis não envia nada para fora: tudo desligado. Em versões
    # anteriores, o argumento vai para ``app.extra`` e não tem efeito.
    telemetry={"tracing": False, "metrics": False, "logs": False, "operation_spans": False,
               "auto_configure": False},
)
if CFG.cors_origens:
    app.add_middleware(CORSMiddleware, allow_origins=list(CFG.cors_origens), allow_credentials=False,
                       allow_methods=["GET", "POST", "DELETE"], allow_headers=["Content-Type", "X-API-Key", "X-Themis-Sessao"])

class _LimiteDeCorpo:
    """Limita os bytes efetivamente recebidos no corpo da requisição.

    A verificação de :func:`protecoes` usa o cabeçalho ``Content-Length``; um corpo enviado em partes
    (``Transfer-Encoding: chunked``) não o tem. Aqui, cada parte recebida é contada, e a leitura é
    interrompida com 413 ao passar de :data:`LIMITE_REQUISICAO`, antes de o corpo inteiro ir para a
    memória.
    """

    def __init__(self, app_asgi):
        self.app = app_asgi

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        recebidos = 0

        async def receber():
            nonlocal recebidos
            mensagem = await receive()
            if mensagem["type"] == "http.request":
                recebidos += len(mensagem.get("body", b""))
                if recebidos > LIMITE_REQUISICAO:
                    raise HTTPException(status_code=413, detail=f"Requisição maior que {CFG.max_mb} MB.")
            return mensagem

        return await self.app(scope, receber, send)


app.add_middleware(_LimiteDeCorpo)

_SEMAFORO = asyncio.Semaphore(max(1, CFG.concorrencia, CFG.processos))
_JANELAS: dict[str, deque] = defaultdict(deque)
_TRAVA_JANELAS = threading.Lock()
#: Limite de clientes acompanhados pelo controle de taxa; ao ser atingido, o registro é reiniciado,
#: o que mantém a memória limitada mesmo sob varredura de endereços.
_MAXIMO_CLIENTES = 50_000
#: Tempo máximo de espera por uma vaga de processamento antes de responder 503.
_ESPERA_VAGA_S = 15
_POOL: ProcessPoolExecutor | None = None


def _supervisor() -> isolamento.Supervisor | None:
    """Processos de trabalho isolados (``THEMIS_ISOLAR``, padrão): um por vaga de análise.

    Cada processo carrega o próprio modelo ao iniciar e é encerrado à força quando uma análise passa do
    tempo ou da memória (ver :mod:`themis_lgpd.isolamento`). O supervisor é compartilhado enquanto a
    configuração não mudar.
    """
    if not CFG.isolar:
        return None
    return isolamento.compartilhado(
        "api", max(1, CFG.concorrencia, CFG.processos),
        preparo=("themis_lgpd.api.trabalho:preparar_processo",
                 ({"usar_ner": CFG.usar_ner, "modelo_spacy": CFG.modelo_spacy},)),
        memoria_padrao_mb=CFG.memoria_mb)


def _pool() -> ProcessPoolExecutor | None:
    """Processos de análise sem isolamento, criados no primeiro uso (``THEMIS_PROCESSOS`` > 1 e
    ``THEMIS_ISOLAR`` desligado).

    Iniciados por "spawn" em todas as plataformas: o servidor já tem threads em execução, que um
    "fork" copiaria em estado inconsistente.
    """
    global _POOL
    if CFG.processos > 1 and not CFG.isolar and _POOL is None:
        _POOL = ProcessPoolExecutor(max_workers=CFG.processos, mp_context=multiprocessing.get_context("spawn"))
    return _POOL


# ------------------------------------------------------------------ proteções
def _cliente(request: Request) -> str:
    """Identificação do cliente para o controle de taxa.

    ``X-Forwarded-For`` só é considerado com ``THEMIS_CONFIAR_PROXY``; sem um proxy confiável, o
    cabeçalho seria livremente forjado para contornar o limite.
    """
    if CFG.confiar_proxy:
        encaminhado = request.headers.get("x-forwarded-for", "")
        if encaminhado:
            return encaminhado.split(",")[0].strip()
    return request.client.host if request.client else "?"


def _nome_do_host(valor: str) -> str:
    """Nome de um valor ``host[:porta]`` (inclusive ``[::1]:8000``), em minúsculas."""
    valor = valor.strip().lower()
    if valor.startswith("["):
        return valor[1:].split("]", 1)[0]
    return valor.rsplit(":", 1)[0] if valor.count(":") == 1 else valor


def _origem_recusada(request: Request) -> bool:
    """Requisição que altera estado vinda de outro site.

    O navegador envia ``Origin`` nas requisições ``POST`` e ``DELETE``. Sem ``Origin`` a requisição não
    vem de uma página (CLI, ``curl``, sistemas do órgão) e é aceita. Com ``Origin``, ela só é aceita
    se for a própria API (mesmo endereço do cabeçalho ``Host``) ou uma origem de ``THEMIS_CORS_ORIGENS``.
    """
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return False
    origem = request.headers.get("origin")
    if origem is None:
        return False
    if origem in CFG.cors_origens:
        return False
    esquema, _, endereco = origem.partition("://")
    return not (esquema in {"http", "https"} and endereco.lower() == request.headers.get("host", "").lower())


@app.middleware("http")
async def protecoes(request: Request, call_next):
    """Host, origem e token de sessão; limites de tamanho e de taxa; cabeçalhos de segurança.

    Envio de arquivo (multipart) sem ``Content-Length`` é recusado: sem o tamanho declarado, um
    arquivo acima do limite só seria rejeitado depois de recebido, e o excedente iria para o disco.
    """
    if "*" not in CFG.hosts and _nome_do_host(request.headers.get("host", "")) not in CFG.hosts:
        return JSONResponse({"erro": "Endereço não autorizado."}, status_code=400)
    if _origem_recusada(request):
        return JSONResponse({"erro": "Origem não autorizada."}, status_code=403)
    if CFG.token_sessao and request.url.path.startswith("/v1") and request.method != "OPTIONS":
        enviado = request.headers.get("x-themis-sessao", "")
        if not hmac.compare_digest(enviado.encode(), CFG.token_sessao.encode()):
            return JSONResponse({"erro": "Sessão inválida."}, status_code=401)
    tamanho = request.headers.get("content-length")
    if tamanho and tamanho.isdigit() and int(tamanho) > LIMITE_REQUISICAO:
        return JSONResponse({"erro": f"Requisição maior que {CFG.max_mb} MB."}, status_code=413)
    if (request.method == "POST" and not (tamanho and tamanho.isdigit())
            and request.headers.get("content-type", "").lower().startswith("multipart/")):
        return JSONResponse({"erro": "Envie o arquivo com o cabeçalho Content-Length."}, status_code=411)
    if request.method == "POST":
        agora, cliente = time.monotonic(), _cliente(request)
        with _TRAVA_JANELAS:
            janela = _JANELAS[cliente]
            while janela and agora - janela[0] > 60:
                janela.popleft()
            if len(janela) >= CFG.limite_req_minuto:
                return JSONResponse({"erro": "Muitas requisições. Tente novamente em instantes."}, status_code=429,
                                    headers={"Retry-After": "60"})
            janela.append(agora)
            if len(_JANELAS) > _MAXIMO_CLIENTES:
                _JANELAS.clear()
    resposta = await call_next(request)
    resposta.headers["Cache-Control"] = "no-store"
    resposta.headers["X-Content-Type-Options"] = "nosniff"
    resposta.headers["Referrer-Policy"] = "no-referrer"
    resposta.headers["X-Frame-Options"] = "DENY"
    caminho = request.url.path
    if getattr(request.app.state, "interface_web", False) and (caminho == "/" or caminho.startswith("/assets/")):
        from ..web import CSP_INTERFACE

        resposta.headers["Content-Security-Policy"] = CSP_INTERFACE  # só recursos do próprio servidor
    elif not caminho.startswith("/docs"):  # a página /docs precisa carregar seus próprios recursos
        resposta.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    return resposta


def _detalhes(erros: list) -> list[dict]:
    """Erros de validação sem o campo ``input`` do Pydantic, que repetiria o conteúdo enviado."""
    return [{"campo": ".".join(str(p) for p in e.get("loc", [])), "erro": e.get("msg", "")} for e in erros]


@app.exception_handler(RequestValidationError)
async def erro_validacao(_request: Request, exc: RequestValidationError):
    """Erro de validação no formato padrão, sem repetir o conteúdo."""
    return JSONResponse({"erro": "Requisição inválida.", "detalhes": _detalhes(exc.errors())}, status_code=422)


@app.exception_handler(HTTPException)
async def erro_http(_request: Request, exc: HTTPException):
    """Erros previstos no mesmo formato das demais respostas de erro: ``{"erro": mensagem}``."""
    return JSONResponse({"erro": exc.detail}, status_code=exc.status_code, headers=exc.headers)


@app.exception_handler(Exception)
async def erro_generico(_request: Request, exc: Exception):
    """Resposta genérica para erros não previstos; o log registra apenas o tipo."""
    log.error("Erro interno (%s)", type(exc).__name__)
    return JSONResponse({"erro": "Erro interno ao processar."}, status_code=500)


def exigir_chave(request: Request) -> None:
    """Exige ``X-API-Key`` válida quando ``THEMIS_CHAVES_API`` está configurada.

    Raises:
        HTTPException: 401 se a chave estiver ausente ou incorreta.
    """
    if not CFG.chaves_api:
        return
    enviada = request.headers.get("x-api-key", "")
    if not any(hmac.compare_digest(enviada, c) for c in CFG.chaves_api):
        raise HTTPException(status_code=401, detail="Chave de API ausente ou inválida.")


#: Exceções que descrevem o arquivo ou o ambiente e são respondidas ao cliente; não são erros internos.
_ERROS_PREVISTOS = (ArquivoInvalido, VazamentoDetectado, FalhaOCR)
#: Código HTTP de cada erro previsto.
_STATUS_ERRO = {ArquivoInvalido: 422, VazamentoDetectado: 500, FalhaOCR: 503}


def _liberar(tarefa: asyncio.Future) -> None:
    """Libera a vaga quando a análise termina de fato, inclusive após o tempo limite da resposta.

    A exceção eventual é consumida aqui para que não seja registrada pelo laço de eventos com a
    mensagem completa; erros internos são registrados apenas pelo tipo.
    """
    _SEMAFORO.release()
    if tarefa.cancelled():
        return
    erro = tarefa.exception()
    if erro is not None and not isinstance(erro, (*_ERROS_PREVISTOS, isolamento.LimiteExcedido)):
        log.error("Erro interno (%s)", type(erro).__name__)


#: Folga sobre o tempo da análise isolada: espera da substituição de um processo encerrado (carga do
#: modelo) e transferência dos dados. O tempo da análise em si é controlado pelo supervisor.
_FOLGA_ISOLADA_S = 180


def _iniciar_analise(func, *args, limite_s: float) -> tuple[Future | None, asyncio.Future]:
    """Agenda a análise num processo de trabalho isolado ou, sem isolamento, numa thread (ou no
    ``ProcessPoolExecutor`` de ``THEMIS_PROCESSOS``).

    Returns:
        O futuro do supervisor (``None`` sem isolamento) e o futuro do laço de eventos.
    """
    sup = _supervisor()
    if sup is not None:
        limites = isolamento.Limites(tempo_s=limite_s, memoria_mb=CFG.memoria_mb, cpu_s=4 * limite_s)
        futuro = sup.enviar(func, *args, limites=limites)
        return futuro, asyncio.wrap_future(futuro)
    pool = _pool()
    if pool is not None:
        return None, asyncio.get_running_loop().run_in_executor(pool, partial(func, *args))
    return None, asyncio.ensure_future(run_in_threadpool(func, *args))


async def _executar(func, *args, espera_vaga: float | None = _ESPERA_VAGA_S, limite_s: float | None = None):
    """Executa uma análise respeitando o limite de concorrência e o tempo máximo.

    Com o isolamento (padrão), a análise que passa do tempo ou da memória é encerrada à força e a vaga
    volta na hora. Sem ele, uma thread não pode ser interrompida: o cliente recebe 503 no tempo limite,
    mas a vaga só é liberada quando a análise termina. Em ambos os casos, o número de análises em
    execução nunca excede o limite configurado.

    Raises:
        HTTPException: 503 se não houver vaga ou se o tempo limite for atingido; 422 se a análise passar
            do limite de memória ou de CPU; 500 em erro interno.
    """
    try:
        await asyncio.wait_for(_SEMAFORO.acquire(), timeout=espera_vaga)
    except TimeoutError as erro:
        raise HTTPException(status_code=503, detail="Servidor ocupado. Tente novamente.") from erro
    limite = limite_s or CFG.timeout_s
    try:
        isolado, tarefa = _iniciar_analise(func, *args, limite_s=limite)
    except BaseException:
        _SEMAFORO.release()
        raise
    tarefa.add_done_callback(_liberar)
    espera = limite + _FOLGA_ISOLADA_S if isolado is not None else limite
    try:
        return await asyncio.wait_for(asyncio.shield(tarefa), timeout=espera)
    except TimeoutError as erro:
        if isolado is not None:
            _supervisor().cancelar(isolado)
        raise HTTPException(status_code=503, detail="Tempo de processamento excedido.") from erro
    except asyncio.CancelledError:
        if isolado is not None:
            _supervisor().cancelar(isolado)
        raise
    except isolamento.LimiteExcedido as erro:
        status = 422 if erro.tipo in ("memoria", "cpu") else 503
        detalhe = ("Tempo de processamento excedido." if erro.tipo == "tempo" else
                   f"{erro} O arquivo não foi anonimizado: divida o documento ou processe-o numa "
                   "instalação local com limites maiores." if status == 422 else str(erro))
        raise HTTPException(status_code=status, detail=detalhe) from erro
    except _ERROS_PREVISTOS:
        raise
    except Exception as erro:  # noqa: BLE001 - convertido em resposta genérica, sem a mensagem
        raise HTTPException(status_code=500, detail="Erro interno ao processar.") from erro


# ------------------------------------------------------------------ modelos
def _perfis_disponiveis() -> list[str]:
    return [*PERFIS, *ORGAO.perfis]


class Opcoes(BaseModel):
    """Opções de anonimização comuns a todas as rotas. Campos omitidos seguem a configuração do órgão."""

    perfil: str | None = Field(None, description="Perfil; padrão: o da configuração do órgão (lai)")
    modo: str | None = Field(None, description=f"Um de: {', '.join(MODOS)}; padrão: etiqueta")
    permitir: list[str] = Field(default_factory=list, max_length=200, description="Termos que nunca são tarjados")
    bloquear: list[str] = Field(default_factory=list, max_length=200, description="Termos sempre tarjados")
    preservar_agentes_publicos: bool | None = Field(None, description="Mantém nomes acompanhados de cargo público")

    @field_validator("perfil")
    @classmethod
    def _perfil(cls, v: str | None) -> str | None:
        if v is not None and v.lower() not in _perfis_disponiveis():
            raise ValueError(f"perfil inválido; opções: {', '.join(_perfis_disponiveis())}")
        return v

    @field_validator("modo")
    @classmethod
    def _modo(cls, v: str | None) -> str | None:
        # Na demonstração pública, o modo HMAC usaria uma chave do servidor compartilhada entre usuários.
        if v is not None and (v not in MODOS or (CFG.demo and v == "hmac")):
            raise ValueError(f"modo inválido; opções: {', '.join(MODOS)}")
        return v

    @field_validator("permitir", "bloquear")
    @classmethod
    def _termos(cls, v: list[str]) -> list[str]:
        if any(len(t) > 200 for t in v):
            raise ValueError("cada termo deve ter até 200 caracteres")
        return v

    def sobrepor(self) -> dict:
        """Argumentos que prevalecem sobre a configuração do órgão (ver :mod:`themis_lgpd.api.trabalho`)."""
        return {"perfil": self.perfil, "modo": self.modo, "permitir": self.permitir, "bloquear": self.bloquear,
                "preservar_agentes_publicos": self.preservar_agentes_publicos, "usar_ner": CFG.usar_ner,
                "modelo_spacy": CFG.modelo_spacy}


class PedidoTexto(Opcoes):
    """Pedido de anonimização ou análise de texto."""

    texto: str = Field(..., min_length=1, max_length=CFG.max_caracteres)
    incluir_valores: bool = Field(False, description="Incluir os valores detectados na resposta")


class Decisao(BaseModel):
    """Decisão da revisão humana sobre um achado de ``/v1/analisar``, identificado por posição e tipo."""

    inicio: int = Field(..., ge=0)
    fim: int = Field(..., gt=0)
    tipo: str = Field(..., min_length=1, max_length=64)
    acao: Literal["tarjar", "alertar"] = Field(..., description="`alertar` mantém o trecho e o sinaliza no relatório")


class PedidoAnonimizar(PedidoTexto):
    """Pedido de anonimização de texto, com as decisões da revisão humana (opcionais)."""

    decisoes: list[Decisao] = Field(
        default_factory=list, max_length=20_000,
        description="Decisões da revisão: o texto é analisado de novo e cada decisão é reaplicada pelo par "
                    "(inicio, fim, tipo). Achados que o perfil mantém não mudam.")
    tarjar_tambem: list[str] = Field(default_factory=list, max_length=200,
                                     description="Trechos adicionais a tarjar, somados à lista de bloqueio")
    guardar: bool = Field(False, description="Guarda o resultado em memória para os relatórios "
                                             "(`/v1/resultados/{id}`); a resposta traz `id_resultado`")

    @field_validator("tarjar_tambem")
    @classmethod
    def _tambem(cls, v: list[str]) -> list[str]:
        if any(len(t) > 200 for t in v):
            raise ValueError("cada trecho deve ter até 200 caracteres")
        return [t for t in v if t.strip()]


class PedidoRelatorio(BaseModel):
    """Relatório de um resultado guardado."""

    formato: Literal["xlsx", "json", "nota", "csv_interno"] = Field(
        ..., description="`xlsx`, `json` e `nota` (TXT) não contêm os dados originais; `csv_interno` contém")
    confirmar_dados_pessoais: bool = Field(
        False, description="Obrigatório para `csv_interno`: confirma que o arquivo contém dados pessoais e é de "
                           "uso interno. Indisponível na demonstração pública.")


@dataclass
class _PedidoArquivo:
    """Arquivo recebido e opções já validadas."""

    dados: bytes
    nome: str
    opcoes: Opcoes
    arquivo: dict
    resposta: str


def _opcoes_de_arquivo(perfil: str | None, modo: str | None, permitir: list[str], bloquear: list[str],
                       preservar_agentes_publicos: bool | None, coluna_integral: list[str], ocr: bool, resposta: str,
                       pdfa: bool = False, regiao: list[str] | None = None) -> tuple[Opcoes, dict]:
    """Valida as opções de um envio de arquivos: as de anonimização e as do arquivo (limites, OCR, regiões)."""
    try:
        op = Opcoes(perfil=perfil, modo=modo, permitir=permitir, bloquear=bloquear,
                    preservar_agentes_publicos=preservar_agentes_publicos)
    except ValidationError as erro:
        raise HTTPException(status_code=422, detail="Requisição inválida: " + "; ".join(
            f"{d['campo']}: {d['erro']}" for d in _detalhes(erro.errors()))) from erro
    if resposta not in {"arquivo", "json"}:
        raise HTTPException(status_code=422, detail="Requisição inválida: resposta deve ser 'arquivo' ou 'json'.")
    if len(coluna_integral) > 100 or any(len(c) > 200 for c in coluna_integral):
        raise HTTPException(status_code=422, detail="Requisição inválida: coluna_integral com itens demais.")
    if len(regiao or []) > 200:
        raise HTTPException(status_code=422, detail="Requisição inválida: regiao com itens demais.")
    try:
        regioes = [interpretar(r) for r in regiao or []]
    except ValueError as erro:
        raise HTTPException(status_code=422, detail=f"Requisição inválida: {erro}.") from erro
    return op, {"limite_bytes": CFG.max_mb * 1024 * 1024, "limite_paginas": CFG.max_paginas,
                "ocr": ocr and ORGAO.ocr, "colunas_integrais": coluna_integral or None, "pdfa": pdfa,
                "regioes": regioes}


async def _pedido_arquivo(arquivo: UploadFile, perfil: str | None, modo: str | None, permitir: list[str],
                          bloquear: list[str], preservar_agentes_publicos: bool | None, coluna_integral: list[str],
                          ocr: bool, resposta: str, pdfa: bool = False, regiao: list[str] | None = None
                          ) -> _PedidoArquivo:
    """Valida as opções de um envio de arquivo e lê o arquivo, respeitando o limite de tamanho."""
    op, opcoes_arquivo = _opcoes_de_arquivo(perfil, modo, permitir, bloquear, preservar_agentes_publicos,
                                            coluna_integral, ocr, resposta, pdfa, regiao)
    dados = await arquivo.read(CFG.max_mb * 1024 * 1024 + 1)
    if len(dados) > CFG.max_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"Arquivo maior que {CFG.max_mb} MB.")
    return _PedidoArquivo(dados, arquivo.filename or "documento", op, opcoes_arquivo, resposta)


def _resposta_arquivo(res: ResultadoArquivo, resposta: str, guardado: _Guardado | None = None) -> Response:
    """O arquivo gerado (com totais nos cabeçalhos) ou, com ``resposta=json``, arquivo e relatório em JSON.

    Com um resultado guardado, a resposta informa o seu identificador e o número de páginas que podem
    ser pré-visualizadas (no JSON, ``id_resultado`` e ``paginas``; nos cabeçalhos, ``X-Themis-Resultado``
    e ``X-Themis-Paginas``).
    """
    tarjados = sum(len(r.tarjadas) for r in res.resultados)
    alertas = sum(len(r.alertas) for r in res.resultados)
    if resposta == "json":
        corpo = {
            "nome": res.nome, "formato": res.formato, "mime": res.mime,
            "conteudo_base64": base64.b64encode(res.dados).decode("ascii"),
            "tarjados": tarjados, "para_revisar": alertas, "avisos": res.avisos,
            "relatorio": {"resumo": relatorio.resumo(res.resultados), "itens": relatorio.linhas(res.resultados)},
            "nota_de_tarjamento": relatorio.nota_de_tarjamento(res.resultados),
        }
        if guardado is not None:
            corpo.update(id_resultado=guardado.id, paginas=guardado.paginas)
        return JSONResponse(corpo)
    cabecalhos = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(res.nome)}",
        "X-Themis-Tarjados": str(tarjados),
        "X-Themis-Para-Revisar": str(alertas),
        "X-Themis-Avisos": quote(" | ".join(res.avisos))[:4000],
    }
    if guardado is not None:
        cabecalhos.update({"X-Themis-Resultado": guardado.id, "X-Themis-Paginas": str(guardado.paginas)})
    return Response(res.dados, media_type=res.mime, headers=cabecalhos)


# ------------------------------------------------------------------ resultados guardados para a revisão
@dataclass
class _Guardado:
    """Resultado mantido em memória para a revisão na interface: relatórios e pré-visualização de páginas."""

    id: str
    dono: str
    nome: str
    resultados: list[Resultado]
    usado_em: float
    arquivo: ResultadoArquivo | None = None
    paginas: int = 0
    cliente: str = ""


_RESULTADOS: dict[str, _Guardado] = {}


def _expurgar_resultados() -> None:
    """Apaga da memória os resultados sem uso há mais de ``THEMIS_TAREFA_TTL_S``."""
    agora = time.monotonic()
    for g in list(_RESULTADOS.values()):
        if agora - g.usado_em > CFG.tarefa_ttl_s:
            _RESULTADOS.pop(g.id, None)


def _cota(total: int) -> int:
    """Parte de um limite global que cabe a cada cliente."""
    return max(1, total // 2)


def _guardar(request: Request, resultados: list[Resultado], nome: str, arquivo: ResultadoArquivo | None = None,
             paginas: int = 0) -> _Guardado:
    """Guarda um resultado; acima de ``THEMIS_MAX_RESULTADOS``, apaga um antes.

    O apagado é o usado há mais tempo do cliente (ver :func:`_cliente`) que guarda mais resultados; no
    empate, o do próprio cliente que fez o pedido. Um usuário sozinho usa o limite inteiro, e muitos
    pedidos de um cliente apagam os resultados dele, não os dos outros.
    """
    _expurgar_resultados()
    cliente = _cliente(request)
    while len(_RESULTADOS) >= CFG.max_resultados:
        por_cliente = Counter(g.cliente for g in _RESULTADOS.values())
        maior = max(_RESULTADOS.values(),
                    key=lambda g: (por_cliente[g.cliente], g.cliente == cliente, -g.usado_em))
        del _RESULTADOS[maior.id]
    g = _Guardado(secrets.token_urlsafe(24), _dono(request), nome, resultados, time.monotonic(), arquivo, paginas,
                  cliente)
    _RESULTADOS[g.id] = g
    return g


def _obter_resultado(id_resultado: str, request: Request) -> _Guardado:
    _expurgar_resultados()
    g = _RESULTADOS.get(id_resultado)
    if g is None or not hmac.compare_digest(g.dono, _dono(request)):
        raise HTTPException(status_code=404, detail="Resultado inexistente ou expirado.")
    g.usado_em = time.monotonic()
    return g


def _nome_base(nome: str) -> str:
    """Nome do arquivo sem a extensão, para os arquivos de relatório."""
    return nome.rsplit(".", 1)[0] or "documento"


# ------------------------------------------------------------------ rotas
@app.get("/saude")
def saude():
    """Estado do serviço, versão, disponibilidade de OCR, carga do modelo e configuração em uso.

    ``contato`` é o responsável pela instância (``THEMIS_CONTATO``), mostrado no aviso de privacidade da
    demonstração; ``None`` quando não definido.

    ``modelo`` é ``sob_demanda`` (carregado na primeira análise), ``carregando``, ``pronto`` ou ``falhou``
    (ver :func:`iniciar_carga_do_modelo`).
    """
    from ..formatos.ocr import ocr_disponivel

    return {"status": "ok", "versao": __version__, "ocr": ocr_disponivel(), "demo": CFG.demo,
            "contato": CFG.contato or None, "processos": CFG.processos,
            "configuracao_do_orgao": bool(ORGAO.origem),
            "modelo": sup.estado if (sup := _supervisor()) is not None else trabalho.estado_modelo()}


def iniciar_carga_do_modelo():
    """Carrega o modelo de linguagem numa thread assim que o serviço inicia (usado por ``themis interface``).

    A interface fica disponível de imediato e mostra que o modelo está sendo preparado; uma análise
    pedida antes do fim da carga espera por ela. Com o isolamento (padrão), os processos de trabalho são
    iniciados aqui e cada um carrega o seu modelo; com ``THEMIS_PROCESSOS`` > 1 sem isolamento, a carga
    fica para os processos, e nada é feito aqui.

    Returns:
        A thread da carga, ou ``None`` se não houver carga a fazer nesta thread.
    """
    sup = _supervisor()
    if sup is not None:
        sup.iniciar()
        return None
    if CFG.processos > 1:
        return None
    return trabalho.carregar_modelo_em_segundo_plano({"usar_ner": CFG.usar_ner, "modelo_spacy": CFG.modelo_spacy})


@app.get("/v1/perfis")
def listar_perfis():
    """Perfis de anonimização (do Themis e do órgão) e modos de saída."""
    perfis = [*PERFIS.values(), *ORGAO.perfis.values()]
    padrao = ORGAO.perfil if isinstance(ORGAO.perfil, str) else ORGAO.perfil.nome
    return {"perfis": [{"nome": p.nome, "titulo": p.titulo, "descricao": p.descricao} for p in perfis],
            "padrao": padrao, "modos": MODOS}


@app.get("/v1/tipos")
def listar_tipos():
    """Tipos de dado reconhecidos, com categoria, etiqueta e base legal."""
    return [{"tipo": t.codigo, "nome": t.nome, "categoria": t.categoria, "etiqueta": t.etiqueta,
             "base_legal": CATEGORIAS[t.categoria].base_legal} for t in TIPOS.values()]


@app.post("/v1/anonimizar", dependencies=[Depends(exigir_chave)])
async def anonimizar_texto(pedido: PedidoAnonimizar, request: Request):
    """Anonimiza um texto e devolve o texto anonimizado, as entidades e a nota de tarjamento.

    Com ``decisoes`` ou ``tarjar_tambem``, aplica a revisão humana feita sobre ``/v1/analisar``.
    """
    if pedido.decisoes or pedido.tarjar_tambem:
        decisoes = [(d.inicio, d.fim, d.tipo, d.acao) for d in pedido.decisoes]
        r = await _executar(trabalho.anonimizar_revisado, pedido.sobrepor(), pedido.texto, decisoes,
                            pedido.tarjar_tambem)
    else:
        r = await _executar(trabalho.anonimizar_texto, pedido.sobrepor(), pedido.texto)
    corpo = r.para_dict(incluir_valores=pedido.incluir_valores)
    corpo["nota_de_tarjamento"] = relatorio.nota_de_tarjamento([r], "o texto")
    if pedido.guardar:
        corpo["id_resultado"] = _guardar(request, [r], "texto").id
    return corpo


@app.post("/v1/analisar", dependencies=[Depends(exigir_chave)])
async def analisar_texto(pedido: PedidoTexto):
    """Lista o que seria tarjado ou sinalizado, sem alterar o texto."""
    ents = await _executar(trabalho.analisar_texto, pedido.sobrepor(), pedido.texto)
    return {"entidades": [e.para_dict(incluir_valor=pedido.incluir_valores) for e in ents]}


_CAMPOS_ARQUIVO = (
    " Campos do formulário (todos opcionais, exceto `arquivo`): `perfil`, `modo`, `permitir` e `bloquear` "
    "(repetíveis), `preservar_agentes_publicos`, `coluna_integral` (repetível; planilhas), `ocr`, `pdfa` (PDF/A-2b "
    "para PDFs), `regiao` (repetível; tarja manual em PDFs e imagens, `página:x0,y0,x1,y1` em porcentagem da página "
    "exibida, ex.: `1:10,70,45,85`) e `resposta` "
    "(`arquivo`, padrão, ou `json`, que devolve o arquivo em base64 com o relatório de tarjamento)."
)
_CAMPO_GUARDAR = (
    " Com `guardar=true`, o resultado fica em memória para a pré-visualização de páginas e os relatórios "
    "(`/v1/resultados/{id}`), e a resposta informa `id_resultado` e `paginas` (no JSON) ou os cabeçalhos "
    "`X-Themis-Resultado` e `X-Themis-Paginas`."
)


@app.post("/v1/arquivos/anonimizar", dependencies=[Depends(exigir_chave)],
          description="Anonimiza um arquivo e devolve o arquivo gerado. Os totais e os avisos são informados nos "
                      "cabeçalhos `X-Themis-Tarjados`, `X-Themis-Para-Revisar` e `X-Themis-Avisos` (codificado "
                      "para URL)." + _CAMPOS_ARQUIVO + _CAMPO_GUARDAR)
async def anonimizar_arquivo_rota(
    request: Request,
    arquivo: UploadFile = File(...),
    perfil: str | None = Form(None),
    modo: str | None = Form(None),
    permitir: list[str] = Form([]),
    bloquear: list[str] = Form([]),
    preservar_agentes_publicos: bool | None = Form(None),
    coluna_integral: list[str] = Form([]),
    ocr: bool = Form(True),
    pdfa: bool = Form(False),
    regiao: list[str] = Form([]),
    resposta: str = Form("arquivo"),
    guardar: bool = Form(False),
):
    """Anonimiza um arquivo e devolve o arquivo gerado (ou, com ``resposta=json``, também o relatório)."""
    pedido = await _pedido_arquivo(arquivo, perfil, modo, permitir, bloquear, preservar_agentes_publicos,
                                   coluna_integral, ocr, resposta, pdfa, regiao)
    try:
        res = await _executar(trabalho.anonimizar_arquivo, pedido.opcoes.sobrepor(), pedido.dados, pedido.nome,
                              pedido.arquivo)
    except _ERROS_PREVISTOS as erro:
        raise HTTPException(status_code=_STATUS_ERRO[type(erro)], detail=str(erro)) from erro
    guardado = None
    if guardar:
        paginas = await run_in_threadpool(previa.paginas, res.dados, res.formato)
        guardado = _guardar(request, res.resultados, res.nome, res, paginas)
    return _resposta_arquivo(res, pedido.resposta, guardado)


@app.post("/v1/arquivos/lote", dependencies=[Depends(exigir_chave)],
          description="Anonimiza vários arquivos enviados juntos (campo `arquivos`, repetível) e devolve um ZIP com os "
                      "arquivos gerados e o manifesto `manifesto_anonimizacao.json`, como no envio de um ZIP. São "
                      "aceitos até `THEMIS_MAX_ARQUIVOS` arquivos (50; 10 na demonstração), que juntos respeitam "
                      "`THEMIS_MAX_MB`. Totais e avisos vêm nos mesmos cabeçalhos de `/v1/arquivos/anonimizar`. "
                      "Demais campos: `perfil`, `modo`, `permitir`, `bloquear`, `preservar_agentes_publicos`, "
                      "`coluna_integral`, `ocr`, `pdfa` e `guardar`; a tarja por região vale só para um arquivo."
                      + _CAMPO_GUARDAR)
async def anonimizar_lote_rota(
    request: Request,
    arquivos: list[UploadFile] = File(...),
    perfil: str | None = Form(None),
    modo: str | None = Form(None),
    permitir: list[str] = Form([]),
    bloquear: list[str] = Form([]),
    preservar_agentes_publicos: bool | None = Form(None),
    coluna_integral: list[str] = Form([]),
    ocr: bool = Form(True),
    pdfa: bool = Form(False),
    guardar: bool = Form(False),
):
    """Anonimiza vários arquivos e devolve um ZIP com os arquivos gerados e o manifesto."""
    op, opcoes_arquivo = _opcoes_de_arquivo(perfil, modo, permitir, bloquear, preservar_agentes_publicos,
                                            coluna_integral, ocr, "arquivo", pdfa)
    if len(arquivos) > CFG.max_arquivos:
        raise HTTPException(status_code=422, detail=f"Envie no máximo {CFG.max_arquivos} arquivos por vez (ou um ZIP).")
    limite = CFG.max_mb * 1024 * 1024
    lidos: list[tuple[str, bytes]] = []
    total = 0
    for arquivo in arquivos:
        dados = await arquivo.read(limite - total + 1)
        total += len(dados)
        if total > limite:
            raise HTTPException(status_code=413, detail=f"Os arquivos somam mais de {CFG.max_mb} MB.")
        lidos.append((arquivo.filename or "documento", dados))
    opcoes_arquivo.pop("regioes")
    try:
        res = await _executar(trabalho.anonimizar_lote, op.sobrepor(), lidos, opcoes_arquivo,
                              limite_s=CFG.tarefa_timeout_s)
    except _ERROS_PREVISTOS as erro:
        raise HTTPException(status_code=_STATUS_ERRO[type(erro)], detail=str(erro)) from erro
    guardado = _guardar(request, res.resultados, res.nome, res) if guardar else None
    return _resposta_arquivo(res, "arquivo", guardado)


# ------------------------------------------------------------------ tarefas assíncronas
@dataclass
class _Tarefa:
    """Tarefa assíncrona mantida em memória até o download ou a expiração."""

    id: str
    dono: str
    resposta: str
    cliente: str = ""
    situacao: str = "na_fila"
    concluida_em: float | None = None
    resultado: ResultadoArquivo | None = None
    mensagem: str | None = None
    execucao: asyncio.Task | None = field(default=None, repr=False, compare=False)


_TAREFAS: dict[str, _Tarefa] = {}
_EXECUCOES: set[asyncio.Task] = set()


def _dono(request: Request) -> str:
    """Resumo da chave de API que criou a tarefa: só ela pode consultá-la e baixar o resultado."""
    return hashlib.sha256(request.headers.get("x-api-key", "").encode("utf-8")).hexdigest()


def _expurgar() -> None:
    """Apaga da memória os resultados não baixados no prazo de ``THEMIS_TAREFA_TTL_S``."""
    agora = time.monotonic()
    for t in list(_TAREFAS.values()):
        if t.concluida_em is not None and agora - t.concluida_em > CFG.tarefa_ttl_s:
            del _TAREFAS[t.id]


def _obter(id_tarefa: str, request: Request) -> _Tarefa:
    _expurgar()
    t = _TAREFAS.get(id_tarefa)
    if t is None or not hmac.compare_digest(t.dono, _dono(request)):
        raise HTTPException(status_code=404, detail="Tarefa inexistente ou expirada.")
    return t


async def _rodar(t: _Tarefa, pedido: _PedidoArquivo) -> None:
    t.situacao = "processando"
    try:
        t.resultado = await _executar(trabalho.anonimizar_arquivo, pedido.opcoes.sobrepor(), pedido.dados,
                                      pedido.nome, pedido.arquivo, espera_vaga=CFG.tarefa_timeout_s,
                                      limite_s=CFG.tarefa_timeout_s)
        t.situacao = "concluida"
    except _ERROS_PREVISTOS as erro:
        t.situacao, t.mensagem = "falhou", str(erro)
    except HTTPException as erro:
        t.situacao, t.mensagem = "falhou", erro.detail
    except Exception as erro:  # noqa: BLE001 - registrado só pelo tipo
        log.error("Erro interno (%s)", type(erro).__name__)
        t.situacao, t.mensagem = "falhou", "Erro interno ao processar."
    finally:
        t.concluida_em = time.monotonic()


@app.post("/v1/tarefas", status_code=202, dependencies=[Depends(exigir_chave)],
          description="Agenda a anonimização de um arquivo e responde imediatamente (HTTP 202), para documentos "
                      "longos, como PDFs digitalizados, que excederiam o tempo de uma requisição. Consulte a "
                      "situação em `GET /v1/tarefas/{id}` e baixe o resultado em `GET /v1/tarefas/{id}/resultado`; "
                      "o resultado é apagado da memória após o download ou após `THEMIS_TAREFA_TTL_S` segundos."
                      + _CAMPOS_ARQUIVO)
async def criar_tarefa(
    request: Request,
    arquivo: UploadFile = File(...),
    perfil: str | None = Form(None),
    modo: str | None = Form(None),
    permitir: list[str] = Form([]),
    bloquear: list[str] = Form([]),
    preservar_agentes_publicos: bool | None = Form(None),
    coluna_integral: list[str] = Form([]),
    ocr: bool = Form(True),
    pdfa: bool = Form(False),
    regiao: list[str] = Form([]),
    resposta: str = Form("arquivo"),
):
    """Agenda a anonimização de um arquivo."""
    _expurgar()
    # Conta as tarefas guardadas e as execuções vivas: apagar uma tarefa da fila não abre vaga extra.
    if max(len(_TAREFAS), len(_EXECUCOES)) >= CFG.max_tarefas:
        raise HTTPException(status_code=503, detail="Limite de tarefas em andamento atingido. Tente mais tarde.",
                            headers={"Retry-After": "60"})
    cliente = _cliente(request)
    if sum(t.cliente == cliente for t in _TAREFAS.values()) >= _cota(CFG.max_tarefas):
        raise HTTPException(status_code=429, detail="Limite de tarefas deste cliente atingido: baixe ou apague as "
                            "anteriores.", headers={"Retry-After": "60"})
    pedido = await _pedido_arquivo(arquivo, perfil, modo, permitir, bloquear, preservar_agentes_publicos,
                                   coluna_integral, ocr, resposta, pdfa, regiao)
    t = _Tarefa(id=secrets.token_urlsafe(24), dono=_dono(request), resposta=pedido.resposta, cliente=cliente)
    _TAREFAS[t.id] = t
    execucao = asyncio.create_task(_rodar(t, pedido))
    t.execucao = execucao
    _EXECUCOES.add(execucao)
    execucao.add_done_callback(_EXECUCOES.discard)
    return {"id": t.id, "situacao": t.situacao, "consulta": f"/v1/tarefas/{t.id}",
            "resultado": f"/v1/tarefas/{t.id}/resultado", "expira_apos_conclusao_s": CFG.tarefa_ttl_s}


@app.get("/v1/tarefas/{id_tarefa}", dependencies=[Depends(exigir_chave)])
def consultar_tarefa(id_tarefa: str, request: Request):
    """Situação da tarefa: ``na_fila``, ``processando``, ``concluida`` ou ``falhou``."""
    t = _obter(id_tarefa, request)
    corpo: dict = {"id": t.id, "situacao": t.situacao}
    if t.resultado is not None:
        corpo.update(nome=t.resultado.nome, formato=t.resultado.formato, avisos=t.resultado.avisos,
                     tarjados=sum(len(r.tarjadas) for r in t.resultado.resultados),
                     para_revisar=sum(len(r.alertas) for r in t.resultado.resultados))
    if t.mensagem:
        corpo["mensagem"] = t.mensagem
    return corpo


@app.get("/v1/tarefas/{id_tarefa}/resultado", dependencies=[Depends(exigir_chave)])
def baixar_resultado(id_tarefa: str, request: Request):
    """Devolve o resultado de uma tarefa concluída e o apaga da memória."""
    t = _obter(id_tarefa, request)
    if t.situacao != "concluida" or t.resultado is None:
        raise HTTPException(status_code=409, detail=f"Tarefa ainda não concluída (situação: {t.situacao}).")
    del _TAREFAS[t.id]
    return _resposta_arquivo(t.resultado, t.resposta)


@app.delete("/v1/tarefas/{id_tarefa}", status_code=204, dependencies=[Depends(exigir_chave)])
def apagar_tarefa(id_tarefa: str, request: Request):
    """Apaga a tarefa e o seu resultado; a análise na fila não é executada, e a em andamento é encerrada
    (com o isolamento) ou termina com o resultado descartado (sem ele)."""
    t = _obter(id_tarefa, request)
    del _TAREFAS[t.id]
    if t.execucao is not None and not t.execucao.done():
        t.execucao.cancel()
    return Response(status_code=204)


# ------------------------------------------------------------------ rotas dos resultados guardados
#: Relatórios de um resultado guardado: sufixo do nome, extensão e tipo de conteúdo.
_RELATORIOS = {
    "xlsx": ("relatorio_tarjamento", "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    "json": ("relatorio_tarjamento", "json", "application/json"),
    "nota": ("nota_de_tarjamento", "txt", "text/plain; charset=utf-8"),
    "csv_interno": ("auditoria_INTERNO", "csv", "text/csv; charset=utf-8"),
}


@app.get("/v1/resultados/{id_resultado}/paginas/{numero}", dependencies=[Depends(exigir_chave)],
         responses={200: {"content": {"image/png": {}}, "description": "Página em PNG"}},
         response_class=Response)
async def pagina_do_resultado(request: Request, id_resultado: str, numero: int = Path(..., ge=1)):
    """Página ``numero`` (a partir de 1) do arquivo gerado, em PNG, para a pré-visualização e o desenho de regiões.

    Só PDFs e imagens PNG e TIFF têm páginas; a resposta de ``guardar`` informa quantas. A página é
    desenhada na orientação exibida, na escala 1,3 dos PDFs (1 ponto = 1,3 pixel).
    """
    g = _obter_resultado(id_resultado, request)
    if g.arquivo is None or numero > g.paginas:
        raise HTTPException(status_code=404, detail="Página inexistente.")
    png = await _executar(previa.pagina_png, g.arquivo.dados, g.arquivo.formato, numero - 1)
    return Response(png, media_type="image/png")


@app.get("/v1/resultados/{id_resultado}", dependencies=[Depends(exigir_chave)])
def resumo_do_resultado(request: Request, id_resultado: str):
    """Resumo de um resultado guardado, para a revisão na interface.

    Traz os totais, os avisos, o número de páginas da pré-visualização com a largura e a altura de cada
    uma em pixels (``tamanhos``, para reservar o espaço antes de a imagem chegar) e os achados tarjados ou
    sinalizados, um por par (trecho, tipo), com o trecho encontrado em ``valor`` e o número de
    ocorrências: é o que a pessoa revisa, e os trechos que ela desmarcar voltam em ``permitir`` na
    execução seguinte. Em ZIPs (inclusive o de ``/v1/arquivos/lote``), ``arquivos`` traz a situação de
    cada arquivo, como no manifesto.
    """
    g = _obter_resultado(id_resultado, request)
    achados: dict[tuple[str, str], dict] = {}
    for e in [e for r in g.resultados for e in r.tarjadas] + [e for r in g.resultados for e in r.alertas]:
        achado = achados.setdefault((e.valor, e.tipo), {
            "valor": e.valor, "tipo": e.tipo, "rotulo": e.rotulo, "acao": e.acao, "base_legal": e.base_legal,
            "motivo": e.motivo, "ocorrencias": 0})
        achado["ocorrencias"] += 1
    arquivos = None
    if g.arquivo is not None and g.arquivo.formato == "zip":
        with zipfile.ZipFile(io.BytesIO(g.arquivo.dados)) as z:
            manifesto = json.loads(z.read(MANIFESTO))
        arquivos = [{"arquivo": a["arquivo"], "situacao": a["situacao"], "formato": a.get("formato"),
                     "tarjados": a.get("tarjados", 0), "motivo": a.get("motivo")} for a in manifesto["arquivos"]]
    return {
        "nome": g.nome,
        "formato": g.arquivo.formato if g.arquivo else None,
        "paginas": g.paginas,
        "tamanhos": [list(t) for t in previa.tamanhos(g.arquivo.dados, g.arquivo.formato)]
        if g.arquivo is not None and g.paginas else [],
        "tarjados": sum(len(r.tarjadas) for r in g.resultados),
        "para_revisar": sum(len(r.alertas) for r in g.resultados),
        "avisos": g.arquivo.avisos if g.arquivo else [a for r in g.resultados for a in r.avisos],
        "achados": list(achados.values()),
        "arquivos": arquivos,
    }


@app.post("/v1/resultados/{id_resultado}/relatorio", dependencies=[Depends(exigir_chave)],
          response_class=Response,
          responses={200: {"description": "Arquivo do relatório (XLSX, JSON, TXT ou CSV)"}})
def relatorio_do_resultado(request: Request, id_resultado: str, pedido: PedidoRelatorio):
    """Relatório de tarjamento de um resultado guardado (XLSX, JSON ou nota em TXT).

    ``csv_interno`` traz os valores originais: exige ``confirmar_dados_pessoais`` e é recusado na
    demonstração pública (403).
    """
    if pedido.formato == "csv_interno":
        if CFG.demo:
            raise HTTPException(status_code=403, detail="O relatório com os valores originais não existe na "
                                                        "demonstração.")
        if not pedido.confirmar_dados_pessoais:
            raise HTTPException(status_code=422, detail="Requisição inválida: o relatório interno contém dados "
                                                        "pessoais; confirme com confirmar_dados_pessoais.")
    g = _obter_resultado(id_resultado, request)
    base = _nome_base(g.nome)
    conteudo: bytes | str
    if pedido.formato == "xlsx":
        conteudo = relatorio.para_xlsx(g.resultados)
    elif pedido.formato == "json":
        conteudo = relatorio.para_json(g.resultados)
    elif pedido.formato == "nota":
        conteudo = relatorio.nota_de_tarjamento(g.resultados, base)
    else:
        conteudo = relatorio.para_csv(g.resultados, True)
    sufixo, extensao, tipo = _RELATORIOS[pedido.formato]
    nome = f"{base}_{sufixo}.{extensao}"
    return Response(conteudo.encode("utf-8") if isinstance(conteudo, str) else conteudo, media_type=tipo,
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(nome)}"})


@app.delete("/v1/resultados/{id_resultado}", status_code=204, dependencies=[Depends(exigir_chave)])
def apagar_resultado(id_resultado: str, request: Request):
    """Apaga da memória um resultado guardado (a interface o faz ao começar outro documento)."""
    g = _obter_resultado(id_resultado, request)
    _RESULTADOS.pop(g.id, None)
    return Response(status_code=204)
