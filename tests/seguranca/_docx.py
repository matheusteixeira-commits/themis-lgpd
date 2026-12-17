"""DOCX mínimos montados à mão para os testes de vazamento."""

from __future__ import annotations

import io
import zipfile

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
TIPOS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
         '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
         '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
         '<Default Extension="xml" ContentType="application/xml"/>'
         '<Default Extension="svg" ContentType="image/svg+xml"/>{extra}</Types>')
PRINCIPAL = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"


def corpo(xml_paragrafos: str) -> str:
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="{W}" '
            f'xmlns:r="{R}"><w:body>{xml_paragrafos}</w:body></w:document>')


def paragrafo(texto: str) -> str:
    return f"<w:p><w:r><w:t xml:space=\"preserve\">{texto}</w:t></w:r></w:p>"


def docx(documento: str, *, parte: str = "word/document.xml", extras: dict[str, bytes] | None = None,
         rels_documento: str = "", com_document_xml: bool = False) -> bytes:
    """DOCX com a parte principal em ``parte`` (nome escolhido) e partes extras."""
    override = f'<Override PartName="/{parte}" ContentType="{PRINCIPAL}"/>'
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'<Relationship Id="rId1" Type="{R}/officeDocument" Target="{parte}"/></Relationships>')
    pasta, arquivo = parte.rsplit("/", 1)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", TIPOS.format(extra=override))
        z.writestr("_rels/.rels", rels)
        z.writestr(parte, documento)
        if com_document_xml:
            z.writestr("word/document.xml", corpo(paragrafo("Documento.")))
        if rels_documento:
            z.writestr(f"{pasta}/_rels/{arquivo}.rels",
                       '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships '
                       f'xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{rels_documento}'
                       "</Relationships>")
        for nome, dados in (extras or {}).items():
            z.writestr(nome, dados)
    return buf.getvalue()


def partes(dados: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        return {n: z.read(n) for n in z.namelist()}


def tudo(dados: bytes) -> bytes:
    return b"\n".join(partes(dados).values())
