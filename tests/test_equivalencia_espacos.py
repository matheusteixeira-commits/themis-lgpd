"""As regras com quantificadores possessivos e com ``(?=\\w)`` inicial dão os mesmos achados das anteriores."""

import random

import regex as re

from themis_lgpd.reconhecedores import contatos, documentos, financeiro, nomes, sensiveis
from themis_lgpd.reconhecedores.base import Padrao

_POSSESSIVO = r"\s*+"


def _regras_alteradas() -> list[tuple[Padrao, re.Pattern]]:
    todas = (documentos.PADROES + contatos.PADROES + financeiro.FINANCEIRO + financeiro.VEICULOS
             + financeiro.PROCESSOS + sensiveis.QUASE_IDENTIFICADORES)
    saida = []
    for p in todas:
        if not isinstance(p, Padrao):
            continue
        anterior = p.regex.replace(_POSSESSIVO, r"\s*")
        if anterior.startswith(r"(?=\w)"):
            anterior = anterior[len(r"(?=\w)"):]
        if anterior != p.regex:
            saida.append((p, re.compile(anterior, p._re.flags)))
    return saida


_PECAS = ["RG", "documento", "registro civil", "inscrição estadual", "de identificação", "processo", "conta",
          "agência", "tel", "telefone", "celular", "nº", "n.", "número", "de", "dele", "é", "o", "sob o", ":", "-",
          "–", "12.345.678-9", "61999990000", "123456", "0001234-56.2024.8.07.0001", "a", "professora", "única",
          "servidora", "da escola", "SP", " ", "  ", "\t", "\n", " ", " ", "x"]


def test_regras_alteradas_equivalem_as_anteriores():
    regras = _regras_alteradas()
    nomes = {p.nome for p, _ in regras}
    assert {"documento:contexto", "telefone:contexto", "quase:funcao-complemento"} <= nomes, nomes
    r = random.Random(29)
    for _ in range(4_000):
        texto = " ".join(r.choice(_PECAS) for _ in range(r.randrange(1, 18)))
        for p, anterior in regras:
            novos = [(m.span(), m.groupdict()) for m in p._re.finditer(texto, overlapped=p.sobrepostos)]
            antigos = [(m.span(), m.groupdict()) for m in anterior.finditer(texto, overlapped=p.sobrepostos)]
            assert novos == antigos, (p.nome, texto)


def test_regras_alteradas_continuam_achando():
    casos = {
        "documento:contexto": "documento de identificação nº 12.345.678-9",
        "telefone:contexto": "Tel:   61999990000",
    }
    regras = {p.nome: p for p, _ in _regras_alteradas()}
    for nome, texto in casos.items():
        assert regras[nome]._re.search(texto), nome


def test_identificador_e_cargo_apos_nome_equivalem_aos_anteriores():
    pecas = ["Ana", "LIMA", ",", "-", "–", "(", "matrícula", "matr.", "rg", "cpf", "42 anos", "brasileiro",
             "nascida em", "Secretário", "diretora", "mãe", "x", " ", "  ", "\t", " \t ", "\n"]
    pares = [(p, re.compile(p.pattern.replace(r"(?<![ \t])", "", 1), p.flags))
             for p in (nomes._IDENTIFICADOR_APOS_NOME, nomes._CARGO_APOS_NOME)]
    r = random.Random(31)
    for _ in range(20_000):
        texto = "".join(r.choice(pecas) for _ in range(r.randrange(1, 14)))
        for novo, anterior in pares:
            assert [m.span() for m in novo.finditer(texto)] == [m.span() for m in anterior.finditer(texto)], texto
