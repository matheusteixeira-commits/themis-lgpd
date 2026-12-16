"""Valores fictícios para a base de lançamento.

Todos os valores são gerados por uma semente fixa. Os números de documento têm dígito verificador
válido (salvo nos casos de erro de digitação, em que o último dígito é trocado de propósito). Os
e-mails pessoais usam apenas os domínios reservados para exemplo (RFC 2606: ``example.com``,
``example.org`` e ``example.net``).

Os nomes vêm das listas do Faker (pt_BR), acrescidas de prenomes e sobrenomes menos frequentes, e
não das listas de nomes do próprio Themis — medir o Themis contra a lista que ele usa para reconhecer
nomes inflaria o resultado.

Um número com dígito verificador válido gerado ao acaso pode coincidir com o de uma pessoa real; isso
não se evita e está registrado no ``LEIAME.md``.
"""

from __future__ import annotations

import random
import re
import string

from faker.providers.person.pt_BR import Provider as _Pessoas

from themis_lgpd import validadores as v

#: Prenomes e sobrenomes pouco frequentes, ausentes das listas comuns, para exigir mais do modelo.
PRENOMES_RAROS_F = ["Aysha", "Ketlyn", "Rayssa", "Thaynara", "Iasmin", "Kaylane", "Jhenifer", "Ruthiely", "Adriele",
                    "Edilene", "Francinete", "Lucineide", "Marinalva", "Valdirene", "Zuleide", "Gislaine"]
PRENOMES_RAROS_M = ["Kauê", "Wellington", "Jhonatan", "Uelton", "Erisvaldo", "Josivan", "Railson", "Deivid",
                    "Gleidson", "Adailton", "Edivaldo", "Cleiton", "Waldisney", "Ueslei", "Ranieri", "Thierry"]
SOBRENOMES_RAROS = ["Amorim", "Bezerra", "Cavalcante", "Damasceno", "Esteves", "Falcão", "Guimarães", "Holanda",
                    "Ibiapina", "Junqueira", "Lacerda", "Magalhães", "Nogueira", "Paranhos", "Queiroga", "Rabelo",
                    "Sampaio", "Tavares", "Uchôa", "Valadares", "Xavier", "Zanetti", "Brandão", "Coutinho"]
PARTICULAS = ["da", "de", "do", "dos", "das"]

DDD = ["61", "61", "61", "11", "21", "31", "41", "51", "62", "71", "81", "85", "91", "92", "27", "48", "65", "67"]
UFS = ["DF", "SP", "RJ", "MG", "PR", "RS", "GO", "BA", "PE", "CE", "PA", "AM", "ES", "SC", "MT", "MS"]
CIDADES = [("Brasília", "DF"), ("Ceilândia", "DF"), ("Taguatinga", "DF"), ("Samambaia", "DF"), ("Planaltina", "DF"),
           ("Gama", "DF"), ("Sobradinho", "DF"), ("Goiânia", "GO"), ("Anápolis", "GO"), ("São Paulo", "SP"),
           ("Campinas", "SP"), ("Belo Horizonte", "MG"), ("Uberlândia", "MG"), ("Salvador", "BA"),
           ("Recife", "PE"), ("Fortaleza", "CE"), ("Curitiba", "PR"), ("Porto Alegre", "RS"), ("Belém", "PA"),
           ("Manaus", "AM"), ("Vitória", "ES"), ("Florianópolis", "SC"), ("Cuiabá", "MT"), ("Campo Grande", "MS")]
EMISSORES_RG = ["SSP/DF", "SSP/GO", "SSP/SP", "SESP/PR", "SSP/BA", "PC/MG", "DETRAN/RJ", "SDS/PE", "SSP/CE"]
BANCOS = ["Banco do Brasil", "Caixa Econômica Federal", "Banco de Brasília", "Bradesco", "Itaú", "Santander",
          "Banco Inter", "Nubank", "Sicoob"]
DOMINIOS = ["example.com", "example.org", "example.net"]
LOGRADOUROS = ["Rua", "Avenida", "Travessa", "Alameda", "Rua", "Rua", "Avenida"]
NOMES_RUA = ["das Acácias", "dos Ipês", "Sete de Setembro", "Bela Vista", "das Palmeiras", "São João",
             "Santa Luzia", "das Flores", "do Comércio", "Goiás", "Bahia", "Pernambuco", "Rio Branco",
             "das Mangueiras", "dos Buritis", "Primavera", "Boa Esperança", "Nossa Senhora Aparecida",
             "Dom Pedro II", "Floriano Peixoto", "Marechal Deodoro", "José Bonifácio", "Visconde de Mauá"]
