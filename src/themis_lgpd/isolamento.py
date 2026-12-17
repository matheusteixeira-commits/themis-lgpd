"""Execução isolada das análises: processos de trabalho com limite de tempo, CPU e memória.

Uma análise que roda numa thread não pode ser interrompida: se um documento fizer o processamento
demorar horas ou consumir toda a memória, a vaga de análise fica presa até o fim e o processo inteiro
pode ser encerrado pelo sistema. Aqui, cada análise roda num processo de trabalho separado, que o
:class:`Supervisor` encerra à força quando passa de um limite. O processo encerrado é substituído por
outro, e quem pediu a análise recebe :class:`LimiteExcedido`.

Os processos são iniciados por "spawn" (não por "fork"): o processo principal pode ter threads em
execução, que um "fork" copiaria em estado inconsistente. Cada processo de trabalho roda uma análise
por vez e é reaproveitado enquanto nenhum limite for atingido; a preparação (por exemplo, a carga do
modelo de linguagem) é feita uma vez, ao iniciar o processo, fora do tempo das análises.

Limites:

* **tempo de parede**: medido pelo supervisor a partir do início da análise no processo de trabalho;
* **memória**: memória residente do processo de trabalho, lida pelo supervisor a cada 0,2 s; no Linux,
  também um teto de memória virtual (``RLIMIT_AS``) definido pelo próprio processo depois da preparação,
  que impede alocações muito rápidas entre duas leituras;
* **CPU**: ``RLIMIT_CPU`` ajustado antes de cada análise (Linux e macOS).

No Linux e no macOS, cada processo de trabalho é líder do próprio grupo de processos, e o
encerramento atinge o grupo inteiro: programas externos chamados pela análise (LibreOffice, Tesseract)
são encerrados junto. No Windows, a árvore de processos é encerrada com ``taskkill /T``.

O processo de trabalho e o principal rodam com o mesmo usuário e trocam objetos serializados (pickle)
pelo canal entre eles. O isolamento protege a disponibilidade (tempo e memória), não é uma fronteira
de privilégio: um documento que obtivesse execução de código no processo de trabalho já teria os
mesmos direitos do processo principal.
"""

from __future__ import annotations

import atexit
import contextlib
import importlib
import logging
import multiprocessing
import os
import pickle  # nosec B403 - só objetos do próprio processo (ver _erro_serializavel)
import queue
import signal
import subprocess  # noqa: S404 - só taskkill do Windows, com argumentos fixos  # nosec B404
import sys
import threading
import time
from concurrent.futures import Future
from dataclasses import dataclass

log = logging.getLogger("themis.isolamento")

#: Mensagem ao usuário para cada limite. Não citam o conteúdo do documento.
MENSAGENS = {
    "tempo": "O processamento excedeu o tempo máximo e foi interrompido.",
    "memoria": "O processamento excedeu o limite de memória e foi interrompido.",
    "cpu": "O processamento excedeu o limite de CPU e foi interrompido.",
    "cancelado": "O processamento foi cancelado.",
    "encerrado": "O processo de análise foi encerrado inesperadamente.",
}
#: Intervalo de verificação dos limites, em segundos.
_INTERVALO_S = 0.05
_INTERVALO_MEMORIA_S = 0.2
#: Tempo máximo da preparação de um processo de trabalho (carga do modelo de linguagem).
_TEMPO_PREPARO_S = 900


class LimiteExcedido(Exception):
    """A análise foi interrompida por exceder um limite (ou foi cancelada).

    Attributes:
        tipo: ``tempo``, ``memoria``, ``cpu``, ``cancelado`` ou ``encerrado``.
    """

    def __init__(self, tipo: str):
        self.tipo = tipo
        super().__init__(MENSAGENS.get(tipo, MENSAGENS["encerrado"]))

    def __reduce__(self):
        return (LimiteExcedido, (self.tipo,))


@dataclass(frozen=True)
class Limites:
    """Limites de uma análise; ``None`` desativa o limite correspondente."""

    tempo_s: float | None = None
    memoria_mb: float | None = None
    cpu_s: float | None = None


