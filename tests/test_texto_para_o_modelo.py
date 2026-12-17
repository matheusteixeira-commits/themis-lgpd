"""Cópia do texto entregue ao modelo de linguagem."""

from themis_lgpd.analisador import _TRECHO_MAXIMO, _para_o_modelo


def test_texto_para_o_modelo_tem_trechos_curtos_e_o_mesmo_comprimento():
    for n in (_TRECHO_MAXIMO, _TRECHO_MAXIMO + 1, 2 * _TRECHO_MAXIMO + 1, 2 * _TRECHO_MAXIMO + 2, 5_000):
        texto = "Ana " + "x" * n + " fim"
        copia = _para_o_modelo(texto)
        assert len(copia) == len(texto) and max(map(len, copia.split())) <= _TRECHO_MAXIMO
        assert copia[:4] == "Ana " and copia[-4:] == " fim"
    assert _para_o_modelo("texto comum, sem trecho longo") == "texto comum, sem trecho longo"


def test_palavras_do_documento_buscam_por_conjunto_sem_mudar_a_lista():
    from themis_lgpd.analisador import _PalavrasDoDocumento

    palavras = _PalavrasDoDocumento(["rua", "cpf", "rua", "servidor"])
    assert palavras == ["rua", "cpf", "rua", "servidor"] and isinstance(palavras, list)
    assert "cpf" in palavras and "nome" not in palavras