BAIRROS = ["Centro", "Jardim América", "Vila Nova", "Setor Sul", "Bairro Alto", "Parque das Nações",
           "Jardim Botânico", "Vila Operária", "Setor Oeste", "Santa Mônica", "Cidade Nova", "Boa Vista"]


def _escolher(rng: random.Random, seq):
    return seq[rng.randrange(len(seq))]


def nome(rng: random.Random, genero: str | None = None, minimo: int = 2) -> tuple[str, str]:
    """Nome completo fictício e gênero (``"f"`` ou ``"m"``)."""
    genero = genero or _escolher(rng, "fm")
    if rng.random() < 0.15:
        prenome = _escolher(rng, PRENOMES_RAROS_F if genero == "f" else PRENOMES_RAROS_M)
    else:
        prenome = _escolher(rng, _Pessoas.first_names_female if genero == "f" else _Pessoas.first_names_male)
    partes = [prenome]
    if rng.random() < 0.3:
        segundo = _escolher(rng, _Pessoas.first_names_female if genero == "f" else _Pessoas.first_names_male)
        if segundo != prenome:
            partes.append(segundo)
    sobrenomes: list[str] = []
    while len(sobrenomes) < max(minimo - 1, rng.choice([1, 2, 2, 3])):
        if rng.random() < 0.25:
            sobrenome = _escolher(rng, SOBRENOMES_RAROS)
            if rng.random() < 0.15:
                sobrenome = "de " + sobrenome
        else:
            sobrenome = _escolher(rng, _Pessoas.last_names)  # alguns já trazem partícula ("da Rocha")
        if sobrenome.split()[-1] not in " ".join(sobrenomes):
            sobrenomes.append(sobrenome)
    return " ".join(partes + sobrenomes), genero


def iniciais(nome_completo: str, pontos: bool = True) -> str:
    letras = [p[0].upper() for p in nome_completo.split() if p not in PARTICULAS]
    return ".".join(letras) + "." if pontos else "".join(letras)


def com_erro_de_digitacao(valor: str, rng: random.Random) -> str:
    """Troca o último dígito do valor, o que invalida o dígito verificador."""
    posicoes = [i for i, c in enumerate(valor) if c.isdigit()]
    i = posicoes[-1]
    novo = str((int(valor[i]) + rng.randint(1, 9)) % 10)
    return valor[:i] + novo + valor[i + 1:]


def erro_em_nome(valor: str, rng: random.Random) -> str:
    """Erro de digitação num nome: troca duas letras vizinhas ou omite uma, numa palavra longa."""
    palavras = valor.split(" ")
    candidatas = [i for i, p in enumerate(palavras) if len(p) >= 5]
    i = _escolher(rng, candidatas) if candidatas else 0
    p = palavras[i]
    j = rng.randint(1, len(p) - 3)
    p = p[:j] + p[j + 1] + p[j] + p[j + 2:] if rng.random() < 0.6 else p[:j] + p[j + 1:]
    palavras[i] = p
    return " ".join(palavras)


def cpf(rng: random.Random) -> str:
    return v.gerar_cpf(rng, formatado=rng.random() < 0.8)


def cnpj(rng: random.Random) -> str:
    valor = v.gerar_cnpj(rng)
    return valor if rng.random() < 0.85 else re.sub(r"\D", "", valor)


def rg(rng: random.Random) -> str:
    forma = rng.random()
    if forma < 0.4:
        return f"{rng.randint(1, 9)}.{rng.randint(100, 999)}.{rng.randint(100, 999)}"
    if forma < 0.7:
        return f"{rng.randint(10, 59)}.{rng.randint(100, 999)}.{rng.randint(100, 999)}-{rng.choice(string.digits + 'X')}"
    if forma < 0.85:
        return f"{rng.randint(1000000, 9999999)}"
    return f"MG-{rng.randint(10, 19)}.{rng.randint(100, 999)}.{rng.randint(100, 999)}"


def cnh(rng: random.Random) -> str:
    return v.gerar_cnh(rng)


def titulo(rng: random.Random) -> str:
    valor = v.gerar_titulo(rng)
    return valor if rng.random() < 0.6 else valor.replace(" ", "")


def pis(rng: random.Random) -> str:
    valor = v.gerar_pis(rng)
    return valor if rng.random() < 0.75 else re.sub(r"\D", "", valor)


def cns(rng: random.Random) -> str:
    valor = v.gerar_cns(rng)
    return valor if rng.random() < 0.7 else valor.replace(" ", "")


