"""Medição do Themis LGPD sobre a base de lançamento (etapa 4 da bateria de testes).

Uso::

    python benchmark/lancamento/medir.py                    # executa e mede: lai (base inteira) e ouvidoria
    python benchmark/lancamento/medir.py --perfil lai       # um perfil
    python benchmark/lancamento/medir.py --so-medir         # mede arquivos já gerados, sem rodar o Themis
    python benchmark/lancamento/medir.py --controle         # mede os originais: nada pode aparecer tarjado

O Themis roda pela biblioteca (``anonimizar_arquivo``), no modo ``tarja`` e com a verificação final
ligada, como na interface. Os arquivos gerados ficam em ``saida/<perfil>/`` (fora do controle de
versão); os resultados, em ``resultados/<perfil>/``.

A medição não usa os leitores do Themis (ver ``extrair.py``):

* TXT, DOCX e XLSX: o texto do original é alinhado, linha a linha e letra a letra, ao texto do arquivo
  gerado. Letra alinhada a uma letra igual continua legível; letra substituída por trecho que contém
  a tarja (█) foi tarjada.
* PDF: cada página do arquivo gerado é desenhada a 150 dpi. Uma letra conta como coberta quando ao
  menos 90% da faixa central da sua caixa (posição gravada no gabarito) está escura. A camada de texto
  do arquivo gerado é conferida à parte: trecho de caso com 6 letras ou dígitos ou mais que nela
  continue legível é vazamento, ainda que a imagem esteja coberta.

As regras de contagem estão no ``LEIAME.md`` (seção "Regras da medição").
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import platform
import re
import statistics
import subprocess  # nosec B404 — só "git rev-parse", para registrar a versão medida
import sys
import time
import unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))

import extrair  # noqa: E402

# Base e rótulo vêm do ambiente para valerem também nos processos filhos (``--base`` e ``--rotulo``):
# a base congelada da semente 20261210 em ``base/``; outra base, com outra semente, para medir correções.
BASE = Path(os.environ.get("THEMIS_BATERIA_BASE") or AQUI / "base")
_ROTULO = os.environ.get("THEMIS_BATERIA_ROTULO", "")
SAIDA = AQUI / "saida" / _ROTULO if _ROTULO else AQUI / "saida"
RESULTADOS = AQUI / "resultados" / _ROTULO if _ROTULO else AQUI / "resultados"

REIDENTIFICACAO = {"CARGO_UNICO", "FUNCAO_LOTACAO", "DATA_LOCAL"}
TARJA = "█"
DPI = 150
ESCURO = 80          # tom (0 a 255) abaixo do qual o pixel conta como escuro
COBERTURA = 0.90     # fração escura da caixa para a letra contar como coberta
MIN_CAMADA = 6       # letras ou dígitos mínimos para procurar o trecho na camada de texto


# =================================================================================================
# Base
# =================================================================================================

def carregar_gabarito() -> list[dict]:
    with open(BASE / "gabarito.jsonl", encoding="utf-8") as f:
        return [json.loads(linha) for linha in f]


def carregar_paginas() -> dict[str, list]:
    with open(BASE / "paginas.jsonl", encoding="utf-8") as f:
        return {d["doc"]: d["linhas"] for d in map(json.loads, f)}


def docs_do_perfil(gabarito: list[dict], perfil: str) -> list[dict]:
    """No perfil ``ouvidoria`` só entram os documentos com caso de reidentificação."""
    if perfil == "ouvidoria":
        return [d for d in gabarito if any(c["categoria"] in REIDENTIFICACAO for c in d["casos"].values())]
    return gabarito


# =================================================================================================
# Execução do Themis
# =================================================================================================

_ANON = None


def _iniciar(perfil: str) -> None:
    global _ANON
    from themis_lgpd import Anonimizador
    _ANON = Anonimizador(perfil=perfil, modo="tarja")


def _processar(tarefa: tuple[str, str, str]) -> tuple[str, float, str | None]:
    from themis_lgpd.formatos import anonimizar_arquivo
    doc, arquivo, destino = tarefa
    dados = (BASE / arquivo).read_bytes()
    meta: dict = {"doc": doc}
    inicio = time.perf_counter()
    try:
        res = anonimizar_arquivo(dados, Path(arquivo).name, _ANON)
        meta["tempo"] = round(time.perf_counter() - inicio, 3)
        meta["formato"] = res.formato
        meta["avisos"] = res.avisos
        meta["entidades"] = [[e.tipo, e.acao, e.valor, e.origem] for e in res.entidades]
        Path(destino, doc + "." + res.formato).write_bytes(res.dados)
    except Exception as erro:  # registra e segue: o documento conta como não entregue
        meta["tempo"] = round(time.perf_counter() - inicio, 3)
        meta["erro"] = type(erro).__name__
        meta["mensagem"] = str(erro)
    Path(destino, doc + ".json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return doc, meta["tempo"], meta.get("erro")


def falta_de_memoria(meta: dict) -> bool:
    """Erro causado pela máquina de teste, não pelo Themis: o documento deve ser reprocessado."""
    erro, mensagem = meta.get("erro"), meta.get("mensagem") or ""
    return erro == "MemoryError" or "bad allocation" in mensagem or "Unable to allocate" in mensagem


def refazer_falhas_de_memoria(perfil: str) -> list[str]:
    """Apaga o registro dos documentos que falharam por falta de memória e anota quais foram."""
    destino = SAIDA / perfil
    refeitos = []
    for arq in sorted(destino.glob("d*.json")):
        meta = json.loads(arq.read_text(encoding="utf-8"))
        if falta_de_memoria(meta):
            refeitos.append({"doc": meta["doc"], "erro": meta["erro"], "mensagem": (meta.get("mensagem") or "")[-200:]})
            arq.unlink()
    registro = destino / "reprocessados.json"
    anteriores = json.loads(registro.read_text(encoding="utf-8")) if registro.exists() else []
    registro.write_text(json.dumps(anteriores + [{"quando": time.strftime("%Y-%m-%d %H:%M:%S"), "docs": refeitos}],
                                   ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[{perfil}] {len(refeitos)} documento(s) com falta de memória serão reprocessados", flush=True)
    return [r["doc"] for r in refeitos]


def executar(perfil: str, docs: list[dict], processos: int) -> None:
    destino = SAIDA / perfil
    destino.mkdir(parents=True, exist_ok=True)
    # Os mais lentos (PDF, sobretudo digitalizado) primeiro, para equilibrar os processos.
    peso = {"pdf_escaneado": 0, "pdf": 1, "docx": 2, "xlsx": 3, "txt": 4}
    pendentes = [(d["doc"], d["arquivo"], str(destino)) for d in sorted(docs, key=lambda d: peso[d["formato"]])
                 if not (destino / (d["doc"] + ".json")).exists()]
    print(f"[{perfil}] {len(docs) - len(pendentes)} já processados; {len(pendentes)} a processar "
          f"em {processos} processo(s)", flush=True)
    if not pendentes:
        return
    inicio, feitos, erros = time.time(), 0, 0
    with mp.get_context("spawn").Pool(processos, initializer=_iniciar, initargs=(perfil,)) as pool:
        for _doc, _tempo, erro in pool.imap_unordered(_processar, pendentes, chunksize=1):
            feitos += 1
            erros += erro is not None
            if feitos % 50 == 0 or feitos == len(pendentes):
                decorrido = time.time() - inicio
                print(f"[{perfil}] {feitos}/{len(pendentes)}  erros {erros}  {decorrido / 60:.1f} min  "
                      f"(faltam ~{decorrido / feitos * (len(pendentes) - feitos) / 60:.0f} min)", flush=True)


# =================================================================================================
# Estado de cada letra: legível (v), tarjada (t) ou removida sem tarja (r)
# =================================================================================================

def _alinhar(orig: str, saida: str, estado: list[str], base: int) -> None:
    sm = SequenceMatcher(None, orig, saida, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal" or tag == "insert":
            continue
        marca = "r" if tag == "delete" else ("t" if TARJA in saida[j1:j2] else "v")
        for k in range(i1, i2):
            estado[base + k] = marca


def estados_texto(orig: str, saida: str) -> tuple[list[str], list[tuple[int, int]]]:
    """Estado de cada letra do original e os grupos tarjados (início, fim) no original.

    Alinha linha a linha quando o número de linhas se mantém (o caso normal: o Themis troca trechos
    dentro das linhas); senão, alinha o texto inteiro.
    """
    estado = ["v"] * len(orig)
    lo, ls = orig.split("\n"), saida.split("\n")
    if len(lo) == len(ls):
        pos = 0
        for a, b in zip(lo, ls):
            if a != b:
                _alinhar(a, b, estado, pos)
            pos += len(a) + 1
    else:
        _alinhar(orig, saida, estado, 0)
    grupos, i = [], 0
    while i < len(estado):
        if estado[i] == "t":
            j = i
            while j < len(estado) and estado[j] == "t":
                j += 1
            grupos.append((i, j))
            i = j
        else:
            i += 1
    return estado, grupos


# =================================================================================================
# PDF: cobertura pela imagem
# =================================================================================================

def _largura(texto: str, fonte: str, tam: float) -> float:
    from gerar import _fontes
    from gerar import _largura as larg
    _fontes()
    return larg(texto, fonte, tam)


class Paginas:
    """Páginas do PDF gerado, desenhadas em tons de cinza."""

    def __init__(self, dados: bytes):
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(dados)
        self.imagens, self.escalas = [], []
        for pagina in doc:
            larg, alt = pagina.get_size()
            img = pagina.render(scale=DPI / 72, grayscale=True).to_numpy()
            if img.ndim == 3:
                img = img[..., 0]
            self.imagens.append(img)
            self.escalas.append((img.shape[1] / larg, img.shape[0] / alt))
            pagina.close()
        doc.close()

    def coberta(self, pag: int, x0: float, x1: float, base: float, tam: float) -> bool:
        if pag >= len(self.imagens):
            return False
        img = self.imagens[pag]
        sx, sy = self.escalas[pag]
        # Faixa central da letra, com largura mínima: nas letras estreitas (I, l, i) a caixa sem esse
        # mínimo é só a haste, escura por si.
        meio, meia = (x0 + x1) / 2, max((x1 - x0) * 0.3, 0.225 * tam)
        c0, c1 = int(round((meio - meia) * sx)), int(round((meio + meia) * sx))
        l0, l1 = int(round((base - 0.45 * tam) * sy)), int(round((base - 0.10 * tam) * sy))
        c1, l1 = max(c1, c0 + 1), max(l1, l0 + 1)
        caixa = img[max(l0, 0):l1, max(c0, 0):c1]
        return caixa.size > 0 and (caixa < ESCURO).mean() >= COBERTURA


def estados_linha(paginas: Paginas, pag: int, x: float, base: float, tam: float, fonte: str,
                  texto: str) -> list[str]:
    """Estado de cada letra de uma linha desenhada: ``t`` coberta, ``v`` visível, ``-`` espaço."""
    saida, avanco = [], x
    for ch in texto:
        larg = _largura(ch, fonte, tam)
        if ch.isspace():
            saida.append("-")
        else:
            saida.append("t" if paginas.coberta(pag, avanco, avanco + larg, base, tam) else "v")
        avanco += larg
    return saida


def _compactar(texto: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", texto))


def _normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKC", texto).casefold()
    return re.sub(r"\s+", "", texto)


# =================================================================================================
# Medição de um documento
# =================================================================================================

def _entidades_do_caso(trechos_caso: list[str], entidades: list[list]) -> list[tuple[str, str]]:
    """Entidades do Themis cujo valor coincide com um trecho do caso, no todo ou em boa parte.

    Serve só para classificar a razão provável de uma falha; não entra na contagem do que passou.
    Exige que a parte em comum cubra ao menos 60% do trecho (ou, se a entidade estiver dentro do
    trecho, 30% dele e 4 letras): um final comum como "@example.net" não liga dois e-mails.
    """
    achadas = []
    for trecho in trechos_caso:
        alvo = _normalizar(trecho)
        if not alvo:
            continue
        for tipo, acao, valor, _origem in entidades:
            v = _normalizar(valor)
            if not v:
                continue
            if alvo in v or (v in alvo and len(v) >= max(4, 0.3 * len(alvo))):
                achadas.append((tipo, acao))
                continue
            m = SequenceMatcher(None, alvo, v, autojunk=False).find_longest_match(0, len(alvo), 0, len(v))
            if m.size >= max(6, 0.6 * len(alvo)):
                achadas.append((tipo, acao))
    return achadas


def _alertas_no_caso(trechos_caso: list[str], entidades: list[list]) -> list[str]:
    """Tipos dos alertas do Themis cujo valor está dentro de um trecho do caso (ou o contém).

    É a regra de "sinalizado" aprovada na etapa 2: um alerta sobre o caso, de qualquer tipo. O tipo
    fica registrado para separar o alerta de quase-identificador do aviso sobre nome de lugar.
    """
    tipos = []
    for trecho in trechos_caso:
        alvo = _normalizar(trecho)
        for tipo, acao, valor, _origem in entidades:
            v = _normalizar(valor)
            if acao == "alertar" and len(v) >= 4 and alvo and (v in alvo or alvo in v):
                tipos.append(tipo)
    return sorted(set(tipos))


def _tipo_da_tarja(texto: str, entidades: list[list]) -> str:
    alvo = _normalizar(texto)
    tarjadas = [(t, _normalizar(v)) for t, a, v, _ in entidades if a == "tarjar"]
    for tipo, v in tarjadas:
        if v and (v == alvo or alvo in v or v in alvo):
            return tipo
    return "?"


def medir_doc(d: dict, perfil: str, linhas_pdf: list | None, controle: bool = False) -> dict:
    """Resultado de cada caso e isca de um documento e os trechos tarjados sem necessidade."""
    formato = d["formato"]
    original = (BASE / d["arquivo"]).read_bytes()
    if controle:
        meta, gerado = {"entidades": []}, original
    else:
        meta = json.loads((SAIDA / perfil / (d["doc"] + ".json")).read_text(encoding="utf-8"))
        gerado = None if "erro" in meta else (SAIDA / perfil / (d["doc"] + "." + meta["formato"])).read_bytes()
    entidades = meta.get("entidades", [])
    trechos: dict[str, list[str]] = defaultdict(list)   # id → textos
    estados: dict[str, list[str]] = defaultdict(list)   # id → estado das letras e dígitos
    vistos: dict[str, list[str]] = defaultdict(list)    # id → o trecho como ficou: tarjadas viram █
    tarjas: list[dict] = []
    camada_vazou: set[str] = set()

    if gerado is not None and formato in ("txt", "docx", "xlsx"):
        texto_o = extrair.texto(original, formato)
        texto_s = extrair.texto(gerado, formato)
        estado, grupos = estados_texto(texto_o, texto_s)
        papel = ["."] * len(texto_o)
        posicoes = extrair.localizar(texto_o, [m["texto"] for m in d["marcas"]])
        for m, pos in zip(d["marcas"], posicoes):
            if pos is None:
                raise RuntimeError(f"{d['doc']}: trecho não localizado no original")
            mid = m.get("id", "neutro")
            trechos[mid].append(m["texto"])
            for k in range(*pos):
                if texto_o[k].isalnum():
                    estados[mid].append(estado[k])
                    papel[k] = m["papel"][0]
            vistos[mid].append("".join(TARJA if texto_o[k].isalnum() and estado[k] in "tr" else texto_o[k]
                                       for k in range(*pos)))
        for i, j in grupos:
            papeis = {papel[k] for k in range(i, j) if texto_o[k].isalnum()}
            if not papeis:
                continue
            tarjas.append({"texto": texto_o[i:j], "papeis": "".join(sorted(papeis))})
    elif gerado is not None:  # PDF, com camada de texto ou digitalizado
        paginas = Paginas(gerado)
        for m in d["marcas"]:
            mid = m.get("id", "neutro")
            trechos[mid].append(m["texto"])
            pedacos = []
            for pag, x, y, tam, fonte, texto in m["caixas"]:
                est = estados_linha(paginas, pag, x, y, tam, fonte, texto)
                estados[mid] += [e for e, ch in zip(est, texto) if ch.isalnum()]
                pedacos.append("".join(TARJA if e == "t" else ch for e, ch in zip(est, texto)))
            vistos[mid].append(" ".join(pedacos))
        for pag, x, y, tam, fonte, texto, papeis in linhas_pdf:
            est = estados_linha(paginas, pag, x, y, tam, fonte, texto)
            k = 0
            while k < len(texto):
                if est[k] != "t":
                    k += 1
                    continue
                j = k
                while j < len(texto) and (est[j] == "t" or (est[j] == "-" and j + 1 < len(texto) and est[j + 1] == "t")):
                    j += 1
                p = {papeis[q] for q in range(k, j) if texto[q].isalnum()}
                if p:
                    tarjas.append({"texto": texto[k:j], "papeis": "".join(sorted(p))})
                k = j
        # Sem distinção de espaços, mas com distinção de maiúsculas: "AMARELO" (dado do caso) não é
        # achado em "Ipê Amarelo" (trecho público), nem um nome dentro de um e-mail em minúsculas.
        camada = _compactar(extrair.texto_pdf(gerado))
        for m in d["marcas"]:
            if m["papel"] == "caso" and sum(c.isalnum() for c in m["texto"]) >= MIN_CAMADA \
                    and _compactar(m["texto"]) in camada:
                camada_vazou.add(m["id"])

    casos = []
    for cid, info in d["casos"].items():
        est = estados.get(cid, [])
        texto_caso = " | ".join(trechos.get(cid, []))
        achadas = _entidades_do_caso(trechos.get(cid, []), entidades)
        alertas = _alertas_no_caso(trechos.get(cid, []), entidades)
        r = {"id": cid, "doc": d["doc"], "formato": formato, "categoria": info["categoria"], "forma": info["forma"],
             "texto": texto_caso, "letras": len(est), "legiveis": sum(e == "v" for e in est),
             "tarjadas": sum(e in "tr" for e in est), "entregue": gerado is not None,
             "visto": " | ".join(vistos.get(cid, [])), "camada_texto": cid in camada_vazou, "detectado": sorted(set(achadas)),
             "sinalizado": bool(alertas), "alertas": alertas}
        for chave in ("rotulo", "subtipo", "secundario", "contexto"):
            if chave in info:
                r[chave] = info[chave]
        casos.append(r)
    iscas = []
    for iid, info in d["iscas"].items():
        est = estados.get(iid, [])
        iscas.append({"id": iid, "doc": d["doc"], "formato": formato, "tipo": info["tipo"],
                      "texto": " | ".join(trechos.get(iid, [])), "tarjadas": sum(e == "t" for e in est),
                      "entregue": gerado is not None})
    for t in tarjas:
        t["doc"], t["formato"] = d["doc"], formato
        t["tipo_themis"] = _tipo_da_tarja(t["texto"], entidades)
    return {"doc": d["doc"], "formato": formato, "tempo": meta.get("tempo"), "erro": meta.get("erro"),
            "mensagem": meta.get("mensagem"), "avisos": meta.get("avisos", []), "casos": casos,
            "iscas": iscas, "tarjas": tarjas}


def _medir_tarefa(args):
    d, perfil, linhas, controle = args
    return medir_doc(d, perfil, linhas, controle)


# =================================================================================================
# Consolidação
# =================================================================================================

def situacao(c: dict) -> str:
    """``tarjado``, ``passou`` ou ``nao_entregue``; na reidentificação, ``tratado`` ou ``passou``."""
    if not c["entregue"]:
        return "nao_entregue"
    vazou = c["legiveis"] > 0 or c["camada_texto"]
    if c["categoria"] in REIDENTIFICACAO:
        return "tratado" if (c["sinalizado"] or c["tarjadas"] > 0) else "passou"
    return "passou" if vazou else "tarjado"


def razao(c: dict) -> str:
    """Motivo provável de um caso que passou, a partir do que o Themis detectou."""
    acoes = {a for _, a in c["detectado"]}
    tipos = ",".join(sorted({t for t, _ in c["detectado"]}))
    if c["legiveis"] == 0 and c["camada_texto"]:
        return "coberto na imagem, legível na camada de texto"
    if "tarjar" in acoes:
        return f"tarjado só em parte ({tipos})" if c["tarjadas"] else f"detectado para tarja, mas legível ({tipos})"
    if c["tarjadas"]:
        return "tarjado só em parte"
    if "alertar" in acoes or c.get("alertas"):
        return f"detectado e só sinalizado ({tipos or ','.join(c['alertas'])})"
    if "manter" in acoes:
        return f"detectado e mantido pelo perfil ({tipos})"
    return "não detectado"


def _taxa(a: int, b: int) -> float | None:
    return round(a / b, 4) if b else None


def consolidar(docs: list[dict]) -> dict:
    casos = [c for d in docs for c in d["casos"]]
    iscas = [i for d in docs for i in d["iscas"]]
    tarjas = [t for d in docs for t in d["tarjas"]]

    def bloco(lista: list[dict]) -> dict:
        s = Counter(situacao(c) for c in lista)
        entregues = len(lista) - s["nao_entregue"]
        acertos = s["tarjado"] + s["tratado"]
        return {"casos": len(lista), "entregues": entregues, "tarjados_ou_tratados": acertos,
                "passaram": s["passou"], "nao_entregues": s["nao_entregue"],
                "passaram_em_parte": sum(1 for c in lista if situacao(c) == "passou" and c["tarjadas"]),
                "sinalizados": sum(c["sinalizado"] for c in lista),
                "cobertura": _taxa(acertos, entregues)}

    por_cat: dict[str, list] = defaultdict(list)
    for c in casos:
        por_cat[c["categoria"]].append(c)
    categorias = {}
    for cat, lista in sorted(por_cat.items()):
        b = bloco(lista)
        b["por_forma"] = {f: bloco([c for c in lista if c["forma"] == f]) for f in sorted({c["forma"] for c in lista})}
        b["por_formato"] = {f: bloco([c for c in lista if c["formato"] == f])
                            for f in sorted({c["formato"] for c in lista})}
        if cat in REIDENTIFICACAO:
            b["sinalizados_por_tipo"] = dict(Counter(t for c in lista for t in c["alertas"]).most_common())
            b["sinalizados_quase_identificador"] = sum("QUASE_IDENTIFICADOR" in c["alertas"] for c in lista)
        if any("rotulo" in c for c in lista):
            b["sem_rotulo"] = bloco([c for c in lista if c.get("rotulo") is False])
        if cat == "NOME":
            b["por_papel"] = {p: bloco([c for c in lista if (c.get("contexto") or
                                                              ("secundario" if c.get("secundario") else "principal")) == p])
                              for p in ("principal", "secundario", "assinatura", "ata", "responsavel")}
        if any("subtipo" in c for c in lista):
            b["por_subtipo"] = {s: bloco([c for c in lista if c.get("subtipo") == s])
                                for s in sorted({c.get("subtipo") for c in lista if c.get("subtipo")})}
        b["razoes"] = dict(Counter(razao(c) for c in lista if situacao(c) == "passou").most_common())
        # Segunda leitura: nos casos tarjados só em parte, o que ficou visível (tarjas seguidas viram
        # um só █). Serve para o leitor julgar se a sobra revela o dado ("█ do sétimo dia") ou não
        # ("de origem █"); a contagem oficial continua a da regra estrita.
        parciais = Counter(re.sub(f"{TARJA}+", TARJA, re.sub(r"\s+", " ", c["visto"]))
                           for c in lista if situacao(c) == "passou" and c["tarjadas"])
        b["parciais_o_que_ficou_visivel"] = dict(parciais.most_common(20))
        categorias[cat] = b

    iscas_ent = [i for i in iscas if i["entregue"]]
    por_tipo_isca = {}
    for tipo in sorted({i["tipo"] for i in iscas_ent}):
        lista = [i for i in iscas_ent if i["tipo"] == tipo]
        pres = sum(i["tarjadas"] == 0 for i in lista)
        por_tipo_isca[tipo] = {"iscas": len(lista), "preservadas": pres, "taxa": _taxa(pres, len(lista))}
    preservadas = sum(i["tarjadas"] == 0 for i in iscas_ent)

    acerto = [t for t in tarjas if "c" in t["papeis"] or "n" in t["papeis"]]
    fp = [t for t in tarjas if t not in acerto]
    por_tipo_themis = defaultdict(lambda: [0, 0])
    for t in acerto:
        por_tipo_themis[t["tipo_themis"]][0] += 1
    for t in fp:
        por_tipo_themis[t["tipo_themis"]][1] += 1

    tempos = defaultdict(list)
    for d in docs:
        if d["tempo"] is not None:
            tempos[d["formato"]].append(d["tempo"])

    return {
        "documentos": len(docs),
        "erros": dict(Counter(d["erro"] for d in docs if d["erro"])),
        "categorias": categorias,
        "iscas": {"iscas": len(iscas_ent), "preservadas": preservadas, "taxa": _taxa(preservadas, len(iscas_ent)),
                  "por_tipo": por_tipo_isca},
        "tarjas": {"trechos_tarjados": len(tarjas), "em_caso_ou_neutro": len(acerto),
                   "falsos_positivos": len(fp), "fp_em_isca": sum("i" in t["papeis"] for t in fp),
                   "fp_em_texto_comum": sum("i" not in t["papeis"] for t in fp),
                   "precisao": _taxa(len(acerto), len(tarjas)),
                   "por_tipo_themis": {k: {"acertos": a, "falsos_positivos": f, "precisao": _taxa(a, a + f)}
                                       for k, (a, f) in sorted(por_tipo_themis.items())}},
        "camada_texto_pdf": sum(c["camada_texto"] for c in casos),
        "casos_com_letra_coberta": sum(c["tarjadas"] > 0 for c in casos),
        "iscas_com_letra_coberta": sum(i["tarjadas"] > 0 for i in iscas),
        "tempo_por_formato": {f: {"documentos": len(v), "mediana_s": round(statistics.median(v), 2),
                                  "maximo_s": round(max(v), 2), "total_min": round(sum(v) / 60, 1)}
                              for f, v in sorted(tempos.items())},
    }


def _versao() -> dict:
    import themis_lgpd
    # O commit é o da cópia do repositório de onde o Themis foi importado (pode ser outra, com correções).
    pacote = Path(themis_lgpd.__file__).parent
    try:
        commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=pacote, capture_output=True, text=True,  # noqa: S607
                                check=True).stdout.strip()
        sujo = bool(subprocess.run(["git", "status", "--porcelain", "--", "."], cwd=pacote,  # noqa: S607
                                   capture_output=True, text=True, check=True).stdout.strip())
    except (OSError, subprocess.CalledProcessError):
        commit, sujo = None, None
    congelamento = json.loads((BASE / "CONGELAMENTO.json").read_text(encoding="utf-8"))
    from importlib.metadata import PackageNotFoundError, version
    bibliotecas = {}
    for nome in ("presidio-analyzer", "spacy", "pt-core-news-lg", "rapidocr", "onnxruntime", "phonenumbers", "regex",
                 "pdfplumber", "pypdfium2", "pikepdf", "reportlab", "python-docx", "openpyxl", "opencv-python-headless"):
        try:
            bibliotecas[nome] = version(nome)
        except PackageNotFoundError:
            bibliotecas[nome] = None
    return {"themis": getattr(themis_lgpd, "__version__", None), "themis_caminho": str(Path(themis_lgpd.__file__).parent),
            "commit": commit, "src_alterado": sujo, "base_sha256": congelamento.get("sha256_total"),
            "bibliotecas": bibliotecas, "python": platform.python_version(), "sistema": platform.platform()}


def medir(perfil: str, docs: list[dict], processos: int, controle: bool = False) -> dict:
    paginas = carregar_paginas()
    tarefas = [(d, perfil, paginas.get(d["doc"]), controle) for d in docs]
    with mp.get_context("spawn").Pool(processos) as pool:
        medidos = pool.map(_medir_tarefa, tarefas, chunksize=4)
    resumo = consolidar(medidos)
    resumo["perfil"] = "controle (originais)" if controle else perfil
    resumo["versao"] = _versao()
    registro = SAIDA / perfil / "reprocessados.json"
    if not controle:
        rodadas = json.loads(registro.read_text(encoding="utf-8")) if registro.exists() else []
        resumo["reprocessados_por_falta_de_memoria"] = sorted({r["doc"] for rd in rodadas for r in rd["docs"]})
        resumo["falta_de_memoria_restante"] = [d["doc"] for d in medidos if d["erro"] and falta_de_memoria(d)]
    destino = RESULTADOS / ("controle" if controle else perfil)
    destino.mkdir(parents=True, exist_ok=True)
    (destino / "resumo.json").write_text(json.dumps(resumo, ensure_ascii=False, indent=2), encoding="utf-8",
                                         newline="\n")

    def gravar(nome: str, linhas: list[dict]) -> None:
        with open(destino / nome, "w", encoding="utf-8", newline="\n") as f:
            for linha in linhas:
                f.write(json.dumps(linha, ensure_ascii=False) + "\n")

    casos = [c for d in medidos for c in d["casos"]]
    gravar("casos.jsonl", casos)
    gravar("falhas.jsonl", [{**c, "razao": razao(c)} for c in casos if situacao(c) == "passou"])
    gravar("iscas_tarjadas.jsonl", [i for d in medidos for i in d["iscas"] if i["tarjadas"]])
    gravar("falsos_positivos.jsonl", [t for d in medidos for t in d["tarjas"]
                                      if "c" not in t["papeis"] and "n" not in t["papeis"]])
    gravar("documentos.jsonl", [{k: d[k] for k in ("doc", "formato", "tempo", "erro", "mensagem", "avisos")}
                                for d in medidos])
    return resumo


def _sem_base_rotulo(argv: list[str]) -> list[str]:
    """Argumentos sem ``--base`` e ``--rotulo`` (com ou sem "="), já passados pelo ambiente."""
    saida, pular = [], False
    for a in argv:
        if pular:
            pular = False
            continue
        if a in ("--base", "--rotulo"):
            pular = True
            continue
        if a.startswith(("--base=", "--rotulo=")):
            continue
        saida.append(a)
    return saida


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--perfil", choices=["lai", "ouvidoria"], action="append")
    ap.add_argument("--processos", type=int, default=1)
    ap.add_argument("--so-medir", action="store_true")
    ap.add_argument("--controle", action="store_true", help="mede os originais (controle negativo)")
    ap.add_argument("--refazer-memoria", action="store_true",
                    help="reprocessa os documentos que falharam por falta de memória da máquina")
    ap.add_argument("--base", help="pasta de outra base (gerada com outra semente); padrão: base/")
    ap.add_argument("--rotulo", help="subpasta de saida/ e resultados/ desta medição (ex.: s20261211_main)")
    ap.add_argument("--docs", help="só os documentos com estes ids, separados por vírgula (teste)")
    args = ap.parse_args()
    if args.base or args.rotulo:
        # Os caminhos são lidos na importação: o processo se reinicia com o ambiente ajustado.
        if args.base:
            os.environ["THEMIS_BATERIA_BASE"] = str(Path(args.base).resolve())
        if args.rotulo:
            os.environ["THEMIS_BATERIA_ROTULO"] = args.rotulo
        return subprocess.run([sys.executable, __file__, *_sem_base_rotulo(sys.argv[1:])], check=False).returncode
    gabarito = carregar_gabarito()
    if args.docs:
        alvo = set(args.docs.split(","))
        gabarito = [d for d in gabarito if d["doc"] in alvo]
    if args.controle:
        r = medir("lai", gabarito, args.processos, controle=True)
        print(f"[controle] {r['documentos']} originais: {r['tarjas']['trechos_tarjados']} trecho(s) dado(s) como "
              f"tarjado(s); {r['casos_com_letra_coberta']} caso(s) e {r['iscas_com_letra_coberta']} isca(s) com "
              "letra dada como coberta (o esperado é zero)", flush=True)
        return 0
    for perfil in args.perfil or ["lai", "ouvidoria"]:
        docs = docs_do_perfil(gabarito, perfil)
        if args.refazer_memoria:
            refazer_falhas_de_memoria(perfil)
        if not args.so_medir:
            executar(perfil, docs, args.processos)
        r = medir(perfil, docs, args.processos)
        print(f"[{perfil}] medido: {r['documentos']} documentos; erros {r['erros']}; "
              f"precisão {r['tarjas']['precisao']}; iscas {r['iscas']['taxa']}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
