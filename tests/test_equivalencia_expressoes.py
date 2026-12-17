"""Rótulos de campo, palavras com "rn", valores por extenso e títulos: mesmos achados das expressões anteriores."""

import random
import re as re_padrao

import regex as re

from themis_lgpd import texto as X
from themis_lgpd.reconhecedores import pessoais as P
from themis_lgpd.reconhecedores import sensiveis as S


def _textos(semente: int, pecas: list[str], n: int, maximo: int = 14):
    r = random.Random(semente)
    for _ in range(n):
        yield "".join(r.choice(pecas) for _ in range(r.randrange(1, maximo)))


def test_rotulos_de_campo():
    novo = r"(?:^|(?<!\s)\s{2,}+|\||(?<![ \t])\t)[ \t]*+(?:\d{1,2}[.)]\s*)?"
    anterior = r"(?:^|\s{2,}|\||\t)[ \t]*(?:\d{1,2}[.)]\s*)?"
    titular = re.compile(S._CAMPO_TITULAR.pattern.replace(novo, anterior), S._CAMPO_TITULAR.flags)
    identificacao = re.compile(S._CAMPO_IDENTIFICACAO.pattern.replace(novo, anterior), S._CAMPO_IDENTIFICACAO.flags)
    assert titular.pattern != S._CAMPO_TITULAR.pattern and identificacao.pattern != S._CAMPO_IDENTIFICACAO.pattern
    pecas = ["nome", "Nome do paciente", "paciente", "identificação", "identificação do caso", "dados da criança",
             "CPF", "RG", "data de nascimento", "sexo", ":", "1.", "2)", " ", "  ", "   ", "\t", "\n", " \n", "\n\t",
             "|", "x", "nº", "asma", "\r\n"]
    for t in _textos(7, pecas, 30_000, 16):
        assert len(S._CAMPO_TITULAR.findall(t)) == len(titular.findall(t)), t
        assert [m.span("rotulo") for m in S._CAMPO_IDENTIFICACAO.finditer(t)] == \
            [m.span("rotulo") for m in identificacao.finditer(t)], t


def test_palavras_com_rn():
    anterior = re_padrao.compile(r"(?<![\w])[^\W\d_]*[rR][nN][^\W\d_]*(?![\w])")
    pecas = ["r", "n", "R", "N", "rn", "RN", "a", "ã", "é", "m", "0", "1", "_", " ", "-", "́", "ß", "ǅ", "\n",
             "rnã", "x", "²"]
    for t in _textos(3, pecas, 50_000):
        novos = [m.span() for m in X._PALAVRA.finditer(t) if X._RN.search(m.group())]
        assert novos == [m.span() for m in anterior.finditer(t)], t


def test_valores_por_extenso():
    numeral = P._NUMERAL
    extenso_anterior = r"\b" + numeral + r"(?:\s+(?:(?:e|y)\s+)?" + numeral + r")*"
    anterior = re.compile(P._VALOR.pattern.replace(P._EXTENSO_VALOR, extenso_anterior, 1), P._VALOR.flags)
    assert anterior.pattern != P._VALOR.pattern

    def assinatura(achados):
        return [(m.span(), tuple(m.span(g) for g in ("reais", "salarios", "percentual"))) for m in achados]

    pecas = ["um", "uma", "dois", "dez", "dezoito", "cem", "cento", "mil", "milhão", "milhões", "duzentos",
             "quinhentos", "e", "y", "E", "de", "reais", "real", "reales", "dólares", "euros", "R$", "R$ 2", "2",
             "1.500,00", "US$", "por mês", "quando", "salário mínimo", "salários mínimos", "meio", "15%",
             "dos rendimentos", "(", ")", ",", ".", "\n", "-", "x", "UM", "Reais", "cinqüenta", "treinta"]
    separadores = [" ", " ", " ", "  ", "\n", "", "\t"]
    r = random.Random(11)
    for _ in range(30_000):
        t = "".join(r.choice(pecas) + r.choice(separadores) for _ in range(r.randrange(1, 14)))
        assert assinatura(P._valores(t)) == assinatura(anterior.finditer(t)), t
    assert assinatura(P._valores("R$ 2 mil e quinhentos reais")) == assinatura(
        anterior.finditer("R$ 2 mil e quinhentos reais"))


def test_titulos():
    anterior = re.compile(S._TITULO.pattern.replace(r"(?=[^\n]{5,90}$)", "", 1), S._TITULO.flags)
    assert anterior.pattern != S._TITULO.pattern
    pecas = ["ABC", "DEFGH", "Ab", "x", "1.", "2)", "IV -", "XX–", " ", "  ", "\t", "\n", "\n\n", ".", ":", "?", "É",
             "ção", "SAÚDE", "-", "123", "A" * 40, "B" * 60]
    for t in _textos(5, pecas, 50_000, 12):
        assert [m.span() for m in S._TITULO.finditer(t)] == [m.span() for m in anterior.finditer(t)], t


def test_registro_com_sigla_depois_do_numero():
    from themis_lgpd.reconhecedores import documentos

    regra = next(p for p in documentos.PADROES if getattr(p, "nome", "") == "registro:numero-sigla")
    anterior = re.compile(re.sub(r"\(\?=\[\\d\.\]\+\+.*?\)\)", "", regra.regex, count=1), regra._re.flags)
    assert anterior.pattern != regra.regex
    pecas = ["1", "12", "123", "1234", ".", "-", "/", " ", "  ", "OAB", "CRM", "COREN", "CREA", "DF", "SP", "a",
             "\n", "1.234", "OAB/DF", "..", "9"]
    for t in _textos(17, pecas, 50_000):
        assert [(m.span(), m.span("v")) for m in regra._re.finditer(t)] == \
            [(m.span(), m.span("v")) for m in anterior.finditer(t)], t
