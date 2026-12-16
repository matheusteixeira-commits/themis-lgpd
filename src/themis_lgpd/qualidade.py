"""Qualidade medida do Themis LGPD, exibida no aviso de revisão humana da interface.

Valores do conjunto de referência (``benchmark/treino/final/ouro.json``): documentos oficiais fictícios
anotados à mão, de produção própria. Um teste confere estes números com o arquivo, para que o aviso
mude junto com o benchmark.
"""

from __future__ import annotations

#: Conjunto de referência de onde vêm os números.
CONJUNTO = "benchmark/treino/final/ouro.json"

#: Documentos do conjunto de referência.
DOCUMENTOS = 120

#: Fração dos documentos com ao menos um dado pessoal que escapou da tarja.
DOCUMENTOS_COM_ESCAPE = 0.5

#: Fração dos dados pessoais anotados que foram tarjados (recall por dado).
RECALL_POR_DADO = 0.9364

#: Tipos que exigem mais atenção na revisão: rótulo do benchmark, descrição e recall medido.
ATENCAO = (
    ("DADO_SENSIVEL", "dados sensíveis descritos por perífrase", 0.5926),
    ("QUASI_IDENTIFICADOR", "quase-identificadores, que reidentificam a pessoa quando combinados", 0.5385),
    ("DADO_SAUDE", "saúde em linguagem leiga", 0.885),
)


def resumo() -> dict:
    """Números para a interface, em frações de 0 a 1."""
    return {
        "documentos": DOCUMENTOS,
        "documentos_com_escape": DOCUMENTOS_COM_ESCAPE,
        "recall_por_dado": RECALL_POR_DADO,
        "atencao": [{"rotulo": r, "descricao": d, "recall": v} for r, d, v in ATENCAO],
    }