def telefone(rng: random.Random) -> str:
    ddd = _escolher(rng, DDD)
    celular = f"9{rng.randint(6000, 9999)}-{rng.randint(0, 9999):04d}"
    fixo = f"{rng.choice('2345')}{rng.randint(100, 999)}-{rng.randint(0, 9999):04d}"
    forma = rng.random()
    if forma < 0.45:
        return f"({ddd}) {celular}"
    if forma < 0.65:
        return f"({ddd}) {fixo}"
    if forma < 0.8:
        return f"+55 {ddd} {celular}"
    if forma < 0.9:
        return f"{ddd} {celular.replace('-', ' ')}"
    return f"{ddd}{celular.replace('-', '')}"


def _sem_acento(s: str) -> str:
    tabela = str.maketrans("áàâãäéèêëíìîïóòôõöúùûüçÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇ",
                           "aaaaaeeeeiiiiooooouuuucAAAAAEEEEIIIIOOOOOUUUUC")
    return s.translate(tabela)


def email(rng: random.Random, nome_completo: str) -> str:
    partes = [_sem_acento(p).lower() for p in nome_completo.split() if p not in PARTICULAS]
    forma = rng.random()
    if forma < 0.35:
        local = f"{partes[0]}.{partes[-1]}"
    elif forma < 0.6:
        local = f"{partes[0]}{partes[-1]}{rng.randint(1, 99)}"
    elif forma < 0.8:
        local = f"{partes[0][0]}{partes[-1]}"
    else:
        local = f"{partes[0]}_{rng.randint(1960, 2005)}"
    return f"{local}@{_escolher(rng, DOMINIOS)}"


def cep(rng: random.Random) -> str:
    valor = f"{rng.randint(1000, 99999):05d}-{rng.randint(0, 999):03d}"
    return valor if rng.random() < 0.85 else valor.replace("-", "")


def placa(rng: random.Random) -> str:
    letras = "".join(rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(3))
    if rng.random() < 0.5:
        return f"{letras}{rng.randint(0, 9)}{rng.choice('ABCDEFGHIJ')}{rng.randint(0, 99):02d}"
    return f"{letras}-{rng.randint(0, 9999):04d}" if rng.random() < 0.7 else f"{letras}{rng.randint(0, 9999):04d}"


def conta(rng: random.Random) -> tuple[str, str]:
    agencia = f"{rng.randint(1, 9999):04d}" + (f"-{rng.randint(0, 9)}" if rng.random() < 0.6 else "")
    numero = f"{rng.randint(1000, 9999999)}-{rng.choice(string.digits + 'X')}"
    return agencia, numero


def processo(rng: random.Random) -> tuple[str, str]:
    """Número de processo e subtipo (``cnj``, ``sei`` ou ``nup``)."""
    forma = rng.random()
    if forma < 0.5:
        return v.gerar_processo_cnj(rng), "cnj"
    if forma < 0.8:
        return (f"{rng.randint(10, 99999):05d}-{rng.randint(1, 99999999):08d}/{rng.randint(2015, 2026)}-"
                f"{rng.randint(10, 99)}"), "sei"
    return f"{rng.randint(10000, 99999)}.{rng.randint(1, 999999):06d}/{rng.randint(2015, 2026)}-{rng.randint(10, 99)}", "nup"


def endereco(rng: random.Random) -> tuple[str, str]:
    """Logradouro com número e complemento (dado pessoal) e o bairro e a cidade (contexto)."""
    cidade, uf = _escolher(rng, CIDADES)
    if uf == "DF" and rng.random() < 0.6:
        forma = rng.random()
        if forma < 0.35:
            base = f"QNM {rng.randint(1, 42)} Conjunto {rng.choice('ABCDEFGHIJKL')} Casa {rng.randint(1, 40)}"
        elif forma < 0.6:
            base = f"SQS {rng.choice([102, 104, 106, 108, 302, 304, 308, 312, 405, 410])} Bloco " \
                   f"{rng.choice('ABCDEFGHIJK')} Apartamento {rng.randint(101, 612)}"
        elif forma < 0.8:
            base = f"Quadra {rng.randint(1, 50)} Conjunto {rng.randint(1, 20)} Lote {rng.randint(1, 40)}"
        else:
            base = f"Rua {rng.randint(1, 30)} Chácara {rng.randint(1, 200)} Lote {rng.randint(1, 30)}"
        return base, f"{cidade}/{uf}"
    numero = rng.choice([str(rng.randint(1, 3500)), "s/n"])
    base = f"{_escolher(rng, LOGRADOUROS)} {_escolher(rng, NOMES_RUA)}, nº {numero}"
    if rng.random() < 0.5:
        base += rng.choice([f", apto. {rng.randint(101, 1504)}", f", casa {rng.randint(1, 12)}",
                            f", bloco {rng.choice('ABCD')}, apto. {rng.randint(11, 84)}"])
    return base, f"{_escolher(rng, BAIRROS)}, {cidade}/{uf}"
