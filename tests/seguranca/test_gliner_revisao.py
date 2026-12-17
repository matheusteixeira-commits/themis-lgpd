"""O modelo GLiNER padrão é baixado numa revisão fixa."""

from themis_lgpd.integracoes import gliner


class _Falso:
    def __init__(self, **kwargs):
        self.kwargs = kwargs


def test_modelo_padrao_usa_a_revisao_fixa(monkeypatch):
    monkeypatch.setattr(gliner, "GLiNERRecognizer", _Falso)
    assert gliner.reconhecedor_gliner().kwargs["revision"] == gliner.REVISAO_PADRAO
    assert len(gliner.REVISAO_PADRAO) == 40


def test_outro_modelo_usa_a_revisao_indicada(monkeypatch):
    monkeypatch.setattr(gliner, "GLiNERRecognizer", _Falso)
    assert "revision" not in gliner.reconhecedor_gliner(modelo="/modelos/gliner").kwargs
    assert gliner.reconhecedor_gliner(modelo="org/outro", revisao="abc").kwargs["revision"] == "abc"
