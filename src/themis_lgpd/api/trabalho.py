"""Funções de análise executadas pela API, na própria thread ou num processo de trabalho.

Com ``THEMIS_PROCESSOS`` maior que 1, a API distribui as análises entre processos (cada um com o
seu modelo de linguagem), contornando o limite de uma CPU por processo do Python. As funções deste
módulo recebem apenas valores simples, que atravessam a fronteira entre processos, e montam o
anonimizador no processo que executa a análise, com a configuração do órgão (``THEMIS_CONFIG``).

O modelo de linguagem leva dezenas de segundos para carregar. A interface local o carrega numa
thread assim que o serviço inicia (:func:`carregar_modelo_em_segundo_plano`), e o estado da carga
aparece em ``/saude``; uma análise pedida durante a carga espera por ela em vez de carregar uma
segunda cópia do modelo.
"""

from __future__ import annotations

import io
import logging
import threading
import zipfile
from collections.abc import Iterable
from functools import cache

from .. import perfis as P
from ..configuracao import ConfiguracaoOrgao, carregar
from ..formatos import ResultadoArquivo
from ..formatos import anonimizar_arquivo as _anonimizar_arquivo
from ..motor import Anonimizador, Entidade, Resultado

log = logging.getLogger("themis.api")

#: Estado da carga do modelo neste processo: ``sob_demanda`` (carregado na primeira análise),
#: ``carregando``, ``pronto`` ou ``falhou``.
_ESTADO_MODELO = "sob_demanda"
#: Livre quando nenhuma carga em segundo plano está em andamento.
_CARGA_LIVRE = threading.Event()
_CARGA_LIVRE.set()
_TRAVA_CARGA = threading.Lock()


@cache
def orgao() -> ConfiguracaoOrgao:
    """Configuração do órgão deste processo (lida uma vez de ``THEMIS_CONFIG``)."""
    return carregar()


def anonimizador(sobrepor: dict) -> Anonimizador:
    """Anonimizador com a configuração do órgão e as opções da requisição."""
    _CARGA_LIVRE.wait()
    return Anonimizador(**orgao().argumentos(**sobrepor))


def anonimizar_texto(sobrepor: dict, texto: str) -> Resultado:
    return anonimizador(sobrepor).anonimizar(texto)


def anonimizar_revisado(sobrepor: dict, texto: str, decisoes: Iterable[tuple[int, int, str, str]],
                        tarjar_tambem: list[str]) -> Resultado:
    """Anonimiza um texto aplicando as decisões da revisão humana.

    Reproduz a etapa "gerar" da interface: uma nova análise, que inclui os trechos de
    ``tarjar_tambem`` (somados à lista de bloqueio), e a reaplicação de cada decisão pelo par
    ``(inicio, fim, tipo)``. Só mudam de ação os achados que a análise tarja ou sinaliza; o que o
    perfil manteve continua mantido.

    Args:
        sobrepor: Opções da requisição (ver :func:`anonimizador`).
        texto: Texto original.
        decisoes: ``(inicio, fim, tipo, acao)`` de cada achado revisto, com ``acao`` em
            ``tarjar`` ou ``alertar``.
        tarjar_tambem: Trechos adicionais a tarjar, como na lista "Sempre tarjar".
    """
    anon = anonimizador({**sobrepor, "bloquear": [*sobrepor.get("bloquear", []), *tarjar_tambem]})
    acoes = {(inicio, fim, tipo): acao for inicio, fim, tipo, acao in decisoes}
    entidades = anon.analisar(texto)
    for e in entidades:
        if e.acao != P.MANTER:
            e.acao = acoes.get((e.inicio, e.fim, e.tipo), e.acao)
    return anon.anonimizar(texto, entidades)


def analisar_texto(sobrepor: dict, texto: str) -> list[Entidade]:
    return anonimizador(sobrepor).analisar(texto)


def anonimizar_arquivo(sobrepor: dict, dados: bytes, nome: str, opcoes: dict) -> ResultadoArquivo:
    return _anonimizar_arquivo(dados, nome, anonimizador(sobrepor), **opcoes)


