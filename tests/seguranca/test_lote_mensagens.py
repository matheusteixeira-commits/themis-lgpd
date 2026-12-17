"""O manifesto e as mensagens do lote não citam o conteúdo de documentos rejeitados."""

from apoio.odf import pacote
from themis_lgpd.cli import main


def test_mensagem_de_rejeicao_no_lote_nao_cita_o_documento(tmp_path, capsys):
    entrada = tmp_path / "entrada"
    entrada.mkdir()
    odt = pacote("application/vnd.oasis.opendocument.text",
                 '<office:text><text:p>A<text:s text:c="Joana Prado"/>B</text:p></office:text>')
    (entrada / "oficio.odt").write_bytes(odt)
    manifesto = tmp_path / "m.jsonl"
    main(["anonimizar", str(entrada), "-o", str(tmp_path / "s"), "--manifesto", str(manifesto), "--sem-ner"])
    assert "Joana" not in manifesto.read_text(encoding="utf-8")
    assert "Joana" not in capsys.readouterr().err


def test_mensagem_de_erro_de_biblioteca_nao_vai_ao_manifesto(tmp_path, monkeypatch):
    from themis_lgpd import formatos

    def falha(*_a, **_k):
        raise ValueError("invalid literal for int() with base 10: 'Joana Prado'")

    monkeypatch.setattr(formatos, "anonimizar_arquivo", falha)
    entrada = tmp_path / "entrada"
    entrada.mkdir()
    (entrada / "a.txt").write_text("Texto.", encoding="utf-8")
    manifesto = tmp_path / "m.jsonl"
    main(["anonimizar", str(entrada), "-o", str(tmp_path / "s"), "--manifesto", str(manifesto), "--sem-ner",
          "--sem-isolamento"])
    assert "Joana" not in manifesto.read_text(encoding="utf-8")
