"""Conversão de formatos antigos do Office (.doc, .xls, .ppt) e de RTF pelo LibreOffice.

Esses formatos não são lidos diretamente: os binários do Office 97–2003 guardam texto em estruturas
que só um leitor completo interpreta com segurança, e o RTF codifica caracteres em escapes próprios.
Quando o LibreOffice está instalado, o arquivo é convertido para o formato aberto correspondente
(DOCX, XLSX ou PPTX) e anonimizado como tal — passando por toda a limpeza daquele formato
(propriedades, comentários, revisões, objetos incorporados). O arquivo gerado fica no formato novo.
Sem o LibreOffice, o arquivo é recusado com orientação ao usuário.

A conversão roda em processo separado, sem interface, com perfil de usuário temporário descartado
ao final (sem macros habilitadas nem histórico de arquivos recentes) e tempo máximo de execução.

O LibreOffice só converte a partir de um arquivo em disco: o original, **ainda sem tarja**, é gravado
numa pasta ``themis-conversao-*`` dentro da pasta temporária do sistema (``TEMP``/``TMPDIR``) e
apagado ao fim da conversão. Se o processo for interrompido à força, a pasta pode sobrar; ela é
apagada na conversão seguinte (ver :func:`limpar_sobras`). Quem não puder aceitar essa cópia
temporária deve salvar o arquivo como DOCX, XLSX, PPTX ou PDF antes de anonimizá-lo.

O executável é procurado em ``THEMIS_SOFFICE``, no ``PATH`` (``soffice`` ou ``libreoffice``) e nos
locais de instalação padrão do Windows e do macOS.
"""

from __future__ import annotations

import os
import shutil
import subprocess  # noqa: S404 - executa apenas o LibreOffice, com argumentos fixos  # nosec B404
import sys
import tempfile
import time
from functools import lru_cache
from pathlib import Path

from ..executaveis import encerrar_grupo, procurar
from . import ArquivoInvalido

#: Formato gerado pela conversão de cada formato antigo.
DESTINOS = {"doc": "docx", "rtf": "docx", "xls": "xlsx", "ppt": "pptx"}
#: Tempo máximo de uma conversão.
TEMPO_MAXIMO_S = 180
#: Prefixo das pastas temporárias de conversão.
PREFIXO_TEMPORARIO = "themis-conversao-"


def limpar_sobras(pasta_temporaria: str | Path | None = None) -> int:
    """Apaga pastas de conversões interrompidas (queda de energia, processo encerrado à força).

    Só são apagadas as pastas sem modificação há mais que o dobro do tempo máximo de conversão:
    uma conversão em andamento em outro processo de trabalho nunca é atingida.

    Returns:
        Número de pastas apagadas.
    """
    limite = time.time() - 2 * TEMPO_MAXIMO_S
    apagadas = 0
    for pasta in Path(pasta_temporaria or tempfile.gettempdir()).glob(PREFIXO_TEMPORARIO + "*"):
        try:
            if pasta.is_dir() and not pasta.is_symlink() and pasta.stat().st_mtime < limite:
                shutil.rmtree(pasta)
                apagadas += 1
        except OSError:
            continue
    return apagadas

_LOCAIS_PADRAO = (
    Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "LibreOffice" / "program" / "soffice.exe",
    Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "LibreOffice" / "program" / "soffice.exe",
    Path("/Applications/LibreOffice.app/Contents/MacOS/soffice"),
)


def localizar_soffice() -> str | None:
    """Caminho do executável do LibreOffice, ou ``None`` se não estiver instalado."""
    configurado = os.environ.get("THEMIS_SOFFICE")
    if configurado:
        return configurado if Path(configurado).is_file() else None
    for nome in ("soffice", "libreoffice"):
        achado = procurar(nome)
        if achado:
            return achado
    return next((str(p) for p in _LOCAIS_PADRAO if p.is_file()), None)


def tipo_ole(dados: bytes) -> str | None:
    """Tipo de um arquivo no formato composto da Microsoft (OLE), pelos nomes dos fluxos internos.

    Returns:
        ``doc``, ``xls`` ou ``ppt``; ``msg`` (mensagem do Outlook); ``protegido`` (documento do
        Office 2007+ criptografado por senha); ``None`` se não identificado.
    """
    def fluxo(nome: str) -> bytes:
        return nome.encode("utf-16-le") + b"\x00\x00"

    if fluxo("EncryptedPackage") in dados:
        return "protegido"
    if fluxo("WordDocument") in dados:
        return "doc"
    if fluxo("Workbook") in dados or fluxo("Book") in dados:
        return "xls"
    if fluxo("PowerPoint Document") in dados:
        return "ppt"
    if "__substg1.0_".encode("utf-16-le") in dados:
        return "msg"
    return None


