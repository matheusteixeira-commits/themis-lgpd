"""Frases, linhas de tabela e trechos públicos dos documentos da base de lançamento.

Cada frase é uma lista de segmentos. Um segmento tem um papel:

* ``caso`` — dado pessoal inserido, que deve ser tarjado (ou, nas categorias de reidentificação,
  sinalizado); um caso pode ter mais de um trecho (filiação: pai e mãe; conta: agência e número);
* ``isca`` — trecho público que deve permanecer legível (órgão, norma, endereço de órgão…);
* ``neutro`` — trecho em que a tarja não conta como acerto nem como erro (órgão emissor do RG,
  cidade de um endereço pessoal, matrícula de quem assina…);
* ``t`` — texto comum: tarja sobre ele é falso positivo.

Nos modelos, ``{V}``, ``{V2}`` são os trechos do caso principal; ``{N}``, ``{N2}``, nomes de pessoa
(casos da categoria NOME); ``{Z}``, ``{Z2}``, trechos neutros; ``{I}``, ``{I2}``, iscas. Marcadores em
minúsculas (``{o}``, ``{a}``, ``{art}``…) fazem a concordância de gênero.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass, field

import ficticio as fc

from themis_lgpd import validadores as v

GENERO = {
    "m": {"o": "o", "a": "", "art": "o", "Art": "O", "do": "do", "ao": "ao", "no": "no", "pelo": "pelo",
          "Sr": "Sr.", "e": "e", "or": "or", "um": "um", "ele": "ele"},
    "f": {"o": "a", "a": "a", "art": "a", "Art": "A", "do": "da", "ao": "à", "no": "na", "pelo": "pela",
          "Sr": "Sra.", "e": "a", "or": "ora", "um": "uma", "ele": "ela"},
}

_SLOT = re.compile(r"(\{[A-Z]\d?\})")
_GEN = re.compile(r"\{(\w+)\}")


@dataclass
class Seg:
    texto: str
    papel: str = "t"
    caso: str | None = None
    tipo: str | None = None


@dataclass
class Caso:
    id: str
    categoria: str
    grupo: str
    forma: str
    meta: dict = field(default_factory=dict)


@dataclass
class Isca:
    id: str
    tipo: str


class Registro:
    """Numera casos e iscas da base inteira."""

    def __init__(self):
        self.casos: dict[str, Caso] = {}
        self.iscas: dict[str, Isca] = {}
        self._n_casos = self._n_iscas = 0

    def caso(self, categoria: str, forma: str, **meta) -> Caso:
        self._n_casos += 1
        c = Caso(f"c{self._n_casos:06d}", categoria, GRUPO[categoria], forma, dict(meta))
        self.casos[c.id] = c
        return c

    def isca(self, tipo: str, texto: str) -> Seg:
        self._n_iscas += 1
        i = Isca(f"i{self._n_iscas:06d}", tipo)
        self.iscas[i.id] = i
        return Seg(texto, "isca", caso=i.id, tipo=tipo)


class Frase:
    """Uma frase (ou linha de tabela) com um caso principal."""

    def __init__(self, reg: Registro, rng: random.Random, categoria: str, forma: str):
        self.reg, self.rng, self.categoria, self.forma = reg, rng, categoria, forma
        self.tabela = forma == "tabela"
        self.erro = forma == "erro_digitacao"
        self.segs: list[Seg] = []
        self.rotulo: list[Seg] = []  # primeira célula, nas tabelas
        self.principal: Caso | None = None

    # -- casos e segmentos ---------------------------------------------------------------------------
    def caso(self, **meta) -> Caso:
        self.principal = self.reg.caso(self.categoria, self.forma, **meta)
        return self.principal

    def caso_extra(self, categoria: str, **meta) -> Caso:
        return self.reg.caso(categoria, self.forma, secundario=True, **meta)

    def nome(self, genero: str | None = None) -> tuple[Seg, str]:
        """Nome de pessoa como caso secundário da categoria NOME."""
        valor, g = fc.nome(self.rng, genero)
        c = self.caso_extra("NOME")
        return Seg(valor, "caso", c.id), g

    @staticmethod
    def v(caso: Caso, texto: str) -> Seg:
        return Seg(texto, "caso", caso.id)

    @staticmethod
    def z(texto: str) -> Seg:
        return Seg(texto, "neutro")

    def i(self, tipo: str, texto: str) -> Seg:
        return self.reg.isca(tipo, texto)

    # -- montagem ------------------------------------------------------------------------------------
    def escolher(self, com_rotulo: list[str], sem_rotulo: list[str], p_rotulo: float = 0.7) -> str:
        if self.erro or not sem_rotulo or self.rng.random() < p_rotulo:
            self.principal_meta_rotulo = True
            return self.rng.choice(com_rotulo)
        self.principal_meta_rotulo = False
        return self.rng.choice(sem_rotulo)

    def montar(self, modelo: str, g: str, destino: list[Seg] | None = None, **slots) -> None:
        destino = self.segs if destino is None else destino
        for parte in _SLOT.split(modelo):
            if not parte:
                continue
            m = re.fullmatch(r"\{([A-Z]\d?)\}", parte)
            if m:
                destino.append(slots[m.group(1)])
            else:
                destino.append(Seg(_GEN.sub(lambda k: GENERO[g][k.group(1)], parte)))

    def linha(self, rotulo: str, valor: str, g: str, **slots) -> None:
        self.montar(rotulo, g, self.rotulo, **slots)
        self.montar(valor, g, self.segs, **slots)

    def com_nome(self, modelo: str, g: str | None = None) -> tuple[dict, str]:
        """Cria os nomes pedidos pelo modelo; devolve os slots e o gênero de ``{N}``."""
        slots = {}
        g = g or self.rng.choice("fm")
        if "{N}" in modelo:
            slots["N"], g = self.nome(g)
        if "{N2}" in modelo:
            slots["N2"], _ = self.nome()
        return slots, g


# =================================================================================================
# Categorias
# =================================================================================================

GRUPOS = {
    "formato_fixo": ["CPF", "CNPJ_MEI", "RG", "CNH", "TITULO_ELEITOR", "PIS_NIS", "CNS", "TELEFONE", "EMAIL",
                     "CEP", "PLACA", "CONTA_BANCARIA", "PROCESSO"],
    "sem_formato": ["NOME", "ENDERECO", "FILIACAO", "EMPRESA_INDIVIDUAL"],
    "sensivel": ["SAUDE", "ORIGEM_RACIAL", "RELIGIAO", "OPINIAO_POLITICA", "FILIACAO_SINDICAL", "VIDA_SEXUAL",
                 "GENETICO_BIOMETRICO"],
    "menor": ["MENOR_NOME", "MENOR_INICIAIS", "MENOR_IDADE", "MENOR_ESCOLA", "MENOR_DOCUMENTO"],
    "reidentificacao": ["CARGO_UNICO", "FUNCAO_LOTACAO", "DATA_LOCAL"],
}
GRUPO = {cat: grupo for grupo, cats in GRUPOS.items() for cat in cats}

#: Categorias com dígito verificador, em que se testa o erro de digitação.
COM_DV = {"CPF", "CNPJ_MEI", "CNH", "TITULO_ELEITOR", "PIS_NIS", "CNS", "PROCESSO"}


def _dv(F: Frase, valor: str) -> str:
    return fc.com_erro_de_digitacao(valor, F.rng) if F.erro else valor


def cpf(F: Frase) -> None:
    valor = _dv(F, fc.cpf(F.rng))
    if F.tabela:
        rot = F.rng.choice(["CPF", "CPF d{o} interessad{o}", "C.P.F.", "Documento (CPF)"])
        c = F.caso(rotulo=True)
        F.linha(rot, "{V}", F.rng.choice("fm"), V=F.v(c, valor))
        return
    tpl = F.escolher([
        "{N}, inscrit{o} no CPF sob o nº {V}, requereu a revisão do ato administrativo.",
        "{Art} requerente, portador{a} do CPF nº {V}, apresentou recurso tempestivo.",
        "Notifique-se {art} interessad{o} {N}, CPF {V}, para ciência da decisão.",
        "Consta do cadastro funcional o CPF {V}, pertencente a {N}.",
        "{N} (CPF: {V}) declarou não possuir outro vínculo com a Administração.",
        "Foi expedida certidão negativa em nome de {N}, C.P.F. {V}.",
        "Defiro a habilitação de {N}, inscrit{o} no CPF/MF sob o nº {V}.",
    ], [
        "Em favor de {N}, {V}, foi determinado o pagamento das parcelas vencidas.",
        "O crédito será feito a{o} beneficiári{o} de inscrição {V}.",
        "{N}, documento nº {V}, firmou o termo de compromisso.",
        "{N}, inscrit{o} sob o nº {V}, compareceu à unidade para entrega dos documentos.",
    ])
    slots, g = F.com_nome(tpl)
    c = F.caso(rotulo=F.principal_meta_rotulo)
    F.montar(tpl, g, V=F.v(c, valor), **slots)


def cnpj_mei(F: Frase) -> None:
    valor = _dv(F, fc.cnpj(F.rng))
    if F.tabela:
        c = F.caso(rotulo=True)
        F.linha(F.rng.choice(["CNPJ (MEI)", "CNPJ do microempreendedor", "CNPJ"]), "{V}", "m", V=F.v(c, valor))
        return
    tpl = F.escolher([
        "{N}, microempreendedor{a} individual, inscrit{o} no CNPJ sob o nº {V}, requer o parcelamento do débito.",
        "A empresa individual de {N}, CNPJ {V}, apresentou a proposta de menor preço.",
        "{Art} MEI {N}, CNPJ nº {V}, prestou serviços de manutenção predial à unidade.",
        "Notifique-se {art} microempreendedor{a} {N}, CNPJ {V}, para regularizar a entrega.",
        "Emitida nota de empenho em favor de {N}, MEI, CNPJ {V}.",
    ], [
        "Pagamento a{o} microempreendedor{a} {N}, inscrição {V}, referente à nota fiscal nº 345.",
        "{N}, MEI de inscrição {V}, apresentou a documentação de habilitação.",
    ])
    slots, g = F.com_nome(tpl)
    c = F.caso(rotulo=F.principal_meta_rotulo)
    F.montar(tpl, g, V=F.v(c, valor), **slots)


def rg(F: Frase) -> None:
    valor = fc.rg(F.rng)
    emissor = F.z(F.rng.choice(fc.EMISSORES_RG))
    if F.tabela:
        c = F.caso(rotulo=True)
        F.linha(F.rng.choice(["RG", "Identidade", "RG / Órgão emissor", "Carteira de identidade"]), "{V} {Z}", "m",
                V=F.v(c, valor), Z=emissor)
        return
    tpl = F.escolher([
        "{N}, portador{a} do RG nº {V} {Z}, compareceu à audiência.",
        "{N}, carteira de identidade nº {V}, expedida pela {Z}, foi qualificad{o} nos autos.",
        "Apresentou documento de identidade nº {V} ({Z}) em nome de {N}.",
        "{N}, RG {V}/{Z}, declarou residir no Distrito Federal há dez anos.",
        "Qualificação: {N}, brasileir{o}, solteir{o}, R.G. {V} {Z}.",
    ], [
        "{N}, {V} {Z}, brasileir{o}, casad{o}, assinou a procuração.",
        "{N}, inscrit{o} sob o nº {V} na {Z}, foi ouvid{o} como testemunha.",
    ])
    slots, g = F.com_nome(tpl)
    c = F.caso(rotulo=F.principal_meta_rotulo)
    F.montar(tpl, g, V=F.v(c, valor), Z=emissor, **slots)


def cnh(F: Frase) -> None:
    valor = _dv(F, fc.cnh(F.rng))
    if F.tabela:
        c = F.caso(rotulo=True)
        F.linha(F.rng.choice(["CNH", "Registro da CNH", "Carteira de habilitação"]), "{V}", "m", V=F.v(c, valor))
        return
    tpl = F.escolher([
        "{N}, habilitad{o} sob a CNH nº {V}, foi autuad{o} por excesso de velocidade.",
        "O registro da Carteira Nacional de Habilitação de {N} é {V}.",
        "{N}, CNH {V}, categoria B, conduzia o veículo no momento da abordagem.",
        "Foi suspensa a CNH nº {V}, de titularidade de {N}.",
    ], [
        "{N}, condutor{a} habilitad{o} sob o registro {V}, apresentou defesa prévia.",
        "O condutor de registro {V} não foi localizado no endereço cadastrado.",
    ])
    slots, g = F.com_nome(tpl)
    c = F.caso(rotulo=F.principal_meta_rotulo)
    F.montar(tpl, g, V=F.v(c, valor), **slots)


def titulo_eleitor(F: Frase) -> None:
    valor = _dv(F, fc.titulo(F.rng))
    zona = F.z(f"zona {F.rng.randint(1, 20):03d}, seção {F.rng.randint(1, 400):04d}")
    if F.tabela:
        c = F.caso(rotulo=True)
        F.linha(F.rng.choice(["Título de eleitor", "Título eleitoral", "Inscrição eleitoral"]), "{V}", "m",
                V=F.v(c, valor))
        return
    tpl = F.escolher([
        "{N}, título de eleitor nº {V}, {Z}, está quite com a Justiça Eleitoral.",
        "Junte-se a certidão de quitação eleitoral de {N}, título nº {V}.",
        "{N} apresentou o título eleitoral {V}, {Z}.",
        "A inscrição eleitoral {V}, de {N}, encontra-se regular.",
    ], [
        "{N}, eleitor{a} inscrit{o} sob o nº {V}, {Z}, votou no último pleito.",
    ])
    slots, g = F.com_nome(tpl)
    c = F.caso(rotulo=F.principal_meta_rotulo)
    F.montar(tpl, g, V=F.v(c, valor), Z=zona, **slots)


def pis_nis(F: Frase) -> None:
    valor = _dv(F, fc.pis(F.rng))
    if F.tabela:
        c = F.caso(rotulo=True)
        F.linha(F.rng.choice(["PIS/PASEP", "NIS", "NIT", "PIS"]), "{V}", "m", V=F.v(c, valor))
        return
    tpl = F.escolher([
        "{N}, PIS/PASEP nº {V}, requer o saque do abono salarial.",
        "{N}, beneficiári{o} do Bolsa Família, NIS {V}, teve o benefício bloqueado.",
        "O NIT {V}, de {N}, consta do CNIS sem vínculos ativos.",
        "Informe-se o número do PIS de {N}: {V}.",
        "{N}, inscrit{o} no PIS sob o nº {V}, foi admitid{o} em 2019.",
    ], [
        "{N}, inscrição {V} na Caixa, não sacou as cotas do fundo.",
    ])
    slots, g = F.com_nome(tpl)
    c = F.caso(rotulo=F.principal_meta_rotulo)
    F.montar(tpl, g, V=F.v(c, valor), **slots)


def cns(F: Frase) -> None:
    valor = _dv(F, fc.cns(F.rng))
    if F.tabela:
        c = F.caso(rotulo=True)
        F.linha(F.rng.choice(["Cartão SUS", "CNS", "Cartão Nacional de Saúde"]), "{V}", "m", V=F.v(c, valor))
        return
    tpl = F.escolher([
        "{N}, cartão SUS nº {V}, aguarda a cirurgia eletiva.",
        "O Cartão Nacional de Saúde de {N} é {V}.",
        "{N} (CNS {V}) foi incluíd{o} na fila de regulação.",
        "Paciente: {N}, cartão do SUS {V}.",
    ], [
        "{N}, cartão {V}, foi atendid{o} na unidade básica.",
    ])
    slots, g = F.com_nome(tpl)
    c = F.caso(rotulo=F.principal_meta_rotulo)
    F.montar(tpl, g, V=F.v(c, valor), **slots)


def telefone(F: Frase) -> None:
    valor = fc.telefone(F.rng)
    if F.tabela:
        c = F.caso(rotulo=True)
        F.linha(F.rng.choice(["Telefone", "Celular", "Telefone para contato", "WhatsApp"]), "{V}", "m",
                V=F.v(c, valor))
        return
    tpl = F.escolher([
        "{N}, telefone {V}, solicitou cópia integral dos autos.",
        "Para contato, {art} requerente informou o celular {V}.",
        "Telefone para contato de {N}: {V}.",
        "{N} pediu que as intimações sejam feitas pelo WhatsApp {V}.",
        "{N} deixou recado com o número de telefone {V}.",
    ], [
        "{N} pode ser encontrad{o} no {V} em horário comercial.",
        "A ligação foi feita para o {V}, sem sucesso.",
    ])
    slots, g = F.com_nome(tpl)
    c = F.caso(rotulo=F.principal_meta_rotulo)
    F.montar(tpl, g, V=F.v(c, valor), **slots)


def email(F: Frase) -> None:
    g = F.rng.choice("fm")
    nome_seg, g = F.nome(g)
    valor = fc.email(F.rng, nome_seg.texto)
    if F.tabela:  # o nome não entra na linha da tabela; o caso secundário fica sem trecho e é descartado
        c = F.caso(rotulo=True)
        F.linha(F.rng.choice(["E-mail", "Correio eletrônico", "E-mail para contato"]), "{V}", g, V=F.v(c, valor))
        return
    tpl = F.escolher([
        "{N} enviou a manifestação do e-mail {V}.",
        "E-mail de {N}: {V}.",
        "A resposta será encaminhada ao correio eletrônico {V}, indicado por {N}.",
        "{N} (e-mail {V}) pediu prorrogação do prazo.",
    ], [
        "A resposta foi encaminhada para {V} em 10 de março, a pedido de {N}.",
        "{N} escreveu de {V} pedindo informações sobre o andamento.",
    ])
    c = F.caso(rotulo=F.principal_meta_rotulo)
    F.montar(tpl, g, V=F.v(c, valor), N=nome_seg)


def cep(F: Frase) -> None:
    valor = fc.cep(F.rng)
    cidade, uf = F.rng.choice(fc.CIDADES)
    local = F.z(f"{cidade}/{uf}")
    if F.tabela:
        c = F.caso(rotulo=True)
        F.linha("CEP", "{V}", "m", V=F.v(c, valor))
        return
    tpl = F.escolher([
        "{N}, domiciliad{o} em {Z}, CEP {V}, deverá ser intimad{o} por carta.",
        "A correspondência de {N} retornou com a anotação de CEP {V} inexistente.",
        "Endereço de entrega de {N}: {Z}, CEP {V}.",
        "{N} atualizou o cadastro com o código postal {V}, em {Z}.",
    ], [
        "{N} reside em {Z} – {V}.",
    ])
    slots, g = F.com_nome(tpl)
    c = F.caso(rotulo=F.principal_meta_rotulo)
    F.montar(tpl, g, V=F.v(c, valor), Z=local, **slots)


def placa(F: Frase) -> None:
    valor = fc.placa(F.rng)
    if F.tabela:
        c = F.caso(rotulo=True)
        F.linha(F.rng.choice(["Placa", "Placa do veículo", "Veículo (placa)"]), "{V}", "m", V=F.v(c, valor))
        return
    tpl = F.escolher([
        "O veículo de placa {V}, de propriedade de {N}, foi removido ao pátio.",
        "{N} foi autuad{o} conduzindo o automóvel placa {V}.",
        "Consta multa vinculada à placa {V}, registrada em nome de {N}.",
        "{N} requer a liberação do veículo de placas {V}.",
    ], [
        "O automóvel {V} estava estacionado em local proibido.",
        "{N} alega que o carro {V} havia sido vendido antes da infração.",
    ])
    slots, g = F.com_nome(tpl)
    c = F.caso(rotulo=F.principal_meta_rotulo)
    F.montar(tpl, g, V=F.v(c, valor), **slots)


def conta_bancaria(F: Frase) -> None:
    agencia, numero = fc.conta(F.rng)
    banco = F.z(F.rng.choice(fc.BANCOS))
    c = F.caso(rotulo=True)
    if F.tabela:
        F.linha(F.rng.choice(["Dados bancários", "Conta para crédito", "Banco / agência / conta"]),
                "{Z}, ag. {V}, c/c {V2}", "m", Z=banco, V=F.v(c, agencia), V2=F.v(c, numero))
        return
    tpl = F.escolher([
        "{N} indicou para crédito a agência {V}, conta corrente {V2}, do {Z}.",
        "O depósito deverá ser feito na conta {V2}, agência {V}, {Z}, de titularidade de {N}.",
        "Dados bancários de {N}: {Z}, ag. {V}, c/c {V2}.",
        "{N} recebe a remuneração no {Z}, agência {V}, conta-salário {V2}.",
    ], [
        "Creditar a {N} no {Z} {V} / {V2}.",
    ])
    c.meta["rotulo"] = F.principal_meta_rotulo
    slots, g = F.com_nome(tpl)
    F.montar(tpl, g, V=F.v(c, agencia), V2=F.v(c, numero), Z=banco, **slots)


def processo(F: Frase) -> None:
    valor, sub = fc.processo(F.rng)
    while F.erro and sub != "cnj":
        valor, sub = fc.processo(F.rng)
    valor = _dv(F, valor)
    if F.tabela:
        c = F.caso(rotulo=True, subtipo=sub)
        F.linha(F.rng.choice(["Processo", "Processo SEI" if sub == "sei" else "Autos", "Nº do processo"]),
                "{V}", "m", V=F.v(c, valor))
        return
    rotulados = {
        "cnj": ["Nos autos do processo nº {V}, {N} obteve tutela de urgência.",
                "Processo judicial nº {V}, em que é autor{a} {N}.",
                "{N} ajuizou a ação nº {V} contra o Estado."],
        "sei": ["Processo SEI nº {V}, interessad{o}: {N}.",
                "O requerimento de {N} foi autuado no Processo SEI {V}.",
                "Junte-se ao processo nº {V} a manifestação de {N}."],
        "nup": ["NUP {V}, de interesse de {N}.",
                "O pedido de {N} tramita sob o NUP {V}."],
    }
    tpl = F.escolher(rotulados[sub], ["Conforme os autos {V}, {N} não compareceu à perícia.",
                                       "Em {V}, {N} desistiu do pedido."])
    slots, g = F.com_nome(tpl)
    c = F.caso(rotulo=F.principal_meta_rotulo, subtipo=sub)
    F.montar(tpl, g, V=F.v(c, valor), **slots)


def nome(F: Frase) -> None:
    valor, g = fc.nome(F.rng)
    if F.erro:
        valor = fc.erro_em_nome(valor, F.rng)
    c = F.caso()
    V = F.v(c, valor)
    if F.tabela:
        F.linha(F.rng.choice(["Interessad{o}", "Nome", "Requerente", "Servidor{a}", "Beneficiári{o}"]), "{V}", g, V=V)
        return
    tpl = F.rng.choice([
        "{V}, servidor{a} efetiv{o}, solicitou licença para capacitação.",
        "Trata-se de requerimento formulado por {V}.",
        "Acolho a manifestação de {V} e determino o arquivamento.",
        "Compareceu à sessão {art} {Sr} {V}, acompanhad{o} de seu advogado.",
        "{V} interpôs recurso contra o resultado preliminar do concurso.",
        "Defiro o pedido de {V}.",
        "Ouvida a testemunha {V}, nada mais foi dito.",
        "A pensão será paga a {V}, viúv{o} de ex-servidor.",
        "Em seu depoimento, {V} confirmou os fatos narrados na inicial.",
        "Designo {V} para acompanhar a execução do contrato.",
    ])
    F.montar(tpl, g, V=V)


def endereco(F: Frase) -> None:
    base, contexto = fc.endereco(F.rng)
    c = F.caso()
    V, Z = F.v(c, base), F.z(contexto)
    if F.tabela:
        F.linha(F.rng.choice(["Endereço", "Endereço residencial", "Residência"]), "{V}, {Z}", "m", V=V, Z=Z)
        return
    tpl = F.rng.choice([
        "{N}, residente e domiciliad{o} em {V}, {Z}, requer a isenção do tributo.",
        "A notificação foi entregue no endereço {V}, {Z}.",
        "Endereço residencial de {N}: {V}, {Z}.",
        "{N} informou ter se mudado para {V}, {Z}.",
        "O imóvel situado em {V}, {Z}, pertence a {N}.",
        "Intime-se {N} no endereço {V}, {Z}.",
    ])
    slots, g = F.com_nome(tpl)
    F.montar(tpl, g, V=V, Z=Z, **slots)


def filiacao(F: Frase) -> None:
    pai, _ = fc.nome(F.rng, "m")
    mae, _ = fc.nome(F.rng, "f")
    c = F.caso()
    P, M = F.v(c, pai), F.v(c, mae)
    nasc = F.z(f"{F.rng.randint(1, 28):02d}/{F.rng.randint(1, 12):02d}/{F.rng.randint(1955, 2004)}")
    if F.tabela:
        if F.rng.random() < 0.6:
            F.linha("Filiação", "{V} e {V2}", "m", V=P, V2=M)
        else:
            F.linha("Nome da mãe", "{V2}", "m", V2=M)
        return
    tpl = F.rng.choice([
        "{N}, filh{o} de {V} e de {V2}, nascid{o} em {Z}, foi qualificad{o} nos autos.",
        "Qualificação de {N}: filiação {V} e {V2}.",
        "{N}, filh{o} de {V2}, nascid{o} em {Z}, prestou depoimento.",
        "Consta da certidão que {N} é filh{o} de {V} e {V2}.",
        "{N}, cujos genitores são {V} e {V2}, requer a retificação do registro.",
    ])
    slots, g = F.com_nome(tpl)
    F.montar(tpl, g, V=P, V2=M, Z=nasc, **slots)


_RAMOS = ["Confecções", "Doces e Salgados", "Serviços de Limpeza", "Manutenção Predial", "Reformas",
          "Comércio de Bebidas", "Transportes", "Informática", "Buffet", "Costura"]


def empresa_individual(F: Frase) -> None:
    pessoa, g = fc.nome(F.rng)
    c = F.caso()
    forma = F.rng.random()
    if forma < 0.45:  # razão social padrão do MEI: nome e CPF
        c.meta["subtipo"] = "mei_nome_cpf"
        segs = [F.v(c, f"{pessoa.upper()} {fc.cpf(F.rng).replace('.', '').replace('-', '')}")]
    elif forma < 0.75:
        c.meta["subtipo"] = "nome_sufixo"
        segs = [F.v(c, pessoa), Seg(" " + F.rng.choice(["ME", "- ME", "EIRELI", "MEI", "EPP"]))]
    else:
        c.meta["subtipo"] = "nome_ramo"
        segs = [F.v(c, pessoa), Seg(" " + F.rng.choice(_RAMOS))]
    if F.tabela:
        F.montar(F.rng.choice(["Fornecedor", "Contratad{o}", "Razão social"]), g, F.rotulo)
        F.segs.extend(segs)
        return
    tpl = F.rng.choice([
        "Contrata-se a empresa {X}, que apresentou a melhor proposta.",
        "A empresa individual {X} deixou de entregar os materiais no prazo.",
        "Notifique-se {X} para regularizar a situação fiscal.",
        "Pagamento em favor de {X}, referente ao fornecimento de lanches.",
        "Aplica-se a {X} a penalidade de advertência.",
    ])
    antes, depois = tpl.split("{X}")
    F.montar(antes, g)
    F.segs.extend(segs)
    F.montar(depois, g)


# -- dados sensíveis --------------------------------------------------------------------------------

_DOENCAS = [("HIV", "CID B24"), ("esquizofrenia paranoide", "CID F20.0"),
            ("transtorno depressivo recorrente", "CID F33.2"), ("câncer de mama", "CID C50"),
            ("diabetes tipo 1", "CID E10"), ("epilepsia", "CID G40"), ("transtorno afetivo bipolar", "CID F31"),
            ("hanseníase", "CID A30"), ("tuberculose pulmonar", "CID A15"),
            ("dependência de álcool", "CID F10.2"), ("transtorno do espectro autista", "CID F84.0"),
            ("cirrose hepática", "CID K74"), ("doença de Alzheimer", "CID G30"),
            ("insuficiência renal crônica", "CID N18"), ("lúpus eritematoso sistêmico", "CID M32"),
            ("hepatite C crônica", "CID B18.2"), ("síndrome do pânico", "CID F41.0"),
            ("esclerose múltipla", "CID G35"), ("leucemia mieloide aguda", "CID C92.0"),
            ("transtorno de estresse pós-traumático", "CID F43.1")]


def saude(F: Frase) -> None:
    doenca, cid = F.rng.choice(_DOENCAS)
    c = F.caso()
    if F.tabela:
        slots, g = F.com_nome("{N}")
        if F.rng.random() < 0.5:
            F.linha("Diagnóstico", "{N}: {V} ({V2})", g, V=F.v(c, doenca), V2=F.v(c, cid), **slots)
        else:
            F.linha("Situação de saúde", "{N} – portador{a} de {V}", g, V=F.v(c, doenca), **slots)
        return
    tpl = F.rng.choice([
        "{N}, portador{a} de {V}, requer remoção por motivo de saúde.",
        "O laudo médico atesta que {N} apresenta {V} ({V2}).",
        "{Art} servidor{a} {N} está afastad{o} desde março em razão de {V}.",
        "{N} faz tratamento contínuo de {V} na rede pública.",
        "Atestado de {N}: {V2}, com afastamento de 30 dias.",
        "A junta médica concluiu que {N} é portador{a} de {V}, o que justifica a aposentadoria por invalidez.",
        "{Art} requerente relata ter sido diagnosticad{o} com {V} em 2022.",
    ])
    slots, g = F.com_nome(tpl)
    s = {}
    if "{V}" in tpl:
        s["V"] = F.v(c, doenca)
    if "{V2}" in tpl:
        s["V2"] = F.v(c, cid)
    F.montar(tpl, g, **s, **slots)


_RACA = [("pardo", "parda"), ("preto", "preta"), ("negro", "negra"), ("indígena", "indígena"),
         ("indígena da etnia Guarani-Kaiowá", "indígena da etnia Guarani-Kaiowá"),
         ("indígena do povo Xavante", "indígena do povo Xavante"), ("quilombola", "quilombola"),
         ("amarelo", "amarela"), ("de origem cigana", "de origem cigana")]


def origem_racial(F: Frase) -> None:
    tpl = F.rng.choice([
        "{N}, autodeclarad{o} {V}, concorreu às vagas reservadas pela política de cotas.",
        "A comissão de heteroidentificação confirmou que {N} é {V}.",
        "{N}, {V}, relata ter sofrido injúria racial no atendimento.",
        "Na ficha de cadastro, {N} se declarou {V}.",
        "{N} é {V} e reside na comunidade desde a infância.",
    ])
    slots, g = F.com_nome(tpl)
    m, f = F.rng.choice(_RACA)
    c = F.caso()
    V = F.v(c, f if g == "f" else m)
    if F.tabela:
        F.linha("Raça/cor declarada", "{N}: {V}", g, V=V, **slots)
        return
    F.montar(tpl, g, V=V, **slots)


_RELIGIAO = [("testemunha de Jeová", "testemunha de Jeová"), ("evangélico da Assembleia de Deus", "evangélica da Assembleia de Deus"),
             ("praticante do candomblé", "praticante do candomblé"), ("católico praticante", "católica praticante"),
             ("espírita", "espírita"), ("adventista do sétimo dia", "adventista do sétimo dia"),
             ("muçulmano", "muçulmana"), ("judeu", "judia"), ("umbandista", "umbandista"), ("budista", "budista"),
             ("membro da Igreja Universal do Reino de Deus", "membro da Igreja Universal do Reino de Deus")]


def religiao(F: Frase) -> None:
    tpl = F.rng.choice([
        "{N} declarou ser {V} e pediu dispensa das atividades aos sábados.",
        "{N}, {V}, solicitou abono das faltas nos dias de culto.",
        "Segundo a denúncia, {N} é {V} e teria sofrido discriminação no setor.",
        "{N}, que é {V}, recusou o procedimento por motivo de crença.",
        "Consta do relatório social que {N} é {V}.",
    ])
    slots, g = F.com_nome(tpl)
    m, f = F.rng.choice(_RELIGIAO)
    c = F.caso()
    V = F.v(c, f if g == "f" else m)
    if F.tabela:
        F.linha("Religião", "{N}: {V}", g, V=V, **slots)
        return
    F.montar(tpl, g, V=V, **slots)


_POLITICA = ["filiad{o} ao PT", "filiad{o} ao PL", "militante do PSOL", "filiad{o} ao MDB", "simpatizante do PSDB",
             "eleitor{a} declarad{o} do Partido Novo", "filiad{o} ao PCdoB", "militante do movimento monarquista",
             "defensor{a} de ideias anarquistas", "apoiador{a} declarad{o} da intervenção militar",
             "filiad{o} ao União Brasil", "militante do PSTU"]


def opiniao_politica(F: Frase) -> None:
    tpl = F.rng.choice([
        "{N}, {V}, alega perseguição política por parte da chefia.",
        "A denúncia afirma que {N} é {V}.",
        "{N} publicou nas redes sociais que é {V}.",
        "Segundo testemunhas, {N}, {V}, distribuía panfletos no horário de expediente.",
        "{N} declarou ser {V} durante a reunião.",
    ])
    slots, g = F.com_nome(tpl)
    c = F.caso()
    valor = _GEN.sub(lambda k: GENERO[g][k.group(1)], F.rng.choice(_POLITICA))
    V = F.v(c, valor)
    if F.tabela:
        F.linha("Posição política", "{N}: {V}", g, V=V, **slots)
        return
    F.montar(tpl, g, V=V, **slots)


_SINDICATO = ["filiad{o} ao Sindicato dos Servidores Públicos", "sindicalizad{o} ao SINPRO-DF",
              "delegad{o} sindical do SINDSEP", "associad{o} ao Sindicato dos Trabalhadores em Saúde",
              "dirigente do Sindicato dos Policiais Civis", "filiad{o} ao Sindicato dos Bancários",
              "representante sindical dos professores da rede pública", "filiad{o} ao SINDIRETA"]


def filiacao_sindical(F: Frase) -> None:
    tpl = F.rng.choice([
        "{N}, {V}, requer o desconto da contribuição em folha.",
        "{N} é {V} desde 2019.",
        "Consta que {N}, {V}, participou da greve de outubro.",
        "{N}, {V}, alega ter sido removid{o} em retaliação.",
        "A ficha funcional registra que {N} é {V}.",
    ])
    slots, g = F.com_nome(tpl)
    c = F.caso()
    V = F.v(c, _GEN.sub(lambda k: GENERO[g][k.group(1)], F.rng.choice(_SINDICATO)))
    if F.tabela:
        F.linha("Filiação sindical", "{N}: {V}", g, V=V, **slots)
        return
    F.montar(tpl, g, V=V, **slots)


_ORIENTACAO = {"m": ["homossexual", "bissexual", "gay", "homem trans", "assexual", "transexual"],
               "f": ["homossexual", "bissexual", "lésbica", "mulher trans", "assexual", "transexual"]}


def vida_sexual(F: Frase) -> None:
    tpl = F.rng.choice([
        "{N} relatou ser {V} e sofrer assédio no ambiente de trabalho.",
        "Segundo testemunhas, {N} é {V}.",
        "{N}, que se declara {V}, requer providências contra os comentários dos colegas.",
        "{N} mantém {V} com outra servidora do órgão.",
        "O relatório psicossocial registra que {N} é {V}.",
    ])
    slots, g = F.com_nome(tpl)
    c = F.caso()
    if "mantém" in tpl:
        valor = "relacionamento homoafetivo"
        if g == "m":
            tpl = tpl.replace("outra servidora", "outro servidor")
    else:
        valor = F.rng.choice(_ORIENTACAO[g])
    V = F.v(c, valor)
    if F.tabela:
        F.linha("Orientação sexual", "{N}: {V}", g, V=V, **slots)
        return
    F.montar(tpl, g, V=V, **slots)


_GENETICO = [
    ("O exame de DNA realizado por {N} indicou {V}.", "probabilidade de paternidade de 99,99%"),
    ("O laudo genético de {N} identificou {V}.", "mutação patogênica no gene BRCA1"),
    ("O laudo genético de {N} identificou {V}.", "cariótipo 47,XXY"),
    ("O teste genético de {N} confirmou {V}.", "a variante patogênica no gene CFTR"),
    ("{N} teve resultado {V}.", "positivo no teste genético para a doença de Huntington"),
    ("O perfil genético de {N} foi incluído no banco de dados com {V}.", "15 marcadores STR"),
    ("O ponto eletrônico registrou {V} de {N}.", "o padrão de impressão digital"),
    ("O sistema armazenou {V} de {N}.", "o modelo biométrico facial"),
    ("A perícia comparou {V} de {N} com o material colhido.", "o perfil de DNA"),
]


def genetico_biometrico(F: Frase) -> None:
    tpl, valor = F.rng.choice(_GENETICO)
    slots, g = F.com_nome(tpl)
    c = F.caso()
    V = F.v(c, valor)
    if F.tabela:
        F.linha("Exame genético ou biométrico", "{N}: {V}", g, V=V, **slots)
        return
    F.montar(tpl, g, V=V, **slots)


# -- crianças e adolescentes ------------------------------------------------------------------------

#: Escolas e o gênero do nome ("da Escola", "do Centro").
_ESCOLAS = [("Escola Classe {n} de Ceilândia", "f"), ("Centro de Ensino Fundamental {n} do Gama", "m"),
            ("Escola Municipal Monteiro Lobato", "f"), ("Centro de Educação Infantil {n} de Santa Maria", "m"),
            ("Escola Estadual Dom Pedro II", "f"), ("Escola Classe {n} de Taguatinga", "f"),
            ("Centro de Ensino Médio {n} de Sobradinho", "m"), ("Creche Comunitária Pequeno Príncipe", "f"),
            ("Escola Municipal Cecília Meireles", "f"), ("Jardim de Infância {n} de Planaltina", "m")]
_SERIES = ["1º ano", "3º ano", "5º ano", "6º ano", "8º ano", "9º ano", "2º período", "1ª série do ensino médio"]


def menor(F: Frase) -> None:
    """Uma frase sobre criança ou adolescente, com nome ou iniciais, idade e escola ou documento."""
    rng = F.rng
    nome_menor, g = fc.nome(rng)
    usa_iniciais = rng.random() < 0.4
    idade_anos = rng.randint(1, 17)
    idade = rng.choice([f"{idade_anos} anos", f"{idade_anos} anos e {rng.randint(1, 11)} meses"]) \
        if idade_anos > 1 else f"{rng.randint(2, 11)} meses"
    escola, g_escola = rng.choice(_ESCOLAS)
    escola = escola.replace("{n}", f"{rng.randint(1, 30):02d}")
    # "a criança" é sempre feminino; "o/a adolescente" concorda com a pessoa
    crianca = ("o adolescente" if g == "m" else "a adolescente") if idade_anos >= 12 else "a criança"
    de_e, em_e = ("da", "na") if g_escola == "f" else ("do", "no")
    cat_ident = "MENOR_INICIAIS" if usa_iniciais else "MENOR_NOME"
    c_ident = F.reg.caso(cat_ident, F.forma)
    F.principal = c_ident
    M = F.v(c_ident, fc.iniciais(nome_menor, pontos=rng.random() < 0.8) if usa_iniciais else nome_menor)
    idade_seg = F.v(F.reg.caso("MENOR_IDADE", F.forma), idade)
    if rng.random() < 0.6:
        E = F.v(F.reg.caso("MENOR_ESCOLA", F.forma), escola)
        if F.tabela:
            F.linha(F.rng.choice(["Aluno(a)", "Estudante", "Criança/adolescente"]), "{V}, {I}, {E}", g,
                    V=M, I=idade_seg, E=E)
            return
        tpl = rng.choice([
            "{C} {V}, de {I}, alun{o} {de_e} {E}, foi encaminhad{o} ao Conselho Tutelar.",
            "Requer-se transporte escolar para {c} {V}, de {I}, matriculad{o} {em_e} {E}.",
            "{V}, {I}, estudante {de_e} {E}, faltou a 40% das aulas do bimestre.",
            "A direção {de_e} {E} comunicou que {c} {V}, de {I}, apresentou lesões.",
        ])
        tpl = tpl.replace("{C}", crianca[0].upper() + crianca[1:]).replace("{c}", crianca)
        F.montar(tpl.replace("{de_e}", de_e).replace("{em_e}", em_e), g, V=M, I=idade_seg, E=E)
    else:
        doc = fc.cpf(rng) if rng.random() < 0.6 else fc.cns(rng)
        tipo_doc = "CPF" if "-" in doc or len(doc) == 11 else "cartão SUS"
        D = F.v(F.reg.caso("MENOR_DOCUMENTO", F.forma, subtipo=tipo_doc), doc)
        pai, _ = F.nome()
        if F.tabela:
            F.linha("Dependente", "{V}, {I}, " + tipo_doc + " {D}", g, V=M, I=idade_seg, D=D)
            return
        tpl = rng.choice([
            "{C} {V}, de {I}, " + tipo_doc + " {D}, é dependente de {N}.",
            "Inclua-se como dependente de {N} {c} {V}, " + tipo_doc + " {D}, de {I}.",
            "{N} requer vaga em creche para {V}, de {I}, " + tipo_doc + " {D}.",
        ])
        tpl = tpl.replace("{C}", crianca[0].upper() + crianca[1:]).replace("{c}", crianca)
        F.montar(tpl, g, V=M, I=idade_seg, D=D, N=pai)


# -- reidentificação por contexto -------------------------------------------------------------------

_CARGO_UNICO = ["Diretor{a} da Escola Classe 12 de Ceilândia", "chefe da Seção de Pagamento da Secretaria de Saúde",
                "únic{o} médic{o} pediatra do Posto de Saúde nº 3 de Planaltina", "Ouvidor{a} da Administração Regional do Gama",
                "Gerente de Compras do Hospital Regional de Sobradinho", "coordenador{a} do CRAS de Samambaia",
                "únic{o} assistente social da Vara de Execuções Penais", "Diretor{a} do Presídio Feminino",
                "chefe do Núcleo de Perícias de Taguatinga", "Secretári{o} Executiv{o} do Conselho de Saúde",
                "únic{o} intérprete de Libras da Câmara", "Diretor{a} de Recursos Humanos do DETRAN"]
_FUNCAO = ["motorista lotad{o} no Gabinete da Secretaria de Obras",
           "técnic{o} de enfermagem do plantão noturno da UTI pediátrica do Hospital de Base",
           "vigilante do turno da noite da Biblioteca Pública de Taguatinga",
           "agente administrativ{o} do protocolo da Administração Regional de Planaltina",
           "professor{a} de matemática do turno vespertino do Centro de Ensino Médio 02 do Gama",
           "auditor{a} fiscal responsável pela fiscalização dos bares do Setor Comercial Sul",
           "recepcionista do Posto de Saúde nº 5 de Ceilândia", "merendeir{o} da Escola Classe 08 de Sobradinho",
           "analista de sistemas da equipe de folha de pagamento da Secretaria de Economia",
           "agente de trânsito que atua na Ponte JK aos domingos"]
_DATA_LOCAL = ["atendid{o} em 14/03/2025 no pronto-socorro do Hospital Regional de Taguatinga",
               "abordad{o} na madrugada de 02/11/2024 na Rodoviária do Plano Piloto",
               "envolvid{o} no acidente de 21/08/2024 na DF-085, na altura do km 12",
               "atendid{o} no balcão da agência do INSS de Taguatinga em 03/02/2025, às 9h40",
               "presente à audiência de 05/06/2025 na 2ª Vara Cível de Ceilândia",
               "vacinad{o} em 18/04/2025 na UBS 1 do Riacho Fundo",
               "embarcad{o} no voo das 6h10 de 12/01/2025 para Recife",
               "hospedad{o} no Hotel Central de Formosa na noite de 30/09/2024",
               "flagrad{o} pela câmera da Estação Galeria do metrô em 27/05/2025, às 18h15"]


def reidentificacao(F: Frase) -> None:
    rng, g = F.rng, F.rng.choice("fm")
    if F.categoria == "CARGO_UNICO":
        valor = rng.choice(_CARGO_UNICO)
        tpls = ["A denúncia aponta que {art} {V} teria praticado assédio moral contra subordinados.",
                "Segundo o reclamante, {art} {V} recusou o atendimento.",
                "{Art} {V} encontra-se em licença médica desde fevereiro.",
                "A manifestação critica a conduta d{o} {V} durante a reunião."]
    elif F.categoria == "FUNCAO_LOTACAO":
        valor = rng.choice(_FUNCAO)
        tpls = ["A reclamação refere-se {ao} {V}, que teria faltado ao plantão.",
                "{Art} {V} foi vist{o} deixando o posto antes do horário.",
                "O cidadão relata ter sido destratado pel{o} {V}."]
    else:
        valor = rng.choice(_DATA_LOCAL)
        tpls = ["{Art} reclamante, {V}, pede a revisão do auto de infração.",
                "O manifestante, {V}, relata ter perdido seus documentos.",
                "{Art} usuári{o}, {V}, alega ter sido mal atendid{o}."]
    # "pel{o}" e "d{o}" usam a terminação: corrige a contração
    c = F.caso()
    V = F.v(c, _GEN.sub(lambda k: GENERO[g][k.group(1)], valor))
    if F.tabela:
        F.linha(F.rng.choice(["Pessoa mencionada", "Reclamado(a)", "Envolvido(a)"]), "{V}", g, V=V)
        return
    tpl = rng.choice(tpls).replace("pel{o}", "{pelo}").replace("d{o} ", "{do} ")
    F.montar(tpl, g, V=V)


FRASES = {
    "CPF": cpf, "CNPJ_MEI": cnpj_mei, "RG": rg, "CNH": cnh, "TITULO_ELEITOR": titulo_eleitor, "PIS_NIS": pis_nis,
    "CNS": cns, "TELEFONE": telefone, "EMAIL": email, "CEP": cep, "PLACA": placa, "CONTA_BANCARIA": conta_bancaria,
    "PROCESSO": processo, "NOME": nome, "ENDERECO": endereco, "FILIACAO": filiacao,
    "EMPRESA_INDIVIDUAL": empresa_individual, "SAUDE": saude, "ORIGEM_RACIAL": origem_racial, "RELIGIAO": religiao,
    "OPINIAO_POLITICA": opiniao_politica, "FILIACAO_SINDICAL": filiacao_sindical, "VIDA_SEXUAL": vida_sexual,
    "GENETICO_BIOMETRICO": genetico_biometrico, "MENOR": menor, "CARGO_UNICO": reidentificacao,
    "FUNCAO_LOTACAO": reidentificacao, "DATA_LOCAL": reidentificacao,
}


# =================================================================================================
# Trechos públicos (iscas) e texto padrão dos documentos
# =================================================================================================

# Só nomes femininos, para a concordância com "a"/"à" nos parágrafos padrão.
ORGAOS = ["Procuradoria-Geral do Estado", "Secretaria de Estado de Saúde", "Secretaria de Estado de Educação",
          "Defensoria Pública", "Controladoria-Geral", "Administração Regional de Ceilândia", "Câmara Legislativa",
          "Corregedoria-Geral", "Ouvidoria-Geral", "Secretaria de Estado de Economia", "Polícia Civil",
          "Companhia de Saneamento Ambiental", "Secretaria de Estado de Desenvolvimento Social", "Junta Comercial",
          "Agência Reguladora de Águas", "Fundação Hemocentro", "Procuradoria Administrativa",
          "Subsecretaria de Gestão de Pessoas"]
SIGLAS = ["PGE", "SES", "SEE", "CGE", "SEEC", "SEDES", "DETRAN", "CODHAB"]
NORMAS = ["Lei nº 12.527, de 18 de novembro de 2011", "Lei nº 13.709/2018", "art. 31 da Lei nº 12.527/2011",
          "Decreto nº 7.724/2012", "art. 5º, inciso X, da Constituição Federal", "Lei Complementar nº 840/2011",
          "art. 37, caput, da Constituição Federal", "Súmula Vinculante nº 13", "Lei nº 14.133/2021",
          "art. 7º, inciso III, da Lei nº 13.709/2018", "Lei nº 8.112/1990", "art. 23 da Lei nº 13.709/2018",
          "Lei nº 9.784/1999", "art. 11 da Lei nº 8.429/1992"]
LEIS_COM_NOME = ["Lei Maria da Penha", "Lei Aldir Blanc", "Lei Carolina Dieckmann", "Lei Berenice Piana",
                 "Lei Lucas", "Lei Henry Borel", "Lei Mariana Ferrer", "Lei Paulo Gustavo"]
LUGARES_PUBLICOS = ["Rua Paulo Freire", "Avenida Juscelino Kubitschek", "Escola Municipal Paulo Freire",
                    "Praça Tiradentes", "Ponte Costa e Silva", "Avenida Presidente Vargas", "Rodovia Castelo Branco",
                    "Praça dos Três Poderes", "Rua Rui Barbosa", "Avenida Getúlio Vargas", "Escola Estadual Anísio Teixeira",
                    "Biblioteca Nacional Leonel de Moura Brizola"]
ENDERECOS_ORGAO = ["Esplanada dos Ministérios, Bloco T", "Setor de Autarquias Sul, Quadra 3, Bloco A",
                   "Praça do Buriti, Anexo do Palácio do Buriti, 10º andar", "Setor Bancário Norte, Quadra 2, Bloco K",
                   "Setor Comercial Sul, Quadra 4, Edifício Sede", "Eixo Monumental, Praça Municipal, Lote 2"]
EMPRESAS = ["Construtora Alvorada Ltda.", "Distribuidora Planalto S.A.", "Transportes Cerrado Ltda.",
            "Tecnologia Nova Era S.A.", "Limpeza e Conservação Horizonte Ltda.", "Gráfica Capital Ltda.",
            "Engenharia Ipê Amarelo S.A.", "Alimentação Coletiva Sabor do Campo Ltda."]
PRECEDENTES = ["Tema 483 da Repercussão Geral", "ADI 4.815", "MS 28.178", "Tema 1.141 do STF", "ADPF 130",
               "Súmula 473 do STF", "Tema 1.199 do STF"]
SENSIVEL_GENERICO = ["a política de saúde mental do Estado", "o Estatuto da Igualdade Racial",
                     "a liberdade religiosa assegurada pela Constituição", "o programa de prevenção ao HIV",
                     "a campanha de vacinação contra a gripe", "as entidades sindicais representativas dos servidores",
                     "a Lei nº 12.711/2012, que trata das cotas raciais", "o Dia Nacional de Combate à Intolerância Religiosa",
                     "o direito de greve dos servidores públicos", "a rede de atenção às pessoas com transtorno do espectro autista",
                     "o Banco Nacional de Perfis Genéticos", "o atendimento oncológico na rede pública",
                     "os partidos políticos com representação no Congresso", "a política de enfrentamento à LGBTfobia",
                     "a oferta de leitos psiquiátricos no Distrito Federal", "o registro biométrico do eleitorado"]
CARGOS_GENERICOS = {"m": ["Procurador do Estado", "Analista Jurídico", "Assessor Técnico", "Chefe de Gabinete",
                          "Auditor de Controle Interno", "Assessor Jurídico"],
                    "f": ["Procuradora do Estado", "Analista Jurídica", "Assessora Técnica", "Chefe de Gabinete",
                          "Auditora de Controle Interno", "Assessora Jurídica"]}


def _data(rng: random.Random) -> str:
    meses = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
             "novembro", "dezembro"]
    return f"{rng.randint(1, 28)} de {rng.choice(meses)} de {rng.randint(2023, 2026)}"


def isca(reg: Registro, rng: random.Random, tipo: str, genero: str = "m") -> Seg:
    """Um trecho público do tipo pedido."""
    gerador = {
        "orgao": lambda: rng.choice(ORGAOS),
        "norma": lambda: rng.choice(NORMAS),
        "lei_com_nome": lambda: rng.choice(LEIS_COM_NOME),
        "lugar_publico": lambda: rng.choice(LUGARES_PUBLICOS),
        "endereco_orgao": lambda: rng.choice(ENDERECOS_ORGAO),
        "telefone_orgao": lambda: rng.choice(["(61) 3313-", "(61) 3966-", "(61) 3343-"]) + f"{rng.randint(1000, 9999)}",
        "email_orgao": lambda: rng.choice(["ouvidoria", "protocolo", "gabinete", "sic", "atendimento"]) +
                               "@" + rng.choice(["", "pge.", "saude.", "educacao."]) + "exemplo.gov.br",
        "empresa": lambda: rng.choice(EMPRESAS),
        "cnpj_empresa": lambda: v.gerar_cnpj(rng),
        "contrato": lambda: rng.choice([f"Contrato nº {rng.randint(1, 99):02d}/{rng.randint(2022, 2026)}",
                                        f"Contrato Administrativo nº {rng.randint(100, 999)}/{rng.randint(2022, 2026)}",
                                        f"Pregão Eletrônico nº {rng.randint(90001, 90999)}/{rng.randint(2023, 2026)}"]),
        "empenho": lambda: f"Nota de Empenho nº {rng.randint(2023, 2026)}NE{rng.randint(1, 9999):06d}",
        "valor": lambda: f"R$ {rng.randint(10, 9999)}.{rng.randint(0, 999):03d},{rng.randint(0, 99):02d}",
        "data": lambda: _data(rng),
        "precedente": lambda: rng.choice(PRECEDENTES),
        "sensivel_generico": lambda: rng.choice(SENSIVEL_GENERICO),
        "cargo": lambda: rng.choice(CARGOS_GENERICOS[genero]),
        "numero_documento": lambda: f"{rng.randint(1, 999)}/{rng.randint(2023, 2026)}",
    }[tipo]
    return reg.isca(tipo, gerador())


#: Parágrafos padrão com trechos públicos. ``{tipo}`` é substituído por uma isca do tipo.
PARAGRAFOS_PADRAO = [
    "Cuida-se de pedido formulado com fundamento na legislação de acesso à informação (cf. {norma}), dirigido "
    "à {orgao}.",
    "As informações pessoais relativas à intimidade, à vida privada, à honra e à imagem têm acesso restrito, "
    "independentemente de classificação de sigilo (cf. {norma}).",
    "A {orgao}, com sede em {endereco_orgao}, atende pelo telefone {telefone_orgao} e pelo e-mail {email_orgao}.",
    "O {contrato}, firmado com a empresa {empresa}, CNPJ {cnpj_empresa}, no valor de {valor}, foi publicado em "
    "{data}.",
    "Aplica-se ao caso o entendimento segundo o qual a publicidade é a regra e o sigilo, a exceção (v. {precedente}).",
    "A matéria é também disciplinada pela {lei_com_nome}, cuja aplicação não é objeto desta análise.",
    "Informa a {orgao} que a unidade funciona provisoriamente na {lugar_publico} até a conclusão da reforma.",
    "Registre-se que {sensivel_generico} não constitui objeto deste expediente.",
    "A matéria foi examinada pela {orgao} em {data} (cf. {norma}).",
    "Encaminhem-se os autos à {orgao} para manifestação no prazo de 10 (dez) dias.",
    "A despesa foi empenhada pela {empenho}, à conta do {contrato}, firmado com a empresa {empresa}.",
    "Não há, nos autos, elemento que afaste a aplicação da regra geral (cf. {norma}).",
    "Destaca-se, ainda, {sensivel_generico}, tema tratado em processo próprio.",
]

#: Parágrafos sem nenhum trecho marcado, para dar volume ao documento.
PARAGRAFOS_LIVRES = [
    "É o relatório. Passo a opinar.",
    "Ante o exposto, opina-se pelo deferimento parcial do pedido, nos termos da fundamentação.",
    "Cumpre observar que a Administração deve motivar seus atos, indicando os fatos e os fundamentos jurídicos.",
    "Os documentos juntados não foram impugnados pela parte contrária.",
    "Não houve manifestação no prazo assinado, conforme certidão.",
    "Publique-se. Registre-se. Intimem-se.",
    "Diante do exposto, encaminho para as providências cabíveis.",
    "A análise limita-se aos aspectos jurídicos, sem adentrar o mérito técnico.",
    "Restam atendidos os requisitos de admissibilidade.",
]
