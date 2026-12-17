"""Funções executadas nos processos de trabalho pelos testes de :mod:`themis_lgpd.isolamento`."""

import os
import subprocess
import sys
import time

PREPARADO = False


def preparar(valor):
    global PREPARADO
    PREPARADO = valor


def preparado():
    return PREPARADO


def somar(a, b):
    return a + b


def falhar():
    from themis_lgpd.formatos import ArquivoInvalido

    raise ArquivoInvalido("arquivo recusado")


def dormir(segundos):
    time.sleep(segundos)
    return segundos


def girar():
    while True:
        pass


def alocar(mb):
    blocos = []
    for _ in range(mb):
        blocos.append(bytearray(1024 * 1024))
        time.sleep(0.002)
    return len(blocos)


def pid():
    return os.getpid()


def neto_e_dormir(arquivo):
    """Inicia um processo filho (como o LibreOffice), grava o pid dele e espera."""
    filho = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    with open(arquivo, "w") as f:
        f.write(str(filho.pid))
    time.sleep(120)