#: Configuração do perfil temporário: links externos e campos não são atualizados ao abrir, conteúdo ativo
#: e macros ficam desativados e links de origem não confiável são bloqueados. Chaves que a versão instalada
#: não conhece são ignoradas pelo LibreOffice.
_PERFIL_SEGURO = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema"
 xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="DisableActiveContent" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="BlockUntrustedRefererLinks" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Writer/Content/Update"><prop oor:name="Link" oor:op="fuse"><value>2</value></prop></item>
<item oor:path="/org.openoffice.Office.Writer/Content/Update"><prop oor:name="Field" oor:op="fuse"><value>false</value></prop></item>
<item oor:path="/org.openoffice.Office.Calc/Content/Update"><prop oor:name="Link" oor:op="fuse"><value>1</value></prop></item>
</oor:items>
"""

#: Opções do processo da conversão: sessão própria (POSIX) ou grupo de processos próprio (Windows).
_NOVA_SESSAO = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform == "win32"
                else {"start_new_session": True})


@lru_cache(maxsize=1)
def _sem_rede() -> tuple[str, ...]:
    """Prefixo que executa a conversão sem acesso à rede, quando o sistema permite (``unshare`` do Linux
    com espaço de nomes de usuário); vazio nos demais casos."""
    if not sys.platform.startswith("linux"):
        return ()
    unshare = procurar("unshare")
    if unshare is None:
        return ()
    try:
        ok = subprocess.run([unshare, "--net", "--map-root-user", "true"],  # noqa: S603  # nosec B603
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return ()
    return (unshare, "--net", "--map-root-user") if ok.returncode == 0 else ()


def converter(dados: bytes, origem: str) -> bytes:
    """Converte o arquivo para o formato aberto correspondente (ver :data:`DESTINOS`).

    Raises:
        ArquivoInvalido: LibreOffice ausente, conversão sem resultado (arquivo corrompido ou
            protegido por senha) ou acima do tempo máximo.
    """
    destino = DESTINOS[origem]
    soffice = localizar_soffice()
    if soffice is None:
        raise ArquivoInvalido(f"Arquivos .{origem} são convertidos pelo LibreOffice, que não foi encontrado: instale-o "
                              f"(ou indique o executável em THEMIS_SOFFICE) ou salve o arquivo como .{destino} ou PDF.")
    limpar_sobras()
    with tempfile.TemporaryDirectory(prefix=PREFIXO_TEMPORARIO) as temporaria:
        pasta = Path(temporaria)
        entrada = pasta / f"entrada.{origem}"
        entrada.write_bytes(dados)
        saida = pasta / "saida"
        perfil = pasta / "perfil"
        (perfil / "user").mkdir(parents=True)
        (perfil / "user" / "registrymodifications.xcu").write_text(_PERFIL_SEGURO, encoding="utf-8")
        comando = [*_sem_rede(), soffice, f"-env:UserInstallation={perfil.as_uri()}", "--headless", "--invisible",
                   "--norestore", "--nolockcheck", "--nodefault", "--nologo", "--convert-to", destino,
                   "--outdir", str(saida), str(entrada)]
        try:
            # Sessão própria: no tempo máximo, o grupo inteiro é encerrado (o soffice.bin sobrevive ao
            # encerramento só do processo iniciado, que é um lançador).
            processo = subprocess.Popen(  # noqa: S603 - argumentos fixos, sem shell  # nosec B603
                comando, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                **_NOVA_SESSAO)
        except OSError as erro:
            raise ArquivoInvalido("Não foi possível executar o LibreOffice para converter o arquivo.") from erro
        try:
            processo.wait(timeout=TEMPO_MAXIMO_S)
        except subprocess.TimeoutExpired as erro:
            raise ArquivoInvalido(f"A conversão do arquivo .{origem} pelo LibreOffice excedeu o tempo máximo.") from erro
        finally:
            encerrar_grupo(processo)
            processo.wait()
        gerado = saida / f"entrada.{destino}"
        if not gerado.is_file() or gerado.stat().st_size == 0:
            raise ArquivoInvalido(f"O LibreOffice não conseguiu converter o arquivo .{origem}: ele pode estar "
                                  "corrompido ou protegido por senha.")
        return gerado.read_bytes()
