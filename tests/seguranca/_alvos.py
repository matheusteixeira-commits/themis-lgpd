"""Funções executadas no processo filho pelos testes de limites (ver ``_limite.py``).

Devolvem resumos pequenos (tamanhos, contagens), nunca o arquivo inteiro, para atravessar o pipe.
"""

from __future__ import annotations


def anonimizador():
    from themis_lgpd import Anonimizador

    return Anonimizador(usar_ner=False)


def arquivo(anon, dados: bytes, nome: str, **opcoes) -> int:
    """Anonimiza um arquivo e devolve o tamanho da saída."""
    from themis_lgpd.formatos import anonimizar_arquivo

    return len(anonimizar_arquivo(dados, nome, anon, **opcoes).dados)


def texto(anon, conteudo: str, **opcoes) -> int:
    """Anonimiza um texto e devolve o número de entidades."""
    from themis_lgpd import Anonimizador

    anon = Anonimizador(usar_ner=False, **opcoes) if opcoes else anon
    return len(anon.anonimizar(conteudo).entidades)


def chamar(anon, alvo: str, *args):
    """Chama ``modulo:funcao(*args)`` e devolve ``len`` do resultado (ou o próprio, se escalar)."""
    import importlib

    modulo, nome = alvo.split(":")
    r = getattr(importlib.import_module(modulo), nome)(*args)
    try:
        return len(r)
    except TypeError:
        return r if isinstance(r, (int, float, bool, type(None))) else repr(r)[:80]


def anonimizador_permitir_bloquear():
    from themis_lgpd import Anonimizador

    return Anonimizador(usar_ner=False, permitir=["a"], bloquear=["b"])