# ------------------------------------------------------------------ memória de outro processo
def memoria_mb(pid: int) -> float | None:
    """Memória residente do processo ``pid``, em MB, ou ``None`` se não puder ser lida."""
    try:
        if sys.platform.startswith("linux"):
            with open(f"/proc/{pid}/statm", "rb") as f:
                return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 2**20
        if sys.platform == "darwin":
            return _memoria_macos(pid)
        if sys.platform == "win32":
            return _memoria_windows(pid)
    except (OSError, ValueError, IndexError, AttributeError):
        return None
    return None


_LIBPROC = None


def _memoria_macos(pid: int) -> float | None:
    import ctypes
    import ctypes.util

    global _LIBPROC
    if _LIBPROC is None:
        _LIBPROC = ctypes.CDLL(ctypes.util.find_library("proc"))
    info = (ctypes.c_uint64 * 40)()  # rusage_info_v2; ri_resident_size é o 9º campo de 64 bits
    if _LIBPROC.proc_pid_rusage(pid, 2, ctypes.byref(info)) != 0:
        return None
    return info[8] / 2**20


def _memoria_windows(pid: int) -> float | None:
    import ctypes
    from ctypes import wintypes

    class Contadores(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

    kernel32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
    alca = kernel32.OpenProcess(0x1000 | 0x0010, False, pid)  # QUERY_LIMITED_INFORMATION | VM_READ
    if not alca:
        return None
    try:
        c = Contadores()
        c.cb = ctypes.sizeof(c)
        if not psapi.GetProcessMemoryInfo(alca, ctypes.byref(c), c.cb):
            return None
        return c.WorkingSetSize / 2**20
    finally:
        kernel32.CloseHandle(alca)


# ------------------------------------------------------------------ processo de trabalho
def _importar(alvo: str):
    modulo, nome = alvo.split(":")
    return getattr(importlib.import_module(modulo), nome)


def _memoria_virtual_mb() -> float | None:
    try:
        with open("/proc/self/statm", "rb") as f:
            return int(f.read().split()[0]) * os.sysconf("SC_PAGE_SIZE") / 2**20
    except (OSError, ValueError, IndexError):
        return None


def _erro_serializavel(erro: BaseException) -> BaseException:
    """A própria exceção, se puder atravessar a fronteira entre processos; senão, só o tipo."""
    try:
        pickle.loads(pickle.dumps(erro))  # noqa: S301 - objeto do próprio processo  # nosec B301
        return erro
    except Exception:  # noqa: BLE001 - qualquer falha de serialização
        return RuntimeError(f"Erro interno na análise ({type(erro).__name__}).")


def _principal(conexao, preparo: tuple[str, tuple] | None, memoria_mb_teto: float | None) -> None:
    """Laço do processo de trabalho: prepara, avisa que está pronto e executa uma análise por vez."""
    if hasattr(os, "setpgrp"):
        os.setpgrp()  # líder do próprio grupo: o encerramento alcança LibreOffice e Tesseract
    if sys.platform != "win32":
        signal.signal(signal.SIGINT, signal.SIG_IGN)  # o Ctrl+C é tratado pelo processo principal
    estado = "pronto"
    if preparo:
        try:
            _importar(preparo[0])(*preparo[1])
        except Exception as erro:  # noqa: BLE001 - registrado só pelo tipo; a análise tentará de novo
            log.error("Falha na preparação do processo de análise (%s)", type(erro).__name__)
            estado = "falhou"
    if memoria_mb_teto and sys.platform.startswith("linux"):
        import resource

        virtual = _memoria_virtual_mb()
        if virtual is not None:
            # Folga ampla: a memória virtual inclui reservas que nunca viram memória real.
            teto = int((virtual + 2 * memoria_mb_teto + 1024) * 2**20)
            resource.setrlimit(resource.RLIMIT_AS, (teto, teto))
    conexao.send(("pronto", estado))
    while True:
        try:
            pedido = conexao.recv()
        except (EOFError, OSError):
            return
        if pedido is None:
            return
        func, args, cpu_s = pedido
        if cpu_s and hasattr(signal, "SIGXCPU"):
            import resource

            uso = resource.getrusage(resource.RUSAGE_SELF)
            _, maximo = resource.getrlimit(resource.RLIMIT_CPU)
            limite = int(uso.ru_utime + uso.ru_stime + cpu_s) + 1
            if maximo != resource.RLIM_INFINITY:
                limite = min(limite, maximo)
            resource.setrlimit(resource.RLIMIT_CPU, (limite, maximo))
        try:
            resultado = func(*args)
        except MemoryError:
            conexao.send(("limite", "memoria"))
            return  # a memória pode ter ficado fragmentada: o processo é substituído
        except BaseException as erro:  # noqa: BLE001 - devolvida a quem pediu a análise
            conexao.send(("erro", _erro_serializavel(erro)))
            continue
        try:
            conexao.send(("ok", resultado))
        except Exception as erro:  # noqa: BLE001 - resultado que não atravessa a fronteira
            conexao.send(("erro", _erro_serializavel(erro)))


# ------------------------------------------------------------------ supervisor
_CONTEXTO = multiprocessing.get_context("spawn")


def _encerrar_arvore(processo) -> None:
    """Encerra à força o processo de trabalho e tudo o que ele iniciou."""
    if processo is None or processo.pid is None:
        return
    if sys.platform == "win32":
        from .executaveis import taskkill

        subprocess.run([taskkill(), "/PID", str(processo.pid), "/T", "/F"],  # noqa: S603  # nosec B603
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    else:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(processo.pid, signal.SIGKILL)
    if processo.is_alive():
        processo.kill()
    processo.join(5)


@dataclass
class _Pedido:
    futuro: Future
    func: object
    args: tuple
    limites: Limites


class _Trabalhador(threading.Thread):
    """Thread do supervisor dona de um processo de trabalho."""

    def __init__(self, supervisor: Supervisor, numero: int):
        super().__init__(name=f"{supervisor.nome}-{numero}", daemon=True)
        self.sup = supervisor
        self.processo = None
        self.conexao = None
        self.estado = "iniciando"
        self.atual: Future | None = None

    # ----------------------------------------------------------- ciclo de vida do processo
    def _nascer(self) -> bool:
        pai, filho = _CONTEXTO.Pipe()
        processo = _CONTEXTO.Process(target=_principal, args=(filho, self.sup.preparo, self.sup.memoria_padrao_mb),
                                     name=self.name, daemon=True)
        processo.start()
        filho.close()
        self.processo, self.conexao = processo, pai
        limite = time.monotonic() + _TEMPO_PREPARO_S
        while time.monotonic() < limite and not self.sup.parado.is_set():
            if pai.poll(0.2):
                try:
                    _, estado = pai.recv()
                except (EOFError, OSError):
                    break
                self.estado = estado
                self.sup._mudou()
                return True
            if not processo.is_alive():
                break
        self.estado = "falhou"
        self.sup._mudou()
        self._descartar()
        return False

    def _descartar(self) -> None:
        _encerrar_arvore(self.processo)
        if self.conexao is not None:
            self.conexao.close()
        self.processo = self.conexao = None

    # ----------------------------------------------------------- execução
    def run(self) -> None:
        falhas = 0
        while not self.sup.parado.is_set():
            if self.processo is None or not self.processo.is_alive():
                if self.processo is not None:
                    self._descartar()
                if not self._nascer():
                    falhas += 1
                    self.sup.parado.wait(min(30, 2 ** falhas))
                    continue
                falhas = 0
            try:
                pedido = self.sup.fila.get(timeout=0.5)
            except queue.Empty:
                continue
            if pedido is None:
                break
            if not pedido.futuro.set_running_or_notify_cancel():
                continue
            self._executar(pedido)
        self._encerrar_processo()

    def _executar(self, pedido: _Pedido) -> None:
        futuro, lim = pedido.futuro, pedido.limites
        self.atual = futuro
        try:
            self.conexao.send((pedido.func, pedido.args, lim.cpu_s))
        except Exception as erro:  # noqa: BLE001 - argumentos que não atravessam a fronteira
            self.atual = None
            futuro.set_exception(_erro_serializavel(erro) if not isinstance(erro, (OSError, EOFError))
                                 else LimiteExcedido("encerrado"))
            if isinstance(erro, (OSError, EOFError)):
                self._descartar()
            return
        inicio = time.monotonic()
        proxima_memoria = inicio
        motivo = None
        while True:
            try:
                if self.conexao.poll(_INTERVALO_S):
                    tipo, valor = self.conexao.recv()
                    break
            except (EOFError, OSError):
                tipo, valor = "morto", None
                break
            agora = time.monotonic()
            if futuro in self.sup._cancelados:
                motivo = "cancelado"
            elif lim.tempo_s is not None and agora - inicio > lim.tempo_s:
                motivo = "tempo"
            elif lim.memoria_mb is not None and agora >= proxima_memoria:
                proxima_memoria = agora + _INTERVALO_MEMORIA_S
                uso = memoria_mb(self.processo.pid)
                if uso is not None and uso > lim.memoria_mb:
                    motivo = "memoria"
            if motivo is None and not self.processo.is_alive():
                tipo, valor = "morto", None
                break
            if motivo is not None:
                tipo, valor = "limite", motivo
                break
        self.atual = None
        self.sup._cancelados.discard(futuro)
        if tipo == "ok":
            futuro.set_result(valor)
        elif tipo == "erro":
            futuro.set_exception(valor)
        else:
            if tipo == "morto":
                valor = self._motivo_da_morte()
            # Encerra antes de avisar quem espera: a vaga só volta quando o processo acabou.
            self._descartar()
            log.warning("Análise interrompida: %s", valor)
            futuro.set_exception(LimiteExcedido(valor))

    def _motivo_da_morte(self) -> str:
        self.processo.join(1)
        codigo = self.processo.exitcode
        if hasattr(signal, "SIGXCPU") and codigo == -signal.SIGXCPU:
            return "cpu"
        if hasattr(signal, "SIGKILL") and codigo == -signal.SIGKILL:
            return "memoria"  # encerrado pelo sistema, em geral por falta de memória
        return "encerrado"

    def _encerrar_processo(self) -> None:
        if self.conexao is not None:
            with contextlib.suppress(OSError, EOFError):
                self.conexao.send(None)
        if self.processo is not None:
            self.processo.join(2)
        self._descartar()


class Supervisor:
    """Processos de trabalho com limites (ver a descrição do módulo).

    Args:
        trabalhadores: Quantidade de processos de trabalho (análises simultâneas).
        preparo: ``("modulo:funcao", args)`` executado uma vez em cada processo, antes das análises.
        memoria_padrao_mb: Memória de referência para o teto de memória virtual do Linux.
        nome: Prefixo dos nomes das threads e dos processos.
    """

    def __init__(self, trabalhadores: int = 1, preparo: tuple[str, tuple] | None = None,
                 memoria_padrao_mb: float | None = None, nome: str = "themis-analise"):
        self.preparo = preparo
        self.memoria_padrao_mb = memoria_padrao_mb
        self.nome = nome
        self.fila: queue.Queue = queue.Queue()
        self.parado = threading.Event()
        self._cancelados: set[Future] = set()
        self._trava = threading.Lock()
        self._mudanca = threading.Condition(self._trava)
        self._threads = [_Trabalhador(self, i + 1) for i in range(max(1, trabalhadores))]
        self._iniciado = False

    def iniciar(self) -> Supervisor:
        """Inicia os processos de trabalho (a preparação começa em segundo plano)."""
        with self._trava:
            if not self._iniciado:
                self._iniciado = True
                for t in self._threads:
                    t.start()
        return self

    @property
    def trabalhadores(self) -> int:
        return len(self._threads)

    @property
    def estado(self) -> str:
        """``pronto`` se algum processo está pronto; ``falhou`` se todos falharam; senão ``carregando``."""
        estados = [t.estado for t in self._threads]
        if "pronto" in estados:
            return "pronto"
        if estados and all(e == "falhou" for e in estados):
            return "falhou"
        return "carregando" if self._iniciado else "sob_demanda"

    def _mudou(self) -> None:
        with self._mudanca:
            self._mudanca.notify_all()

    def aguardar_pronto(self, tempo_s: float) -> bool:
        """Espera até algum processo ficar pronto; devolve ``True`` se ficou."""
        self.iniciar()
        limite = time.monotonic() + tempo_s
        with self._mudanca:
            while self.estado not in ("pronto", "falhou"):
                restante = limite - time.monotonic()
                if restante <= 0:
                    break
                self._mudanca.wait(restante)
        return self.estado == "pronto"

    def enviar(self, func, *args, limites: Limites = Limites()) -> Future:  # noqa: B008 - imutável
        """Agenda ``func(*args)`` num processo de trabalho.

        ``func`` e os argumentos atravessam a fronteira entre processos: precisam ser serializáveis
        (funções de módulo, valores simples, bytes).
        """
        if self.parado.is_set():
            raise RuntimeError("Supervisor encerrado.")
        self.iniciar()
        futuro: Future = Future()
        self.fila.put(_Pedido(futuro, func, args, limites))
        return futuro

    def cancelar(self, futuro: Future) -> None:
        """Cancela a análise: na fila, ela não é executada; em execução, o processo é encerrado."""
        if not futuro.cancel() and not futuro.done():
            self._cancelados.add(futuro)

    def encerrar(self) -> None:
        """Encerra os processos de trabalho; as análises na fila recebem ``LimiteExcedido('encerrado')``."""
        if self.parado.is_set():
            return
        self.parado.set()
        while True:
            try:
                pedido = self.fila.get_nowait()
            except queue.Empty:
                break
            if pedido is not None and pedido.futuro.set_running_or_notify_cancel():
                pedido.futuro.set_exception(LimiteExcedido("encerrado"))
        for t in self._threads:
            if t.atual is not None:
                self._cancelados.add(t.atual)
            self.fila.put(None)
        for t in self._threads:
            if t.is_alive():
                t.join(10)
            else:
                t._descartar()


# ------------------------------------------------------------------ supervisores compartilhados
_COMPARTILHADOS: dict[str, tuple[tuple, Supervisor]] = {}
_TRAVA_COMPARTILHADOS = threading.Lock()


def compartilhado(nome: str, trabalhadores: int, preparo: tuple[str, tuple] | None = None,
                  memoria_padrao_mb: float | None = None) -> Supervisor:
    """Supervisor reaproveitado enquanto a configuração dos processos de trabalho não mudar.

    A configuração inclui as variáveis de ambiente ``THEMIS_*``, que os processos de trabalho leem ao
    iniciar: uma mudança nelas encerra os processos antigos e inicia novos.
    """
    chave = (trabalhadores, preparo, memoria_padrao_mb,
             tuple(sorted((k, v) for k, v in os.environ.items() if k.startswith("THEMIS_"))))
    with _TRAVA_COMPARTILHADOS:
        atual = _COMPARTILHADOS.get(nome)
        if atual is not None and atual[0] == chave and not atual[1].parado.is_set():
            return atual[1]
        if atual is not None:
            atual[1].encerrar()
        sup = Supervisor(trabalhadores, preparo, memoria_padrao_mb, nome=f"themis-{nome}")
        _COMPARTILHADOS[nome] = (chave, sup)
        return sup


def encerrar_todos() -> None:
    """Encerra todos os supervisores compartilhados (também chamado na saída do programa)."""
    with _TRAVA_COMPARTILHADOS:
        supervisores = [s for _, s in _COMPARTILHADOS.values()]
        _COMPARTILHADOS.clear()
    for s in supervisores:
        s.encerrar()


atexit.register(encerrar_todos)


def executar_isolado(func, *args, limites: Limites = Limites(), preparo: tuple[str, tuple] | None = None):  # noqa: B008
    """Executa ``func(*args)`` num processo de trabalho próprio, com os limites indicados, e devolve o resultado.

    Raises:
        LimiteExcedido: Um limite foi atingido; o processo foi encerrado.
    """
    sup = Supervisor(1, preparo, limites.memoria_mb, nome="themis-isolado").iniciar()
    try:
        return sup.enviar(func, *args, limites=limites).result()
    finally:
        sup.encerrar()