#: Nome do ZIP gerado a partir de vários arquivos enviados juntos.
NOME_LOTE = "documentos_anonimizados.zip"


def anonimizar_lote(sobrepor: dict, arquivos: list[tuple[str, bytes]], opcoes: dict) -> ResultadoArquivo:
    """Anonimiza vários arquivos enviados juntos, como um ZIP: um arquivo gerado e um manifesto por arquivo.

    Os arquivos são reunidos num ZIP em memória, sem compressão, e passam pelo mesmo caminho de um ZIP
    enviado (:func:`themis_lgpd.formatos.compactado.anonimizar_zip`). Nomes repetidos ganham um sufixo.

    Args:
        sobrepor: Opções da requisição (ver :func:`anonimizador`).
        arquivos: ``(nome, conteúdo)`` de cada arquivo.
        opcoes: Limites e opções de arquivo (``limite_bytes``, ``limite_paginas``, ``ocr``,
            ``colunas_integrais`` e ``pdfa``).
    """
    from ..formatos.compactado import anonimizar_zip

    pacote, usados = io.BytesIO(), set()
    with zipfile.ZipFile(pacote, "w", zipfile.ZIP_STORED) as z:
        for nome, dados in arquivos:
            base = nome.replace("\\", "/").rsplit("/", 1)[-1] or "documento"
            raiz, ponto, extensao = base.rpartition(".")
            candidato, n = base, 1
            while candidato.lower() in usados:
                n += 1
                candidato = f"{raiz} ({n}){ponto}{extensao}" if raiz else f"{base} ({n})"
            usados.add(candidato.lower())
            z.writestr(candidato, dados)
    return anonimizar_zip(pacote.getvalue(), anonimizador(sobrepor), NOME_LOTE, **opcoes)


# ------------------------------------------------------------------ carga do modelo
#: Texto fictício analisado na preparação, para que os demais componentes também sejam carregados.
_TEXTO_DE_PREPARO = "Preparação do Themis LGPD: Maria Fictícia, CPF 000.000.000-00, Brasília."


def estado_modelo() -> str:
    """Estado da carga do modelo de linguagem neste processo (ver :data:`_ESTADO_MODELO`)."""
    return _ESTADO_MODELO


def _carregar(sobrepor: dict) -> None:
    global _ESTADO_MODELO
    try:
        Anonimizador(**orgao().argumentos(**sobrepor)).analisar(_TEXTO_DE_PREPARO)
        _ESTADO_MODELO = "pronto"
    except Exception as erro:  # noqa: BLE001 - registrado só pelo tipo; a análise tentará de novo
        log.error("Falha ao carregar o modelo (%s)", type(erro).__name__)
        _ESTADO_MODELO = "falhou"
    finally:
        _CARGA_LIVRE.set()


def preparar_processo(sobrepor: dict) -> None:
    """Preparação de um processo de trabalho isolado (ver :mod:`themis_lgpd.isolamento`): carrega o modelo."""
    global _ESTADO_MODELO
    _ESTADO_MODELO = "carregando"
    _CARGA_LIVRE.clear()
    _carregar(sobrepor)
    if _ESTADO_MODELO == "falhou":
        raise RuntimeError("Falha ao carregar o modelo de linguagem.")


def carregar_modelo_em_segundo_plano(sobrepor: dict) -> threading.Thread | None:
    """Carrega o modelo de linguagem numa thread, sem bloquear o início do serviço.

    Args:
        sobrepor: Opções que definem o modelo (``usar_ner`` e ``modelo_spacy``).

    Returns:
        A thread da carga, ou ``None`` se o modelo já estiver carregado ou em carga.
    """
    global _ESTADO_MODELO
    with _TRAVA_CARGA:
        if _ESTADO_MODELO in {"carregando", "pronto"}:
            return None
        _ESTADO_MODELO = "carregando"
        _CARGA_LIVRE.clear()
    thread = threading.Thread(target=_carregar, args=(sobrepor,), name="themis-modelo", daemon=True)
    thread.start()
    return thread
