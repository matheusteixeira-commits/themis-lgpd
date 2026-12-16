"""Supervisor de processos de trabalho: limites de tempo, memória e CPU, cancelamento e encerramento."""

import os
import sys
import time

import pytest

from themis_lgpd.formatos import ArquivoInvalido
from themis_lgpd.isolamento import LimiteExcedido, Limites, Supervisor, executar_isolado


@pytest.fixture
def sup():
    s = Supervisor(1, nome="teste").iniciar()
    assert s.aguardar_pronto(60)
    yield s
    s.encerrar()


def test_resultado_e_excecoes_atravessam_a_fronteira(sup):
    from apoio import isolamento as a

    assert sup.enviar(a.somar, 2, 3).result(30) == 5
    with pytest.raises(ArquivoInvalido, match="arquivo recusado"):
        sup.enviar(a.falhar).result(30)


def test_tempo_excedido_encerra_o_processo_e_o_seguinte_funciona(sup):
    from apoio import isolamento as a

    primeiro = sup.enviar(a.pid).result(30)
    inicio = time.monotonic()
    with pytest.raises(LimiteExcedido) as erro:
        sup.enviar(a.girar, limites=Limites(tempo_s=1)).result(30)
    assert erro.value.tipo == "tempo" and time.monotonic() - inicio < 5
    segundo = sup.enviar(a.pid).result(60)
    assert segundo != primeiro


def test_memoria_excedida_encerra_o_processo(sup):
    from apoio import isolamento as a

    with pytest.raises(LimiteExcedido) as erro:
        sup.enviar(a.alocar, 2000, limites=Limites(tempo_s=60, memoria_mb=300)).result(60)
    assert erro.value.tipo == "memoria"
    assert sup.enviar(a.somar, 1, 1).result(60) == 2


@pytest.mark.skipif(sys.platform == "win32", reason="RLIMIT_CPU só existe no Linux e no macOS")
def test_cpu_excedida_encerra_o_processo(sup):
    from apoio import isolamento as a

    with pytest.raises(LimiteExcedido) as erro:
        sup.enviar(a.girar, limites=Limites(tempo_s=60, cpu_s=1)).result(60)
    assert erro.value.tipo == "cpu"


def test_cancelamento_na_fila_e_em_execucao(sup):
    from apoio import isolamento as a

    rodando = sup.enviar(a.dormir, 30)
    na_fila = sup.enviar(a.somar, 1, 2)
    time.sleep(0.5)
    sup.cancelar(na_fila)
    assert na_fila.cancelled()
    sup.cancelar(rodando)
    with pytest.raises(LimiteExcedido) as erro:
        rodando.result(10)
    assert erro.value.tipo == "cancelado"


@pytest.mark.skipif(sys.platform == "win32", reason="grupo de processos POSIX")
def test_processos_iniciados_pela_analise_sao_encerrados_junto(sup, tmp_path):
    from apoio import isolamento as a

    arquivo = tmp_path / "pid"
    futuro = sup.enviar(a.neto_e_dormir, str(arquivo), limites=Limites(tempo_s=3))
    for _ in range(100):
        if arquivo.exists() and arquivo.read_text():
            break
        time.sleep(0.05)
    neto = int(arquivo.read_text())
    with pytest.raises(LimiteExcedido):
        futuro.result(30)
    time.sleep(0.5)
    with pytest.raises(ProcessLookupError):
        os.kill(neto, 0)


def test_preparo_roda_uma_vez_em_cada_processo():
    from apoio import isolamento as a

    s = Supervisor(2, preparo=("apoio.isolamento:preparar", ("ok",)), nome="teste").iniciar()
    try:
        assert s.aguardar_pronto(60) and s.estado == "pronto"
        assert s.enviar(a.preparado).result(30) == "ok"
    finally:
        s.encerrar()


def test_encerrar_recusa_novos_pedidos_e_libera_os_da_fila(sup):
    from apoio import isolamento as a

    rodando = sup.enviar(a.dormir, 30)
    na_fila = sup.enviar(a.somar, 1, 2)
    time.sleep(0.5)
    sup.encerrar()
    for f in (rodando, na_fila):
        with pytest.raises(LimiteExcedido):
            f.result(15)
    with pytest.raises(RuntimeError):
        sup.enviar(a.somar, 1, 2)


def test_executar_isolado():
    from apoio import isolamento as a

    assert executar_isolado(a.somar, 20, 22) == 42
    with pytest.raises(LimiteExcedido):
        executar_isolado(a.girar, limites=Limites(tempo_s=1))
