"""Modelo neural GLiNER (opcional, experimental) via ``GLiNERRecognizer`` do Presidio.

Aumenta a cobertura de nomes incomuns e de descritores de dados sensíveis em textos livres, ao custo
de exigir PyTorch (~2 GB) e mais CPU. Uso::

    from themis_lgpd import Anonimizador
    from themis_lgpd.integracoes.gliner import reconhecedor_gliner

    anon = Anonimizador(reconhecedores_extras=[reconhecedor_gliner()])

Requer: ``pip install 'themis-lgpd[ml]'``. O modelo é baixado do Hugging Face na primeira execução e
depois roda localmente. Descritores sensíveis vindos do modelo seguem a regra de vínculo do perfil.

O modelo padrão é baixado numa revisão fixa (:data:`REVISAO_PADRAO`), conferida para esta versão: uma
alteração posterior no repositório do modelo não é usada sem atualização do Themis. O pacote ``gliner``
carrega o modelo-base indicado na configuração do modelo com ``trust_remote_code=True``, sem revisão
fixa: quem controla o repositório pode fazer código rodar na máquina. Em ambiente sensível, baixe e revise
o modelo e o modelo-base, e informe o caminho local em ``modelo`` com ``HF_HUB_OFFLINE=1``.
"""

from __future__ import annotations

from presidio_analyzer.predefined_recognizers import GLiNERRecognizer

MODELO_PADRAO = "arthrod/gliner-mmbert-small-ptbr-pii-full-3x-v1"
#: Commit do repositório de :data:`MODELO_PADRAO` conferido para esta versão.
REVISAO_PADRAO = "f52c864779f089b5fcc2a5fc8376d6b41e5339cc"
ROTULOS = {
    "nome de pessoa": "NOME",
    "endereço": "ENDERECO",
    "data de nascimento": "DATA_NASCIMENTO",
    "condição de saúde": "SAUDE",
    "religião": "RELIGIAO",
    "opinião política": "OPINIAO_POLITICA",
    "orientação sexual": "VIDA_SEXUAL",
    "origem étnica ou racial": "ORIGEM_RACIAL",
}


def reconhecedor_gliner(modelo: str = MODELO_PADRAO, limiar: float = 0.5,
                        rotulos: dict[str, str] | None = None, revisao: str | None = None) -> GLiNERRecognizer:
    """Reconhecedor GLiNER para os tipos do Themis.

    Args:
        modelo: Repositório do Hugging Face ou pasta local do modelo.
        revisao: Commit do repositório a baixar; para :data:`MODELO_PADRAO`, :data:`REVISAO_PADRAO` quando
            omitido.
    """
    mapa = rotulos or ROTULOS
    if revisao is None and modelo == MODELO_PADRAO:
        revisao = REVISAO_PADRAO
    extras = {"revision": revisao} if revisao else {}
    return GLiNERRecognizer(supported_entities=sorted(set(mapa.values())), name="BR_GLiNER",
                            supported_language="pt", entity_mapping=mapa, model_name=modelo, threshold=limiar,
                            **extras)
