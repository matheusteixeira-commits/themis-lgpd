"""Executa uma função num processo filho com tempo de parede e teto de memória.

O filho importa a função pelo nome (``"pacote.modulo:funcao"``), roda o preparo (que não conta no
tempo) e avisa o pai; só então o pai começa a contar o tempo do alvo. Se o tempo ou a memória
passarem do teto, o pai mata o filho e devolve ``Medida`` com ``estourou`` preenchido, em vez de deixar
a máquina travar.
"""

from __future__ import annotations

import importlib
import multiprocessing as mp
import os
import sys
import time
from dataclasses import dataclass

from themis_lgpd.isolamento import memoria_mb

try:  # só em sistemas POSIX
    import resource
except ImportError:  # pragma: no cover - Windows
    resource = None

_CTX = mp.get_context("spawn")

#: Carga de referência, de custo linear, e o tempo dela na máquina em que os orçamentos de tempo dos
#: testes foram definidos (Apple M, mediana de 5 execuções). Em máquina mais lenta, como os executores do
#: CI, os orçamentos são multiplicados pela razão entre os dois tempos (ver :func:`fator_de_tempo`).
_REFERENCIA = "Requerente Maria Souza, CPF 111.444.777-35, mora na Rua das Flores, 15, Brasília.\n" * 250
_REFERENCIA_S = 0.283


@dataclass
class Medida:
    segundos: float
    pico_mb: float
    estourou: str | None = None  # "tempo", "memoria" ou "erro: ..."
    resultado: object = None


def _rss_mb(pid: int) -> float:
    return memoria_mb(pid) or 0.0


def _maxrss_mb() -> float:
    """Pico de memória do próprio processo; no Windows, sem ``resource``, a memória atual."""
    if resource is None:
        return _rss_mb(os.getpid())
    v = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return v / (1024 * 1024) if sys.platform == "darwin" else v / 1024


def _filho(conexao, alvo: str, args: tuple, kwargs: dict, mb_linux: int | None) -> None:
    # Rede de segurança contra derrubar a máquina: o espaço de endereçamento passa muito da memória
    # usada (bibliotecas, threads, mapeamentos), e o teto de verdade é o da memória lida pelo pai.
    if mb_linux and sys.platform.startswith("linux"):
        limite = max(4 * mb_linux, mb_linux + 3072) * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limite, limite))
    modulo, nome = alvo.split(":")
    func = getattr(importlib.import_module(modulo), nome)
    preparo = kwargs.pop("_preparo", None)
    if preparo:
        pm, pn = preparo.split(":")
        args = (getattr(importlib.import_module(pm), pn)(), *args)
    base = _maxrss_mb()
    conexao.send(("pronto", base))
    t = time.perf_counter()
    try:
        resultado = func(*args, **kwargs)
        conexao.send(("ok", time.perf_counter() - t, _maxrss_mb() - base, resultado))
    except BaseException as erro:  # noqa: BLE001 - o tipo do erro é o resultado
        conexao.send(("erro", time.perf_counter() - t, _maxrss_mb() - base, f"{type(erro).__name__}: {erro}"[:300]))


_FATOR: float | None = None


def fator_de_tempo() -> float:
    """Quantas vezes esta máquina é mais lenta que a de referência (no mínimo 1, no máximo 8).

    ``THEMIS_TESTES_FATOR_TEMPO`` fixa o valor. Medido uma vez por sessão, com a mesma carga e o mesmo
    caminho dos testes; só os orçamentos de tempo são ajustados, não os de memória.
    """
    global _FATOR
    if _FATOR is None:
        fixado = os.environ.get("THEMIS_TESTES_FATOR_TEMPO")
        if fixado:
            _FATOR = float(fixado)
        else:
            medidas = sorted(_executar("_alvos:texto", _REFERENCIA, segundos=120, preparo="_alvos:anonimizador").segundos
                             for _ in range(3))
            _FATOR = min(8.0, max(1.0, medidas[1] / _REFERENCIA_S))
    return _FATOR


def executar(alvo: str, *args, segundos: float, mb: float = 1500, preparo: str | None = None,
             **kwargs) -> Medida:
    """Roda ``alvo(*args, **kwargs)`` num filho; ``preparo`` devolve o primeiro argumento (fora do tempo).

    O orçamento ``segundos`` vale para a máquina de referência e é ajustado por :func:`fator_de_tempo`.
    """
    return _executar(alvo, *args, segundos=segundos * fator_de_tempo(), mb=mb, preparo=preparo, **kwargs)


def _executar(alvo: str, *args, segundos: float, mb: float = 1500, preparo: str | None = None,
              **kwargs) -> Medida:
    pai, filho = _CTX.Pipe()
    if preparo:
        kwargs["_preparo"] = preparo
    proc = _CTX.Process(target=_filho, args=(filho, alvo, args, kwargs, int(mb) + 400), daemon=True)
    proc.start()
    try:
        if not pai.poll(180):
            return Medida(0.0, 0.0, "erro: o preparo não terminou")
        pai.recv()
        rss_base = _rss_mb(proc.pid)
        inicio = time.perf_counter()
        pico = 0.0
        while True:
            if pai.poll(0.05):
                tipo, dur, delta, resultado = pai.recv()
                pico = max(pico, delta)
                return Medida(dur, pico, None if tipo == "ok" else f"erro: {resultado}",
                              resultado if tipo == "ok" else None)
            decorrido = time.perf_counter() - inicio
            pico = max(pico, _rss_mb(proc.pid) - rss_base)
            if pico > mb:
                return Medida(decorrido, pico, "memoria")
            if decorrido > segundos:
                return Medida(decorrido, pico, "tempo")
            if not proc.is_alive():
                return Medida(decorrido, pico, f"erro: processo terminou ({proc.exitcode})")
    finally:
        if proc.is_alive():
            proc.kill()
        proc.join(5)


def dentro_do_limite(m: Medida) -> bool:
    """Terminou dentro dos tetos: com sucesso ou recusando a entrada (``ArquivoInvalido``)."""
    return m.estourou is None or m.estourou.startswith("erro: ArquivoInvalido")
