"""Configuração da API e da interface web por variáveis de ambiente (prefixo ``THEMIS_``).

Os valores padrão são os seguros. Com ``THEMIS_DEMO=1``, os limites são reduzidos para uma
instalação pública de demonstração e a documentação interativa da API é desligada.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

#: Nomes do próprio computador, aceitos por padrão no cabeçalho ``Host`` da API.
HOSTS_LOCAIS = ("127.0.0.1", "localhost", "::1")


def _bool(nome: str, padrao: bool) -> bool:
    v = os.environ.get(nome)
    return padrao if v is None else v.strip().lower() in {"1", "true", "sim", "yes", "on"}


def _int(nome: str, padrao: int) -> int:
    """Lê um inteiro; valores inválidos são ignorados em favor do padrão seguro."""
    try:
        return int(os.environ.get(nome, padrao))
    except ValueError:
        return padrao


def _lista(nome: str) -> list[str]:
    return [x.strip() for x in os.environ.get(nome, "").split(",") if x.strip()]


@dataclass(frozen=True)
class Config:
    """Configuração efetiva.

    Attributes:
        demo: Modo de demonstração pública (``THEMIS_DEMO``).
        max_caracteres: Tamanho máximo de texto por requisição (``THEMIS_MAX_CARACTERES``).
        max_mb: Tamanho máximo de arquivo, em MB (``THEMIS_MAX_MB``).
        max_paginas: Número máximo de páginas de PDF (``THEMIS_MAX_PAGINAS``).
        limite_req_minuto: Requisições por minuto por cliente (``THEMIS_LIMITE_REQ_MINUTO``).
        concorrencia: Análises simultâneas (``THEMIS_CONCORRENCIA``).
        timeout_s: Tempo máximo de processamento por requisição, em segundos (``THEMIS_TIMEOUT_S``).
        chaves_api: Chaves aceitas no cabeçalho ``X-API-Key``; vazio desativa a autenticação
            (``THEMIS_CHAVES_API``, separadas por vírgula).
        cors_origens: Origens autorizadas a chamar a API pelo navegador (``THEMIS_CORS_ORIGENS``).
        docs: Publica a documentação interativa em ``/docs`` (``THEMIS_DOCS``).
        confiar_proxy: Usa o cabeçalho ``X-Forwarded-For`` para identificar o cliente; só deve ser
            ativado atrás de um proxy reverso confiável (``THEMIS_CONFIAR_PROXY``).
        hosts: Nomes aceitos no cabeçalho ``Host`` da API (``THEMIS_HOSTS``); o padrão aceita só o
            próprio computador. ``*`` desativa a verificação (somente atrás de um proxy que a faça).
        token_sessao: Token exigido no cabeçalho ``X-Themis-Sessao`` em todas as rotas ``/v1``
            (``THEMIS_TOKEN_SESSAO``); vazio desativa a exigência.
        usar_ner: Usa o modelo de linguagem no reconhecimento de nomes (``THEMIS_USAR_NER``).
        modelo_spacy: Pacote do modelo spaCy (``THEMIS_MODELO_SPACY``).
        processos: Processos de análise da API; com mais de um, cada análise roda num processo
            separado, com o próprio modelo (``THEMIS_PROCESSOS``).
        max_tarefas: Tarefas assíncronas mantidas em memória ao mesmo tempo (``THEMIS_MAX_TAREFAS``).
        tarefa_ttl_s: Tempo em que o resultado de uma tarefa concluída aguarda o download, em
            segundos; depois disso é apagado (``THEMIS_TAREFA_TTL_S``).
        tarefa_timeout_s: Tempo máximo de processamento de uma tarefa assíncrona, em segundos
            (``THEMIS_TAREFA_TIMEOUT_S``).
        max_resultados: Resultados guardados em memória para a revisão na interface (relatórios e
            pré-visualização de páginas); acima disso, o usado há mais tempo é apagado
            (``THEMIS_MAX_RESULTADOS``). Cada um expira após ``tarefa_ttl_s`` sem uso.
        max_arquivos: Arquivos aceitos num único envio de vários arquivos (``THEMIS_MAX_ARQUIVOS``); juntos,
            eles respeitam ``max_mb``, como um ZIP.
        isolar: Executa cada análise num processo de trabalho que é encerrado à força ao passar do tempo
            ou da memória (``THEMIS_ISOLAR``; ver :mod:`themis_lgpd.isolamento`).
        memoria_mb: Memória máxima de um processo de trabalho, em MB, incluindo o modelo de linguagem
            (``THEMIS_MEMORIA_MB``).
        contato: Contato dos responsáveis por uma instância pública, mostrado no aviso de privacidade da
            demonstração (``THEMIS_CONTATO``): um ou mais e-mails, separados por vírgula; vazio omite a
            linha de contato.
    """

    demo: bool
    max_caracteres: int
    max_mb: int
    max_paginas: int
    limite_req_minuto: int
    concorrencia: int
    timeout_s: int
    chaves_api: tuple[str, ...]
    cors_origens: tuple[str, ...]
    docs: bool
    confiar_proxy: bool
    hosts: tuple[str, ...]
    token_sessao: str
    usar_ner: bool
    modelo_spacy: str
    processos: int
    max_tarefas: int
    tarefa_ttl_s: int
    tarefa_timeout_s: int
    max_resultados: int
    max_arquivos: int
    isolar: bool
    memoria_mb: int
    contato: str = ""


def carregar() -> Config:
    """Lê a configuração do ambiente."""
    demo = _bool("THEMIS_DEMO", False)
    return Config(
        demo=demo,
        max_caracteres=_int("THEMIS_MAX_CARACTERES", 20_000 if demo else 500_000),
        max_mb=_int("THEMIS_MAX_MB", 5 if demo else 50),
        max_paginas=_int("THEMIS_MAX_PAGINAS", 10 if demo else 500),
        limite_req_minuto=_int("THEMIS_LIMITE_REQ_MINUTO", 10 if demo else 120),
        concorrencia=_int("THEMIS_CONCORRENCIA", 2),
        timeout_s=_int("THEMIS_TIMEOUT_S", 60 if demo else 300),
        chaves_api=tuple(_lista("THEMIS_CHAVES_API")),
        cors_origens=tuple(_lista("THEMIS_CORS_ORIGENS")),
        docs=_bool("THEMIS_DOCS", not demo),
        confiar_proxy=_bool("THEMIS_CONFIAR_PROXY", False),
        hosts=tuple(h.lower() for h in _lista("THEMIS_HOSTS")) or HOSTS_LOCAIS,
        token_sessao=os.environ.get("THEMIS_TOKEN_SESSAO", "").strip(),
        usar_ner=_bool("THEMIS_USAR_NER", True),
        modelo_spacy=os.environ.get("THEMIS_MODELO_SPACY", "pt_core_news_lg"),
        processos=max(1, _int("THEMIS_PROCESSOS", 1)),
        max_tarefas=max(1, _int("THEMIS_MAX_TAREFAS", 2 if demo else 20)),
        tarefa_ttl_s=max(30, _int("THEMIS_TAREFA_TTL_S", 900)),
        tarefa_timeout_s=max(60, _int("THEMIS_TAREFA_TIMEOUT_S", 300 if demo else 3600)),
        max_resultados=max(1, _int("THEMIS_MAX_RESULTADOS", 10 if demo else 20)),
        max_arquivos=max(1, _int("THEMIS_MAX_ARQUIVOS", 10 if demo else 50)),
        isolar=_bool("THEMIS_ISOLAR", True),
        memoria_mb=max(256, _int("THEMIS_MEMORIA_MB", 1400 if demo else 4096)),
        contato=os.environ.get("THEMIS_CONTATO", "").strip(),
    )
