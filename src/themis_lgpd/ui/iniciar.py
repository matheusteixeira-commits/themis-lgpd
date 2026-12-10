"""Inicia o Streamlit sem consultar a rede para descobrir os endereços da máquina.

Com o endereço curinga (``0.0.0.0``) e sem navegador — o caso do contêiner —, o Streamlit consulta
``http://checkip.amazonaws.com`` para exibir o "External URL" e abre um socket para ``8.8.8.8`` para
descobrir o IP da rede local; as mesmas consultas servem de reserva na verificação da origem de
conexões vindas de outro endereço. Este módulo as desativa antes de iniciar o servidor, para que a
interface não faça nenhuma requisição de rede (ver ``docs/adr/0005-operacao-offline.md``).

Consequência: o terminal não exibe o "Network URL", e uma página aberta por outro endereço da rede
local não é aceita automaticamente como origem; o acesso pelo próprio endereço do servidor (mesma
origem) não muda.

Uso (feito por ``themis interface``)::

    python -m themis_lgpd.ui.iniciar run caminho/app.py [opções do Streamlit]
"""

from __future__ import annotations


def _sem_consulta() -> None:
    return None


def desativar_consultas() -> None:
    """Substitui as consultas de endereço do Streamlit por funções que não usam a rede."""
    from streamlit import net_util

    net_util.get_external_ip = _sem_consulta
    net_util.get_internal_ip = _sem_consulta


def main() -> None:
    """Desativa as consultas e entrega a linha de comando ao Streamlit."""
    desativar_consultas()
    from streamlit.web.cli import main as streamlit

    streamlit(prog_name="streamlit")


if __name__ == "__main__":
    main()
