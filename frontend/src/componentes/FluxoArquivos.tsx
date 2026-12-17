import { type DragEvent, type ReactNode, useLayoutEffect, useId, useMemo, useRef, useState } from "react";
import {
  type Achado,
  api,
  type ArquivoGerado,
  type DadosIniciais,
  type EstadoModelo,
  type Opcoes,
  type Qualidade,
  type Resumo,
} from "../api";
import { baixar } from "../baixar";
import { useResultadoGuardado } from "../guardado";
import { AvisoRevisao } from "./AvisoRevisao";
import { EstadoDoModelo } from "./FluxoTexto";
import { fundamento } from "./Marcas";
import { Previa, type Regiao, regiaoParaApi } from "./Previa";
import { Relatorios } from "./Relatorios";
import { RotuloTroca } from "./RotuloTroca";

type Props = {
  opcoes: Opcoes;
  demo: boolean;
  ocr?: boolean;
  modelo?: EstadoModelo;
  qualidade?: Qualidade;
  limites?: DadosIniciais["limites"];
  /** Perfil e forma de substituição, entre os arquivos escolhidos e o botão de anonimizar. */
  configuracao?: ReactNode;
};

/** O que foi enviado na última execução, para avisar das mudanças ainda não aplicadas. */
type Enviado = { opcoes: string; permitir: string; regioes: Regiao[] };
type Execucao = { lote: boolean; gerado: ArquivoGerado; resumo: Resumo; enviado: Enviado };

const MB = 1024 * 1024;
const chaveDo = (a: Pick<Achado, "tipo" | "valor">) => `${a.tipo}␟${a.valor}`;

function tamanho(bytes: number): string {
  if (bytes < MB) return `${Math.max(1, Math.ceil(bytes / 1024))} KB`;
  return `${(bytes / MB).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} MB`;
}

const extensao = (nome: string) => (nome.includes(".") ? `.${nome.split(".").pop()?.toLowerCase()}` : "");

/**
 * Fluxo de arquivos. Um arquivo: Anonimizar arquivo → métricas → pré-visualização paginada, com a tarja
 * manual de regiões → tabela de revisão, em que os trechos desmarcados entram em "Nunca tarjar" na
 * próxima execução → download do arquivo e dos relatórios. Vários arquivos: um ZIP com o manifesto e
 * a situação de cada arquivo. Os arquivos ficam só na memória da página e do servidor local.
 */
export function FluxoArquivos({ opcoes, demo, ocr, modelo, qualidade, limites, configuracao }: Props) {
  const id = useId();
  const maxArquivos = limites?.max_arquivos ?? (demo ? 10 : 50);
  const maxMb = limites?.max_mb ?? (demo ? 5 : 50);
  const aceitas = limites?.extensoes;

  const [arquivos, setArquivos] = useState<File[]>([]);
  const [arrastando, setArrastando] = useState(false);
  const [execucao, setExecucao] = useState<Execucao | null>(null);
  const [regioes, setRegioes] = useState<Regiao[]>([]);
  // Achados vistos neste arquivo, inclusive os que a revisão tirou da tarja (e que somem do resultado).
  const [registro, setRegistro] = useState<Achado[]>([]);
  const [tarjar, setTarjar] = useState<Record<string, boolean>>({});
  const [ocupado, setOcupado] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [anuncio, setAnuncio] = useState("");
  const pedido = useRef<AbortController | null>(null);
  const titulo = useRef<HTMLHeadingElement>(null);
  const focar = useRef(false);
  const guardar = useResultadoGuardado();

  // Antes da pintura: a rolagem até o título acontece no mesmo quadro do conteúdo novo.
  useLayoutEffect(() => {
    if (focar.current) titulo.current?.focus();
    focar.current = false;
  });

  const lote = arquivos.length > 1;
  const total = arquivos.reduce((s, a) => s + a.size, 0);
  const problema = useMemo(() => {
    if (arquivos.length > maxArquivos) return `Envie no máximo ${maxArquivos} arquivos por vez (ou um ZIP).`;
    const recusados = aceitas ? arquivos.filter((a) => !aceitas.includes(extensao(a.name))) : [];
    if (recusados.length) return `Formato não aceito: ${recusados.map((a) => a.name).join(", ")}.`;
    if (total > maxMb * MB) {
      return lote
        ? `Os arquivos somam ${tamanho(total)}; o limite por envio é ${maxMb} MB. Envie em partes.`
        : `O arquivo tem ${tamanho(total)}; o limite é ${maxMb} MB.`;
    }
    return null;
  }, [arquivos, aceitas, maxArquivos, maxMb, total, lote]);

  // Decisões da revisão: trechos que o perfil tarjaria e a pessoa desmarcou.
  const permitir = registro.filter((a) => a.acao === "tarjar" && tarjar[chaveDo(a)] === false).map((a) => a.valor);
  const agora: Enviado = { opcoes: JSON.stringify(opcoes), permitir: JSON.stringify(permitir), regioes };
  const aplicadas = useMemo(() => new Set(execucao?.enviado.regioes.map(regiaoParaApi)), [execucao]);
  const pendencias = execucao ? mudancas(execucao.enviado, agora) : [];

  const escolher = (lista: File[]) => {
    pedido.current?.abort();
    setArquivos(lista);
    setExecucao(null);
    guardar(undefined);
    setRegioes([]);
    setRegistro([]);
    setTarjar({});
    setErro(null);
    setAnuncio("");
  };

  const retirar = (indice: number) => escolher(arquivos.filter((_, i) => i !== indice));

  const anonimizar = async () => {
    if (!arquivos.length || problema || ocupado) return;
    pedido.current?.abort();
    const controle = new AbortController();
    pedido.current = controle;
    const enviado = agora;
    setOcupado(true);
    setErro(null);
    setAnuncio(lote ? `Processando ${arquivos.length} arquivos…` : "Processando o arquivo…");
    try {
      const gerado = lote
        ? await api.anonimizarLote(arquivos, opcoes, controle.signal)
        : await api.anonimizarArquivo(
            arquivos[0],
            opcoes,
            { permitir, bloquear: [], regioes: regioes.map(regiaoParaApi) },
            controle.signal,
          );
      guardar(gerado.id);
      const resumo = await api.resumo(gerado.id, controle.signal);
      setExecucao({ lote, gerado, resumo, enviado });
      if (!lote) {
        setRegistro((antes) => {
          const vistos = new Set(antes.map(chaveDo));
          return [...antes, ...resumo.achados.filter((a) => !vistos.has(chaveDo(a)))];
        });
      }
      setAnuncio(
        lote
          ? `Arquivos anonimizados: ${resumo.tarjados} trechos tarjados.`
          : `Arquivo anonimizado: ${resumo.tarjados} trechos tarjados, ${resumo.para_revisar} alertas.`,
      );
      focar.current = true;
    } catch (e) {
      if (e instanceof DOMException && e.name === "AbortError") return;
      setErro(e instanceof Error ? e.message : "Não foi possível processar o arquivo.");
      setAnuncio("");
    } finally {
      if (pedido.current === controle) setOcupado(false);
    }
  };

  const soltar = (e: DragEvent) => {
    e.preventDefault();
    setArrastando(false);
    if (!ocupado && e.dataTransfer.files.length) escolher(Array.from(e.dataTransfer.files));
  };

  return (
    <>
      {/* Entrada à esquerda (cerca de 3/4); opções e o botão de executar na lateral, na ordem da jornada. */}
      <div className="entrada-e-opcoes">
        <div className="entrada">
          <p className="rotulo" id={`${id}-rotulo`}>
            Envie um ou mais arquivos
          </p>
          <div
            className="soltar"
            data-arrastando={arrastando || undefined}
            onDragOver={(e) => {
              e.preventDefault();
              setArrastando(true);
            }}
            onDragLeave={(e) => {
              // Passar por cima do botão ou do texto dentro da área também dispara dragleave: só sair dela conta.
              if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setArrastando(false);
            }}
            onDrop={soltar}
          >
            <input
              id={`${id}-arquivos`}
              className="soltar-campo"
              type="file"
              multiple
              accept={aceitas?.join(",")}
              aria-describedby={`${id}-rotulo ${id}-limites`}
              disabled={ocupado}
              onChange={(e) => {
                if (e.target.files?.length) escolher(Array.from(e.target.files));
                e.target.value = ""; // permite escolher o mesmo arquivo de novo
              }}
            />
            <label htmlFor={`${id}-arquivos`} className="botao botao-contorno">
              Escolher arquivos
            </label>
            <span className="soltar-texto">ou arraste para cá</span>
            <p id={`${id}-limites`} className="dado soltar-limites">
              PDF, Office, ODF, HTML, e-mail, imagem e ZIP · até {maxMb} MB por envio · até {maxArquivos} arquivos
              {limites?.max_paginas ? <> · PDFs com até {limites.max_paginas} páginas</> : null}
            </p>
            {/* Texto fixo, e não um aviso que surge no clique: nada abaixo do botão se move ao processar. */}
            <p className="nota-apoio soltar-nota">
              {ocr === false
                ? "O OCR não está disponível nesta instalação: PDFs digitalizados e imagens não terão o texto reconhecido."
                : "PDFs digitalizados e imagens passam por OCR e podem levar alguns minutos."}
            </p>
          </div>

          {arquivos.length > 0 && (
            <ul className="escolhidos" aria-label="Arquivos escolhidos">
              {arquivos.map((a, i) => (
                <li key={`${a.name}-${a.size}-${a.lastModified}-${i}`}>
                  <span className="escolhido-nome">{a.name}</span>
                  <span className="dado">{tamanho(a.size)}</span>
                  <button
                    type="button"
                    className="botao-texto"
                    aria-label={`Retirar ${a.name}`}
                    disabled={ocupado}
                    onClick={() => retirar(i)}
                  >
                    Retirar
                  </button>
                </li>
              ))}
            </ul>
          )}
          {problema && (
            <p className="erro" role="alert">
              {problema}
            </p>
          )}

        </div>
        <div className="lateral">
          {configuracao}
          <div className="acoes">
            <button
              type="button"
              className="botao botao-primario"
              disabled={!arquivos.length || !!problema || ocupado}
              aria-busy={ocupado}
              onClick={anonimizar}
            >
              <RotuloTroca
                ocupado={ocupado}
                normal={lote ? `Anonimizar ${arquivos.length} arquivos` : "Anonimizar arquivo"}
                durante="Processando…"
              />
            </button>
            <EstadoDoModelo modelo={modelo} />
          </div>
        </div>
      </div>
      {lote && !execucao && (
        <p className="nota-apoio">
          O resultado é um ZIP com os arquivos anonimizados e o manifesto. Para revisar trecho a trecho ou tarjar
          regiões, envie um arquivo por vez.
        </p>
      )}

      <p className="so-leitor" role="status" aria-live="polite">
        {anuncio}
      </p>
      {erro && (
        <p className="erro" role="alert">
          {erro}
        </p>
      )}

      {execucao && (
        <section className="passo-bloco" aria-labelledby={`${id}-resultado`}>
          <h2 id={`${id}-resultado`} className="passo-titulo" tabIndex={-1} ref={titulo}>
            Resultado
          </h2>
          {execucao.lote ? (
            <ResultadoLote execucao={execucao} qualidade={qualidade} />
          ) : (
            <>
              <p className="dado resultado-numeros">
                <b>{execucao.resumo.tarjados}</b> tarjados · <b>{execucao.resumo.para_revisar}</b> alertas ·{" "}
                <b>{execucao.enviado.regioes.length}</b> {execucao.enviado.regioes.length === 1 ? "região" : "regiões"}{" "}
                à mão
              </p>
              <Avisos avisos={execucao.resumo.avisos} />
              {execucao.resumo.paginas > 0 && (
                <Previa
                  idResultado={execucao.gerado.id}
                  paginas={execucao.resumo.paginas}
                  tamanhos={execucao.resumo.tamanhos}
                  regioes={regioes}
                  aplicadas={aplicadas}
                  adicionar={(r) =>
                    setRegioes((atual) =>
                      atual.some((x) => regiaoParaApi(x) === regiaoParaApi(r)) ? atual : [...atual, r],
                    )
                  }
                  remover={(r) => setRegioes((atual) => atual.filter((x) => regiaoParaApi(x) !== regiaoParaApi(r)))}
                />
              )}
              <AvisoRevisao qualidade={qualidade} />
              <TabelaArquivo
                achados={registro}
                tarjar={tarjar}
                mudar={(chave, valor) => setTarjar((atual) => ({ ...atual, [chave]: valor }))}
              />
            </>
          )}

          {/* Sempre presente, com o botão reservando o lugar: quando as mudanças são aplicadas, o botão de
              baixar não sobe para onde estava o "Anonimizar de novo". */}
          <div className="pendente" data-ativo={pendencias.length > 0 || undefined}>
            <p role="status">
              {pendencias.length > 0
                ? `Há mudanças ainda não aplicadas (${pendencias.map((p) => NOMES[p]).join(", ")}): anonimize de novo ` +
                  `para incluí-las. ${execucao.lote ? "O ZIP" : "O arquivo"} para baixar ainda é o anterior.`
                : execucao.lote
                  ? "Sem mudanças pendentes: o ZIP para baixar segue as opções acima."
                  : "Sem mudanças pendentes: o arquivo para baixar segue as opções, as regiões e a revisão acima."}
            </p>
            <button
              type="button"
              className="botao botao-primario"
              disabled={ocupado || pendencias.length === 0}
              data-oculto={pendencias.length === 0 || undefined}
              aria-busy={ocupado}
              onClick={anonimizar}
            >
              <RotuloTroca ocupado={ocupado} normal="Anonimizar de novo" durante="Processando…" />
            </button>
          </div>

          <div className="acoes baixar-arquivo">
            <button
              type="button"
              className="botao botao-primario botao-longo"
              onClick={() => baixar(execucao.gerado.nome, execucao.gerado.dados)}
            >
              {execucao.lote ? "Baixar arquivos anonimizados (ZIP, com manifesto)" : `Baixar ${execucao.gerado.nome}`}
            </button>
          </div>
          <Relatorios idResultado={execucao.gerado.id} demo={demo} />
        </section>
      )}
    </>
  );
}

type Pendencia = "regioes" | "revisao" | "opcoes";

function mudancas(enviado: Enviado, agora: Enviado): Pendencia[] {
  const lista: Pendencia[] = [];
  if (JSON.stringify(enviado.regioes) !== JSON.stringify(agora.regioes)) lista.push("regioes");
  if (enviado.permitir !== agora.permitir) lista.push("revisao");
  if (enviado.opcoes !== agora.opcoes) lista.push("opcoes");
  return lista;
}

const NOMES: Record<Pendencia, string> = {
  regioes: "regiões marcadas",
  revisao: "revisão da tabela",
  opcoes: "opções",
};

function Avisos({ avisos }: { avisos: string[] }) {
  if (!avisos.length) return null;
  return (
    <ul className="avisos" aria-label="Avisos">
      {avisos.map((a) => (
        <li key={a}>{a}</li>
      ))}
    </ul>
  );
}

function TabelaArquivo({
  achados,
  tarjar,
  mudar,
}: {
  achados: Achado[];
  tarjar: Record<string, boolean>;
  mudar: (chave: string, tarjar: boolean) => void;
}) {
  const id = useId();
  if (!achados.length) {
    return (
      <p className="nota-apoio">
        Nenhum dado pessoal encontrado. Confira o arquivo mesmo assim e use “Sempre tarjar”, em Mais opções, para o
        que escapou.
      </p>
    );
  }
  const revisaveis = achados.filter((a) => a.acao === "tarjar");
  const marcados = revisaveis.filter((a) => tarjar[chaveDo(a)] !== false).length;
  return (
    <section className="revisao" aria-labelledby={`${id}-titulo`}>
      <h3 id={`${id}-titulo`} className="subtitulo">
        Revisão
      </h3>
      <div className="revisao-topo">
        <p className="dado">
          <b>{marcados}</b> de {revisaveis.length} para tarjar · desmarque o que não deve ser tarjado e anonimize de
          novo
        </p>
        <div className="revisao-todos">
          <button type="button" className="botao-texto" onClick={() => revisaveis.forEach((a) => mudar(chaveDo(a), true))}>
            Marcar todos
          </button>
          <button
            type="button"
            className="botao-texto"
            onClick={() => revisaveis.forEach((a) => mudar(chaveDo(a), false))}
          >
            Desmarcar todos
          </button>
        </div>
      </div>
      <table className="tabela">
        <caption className="so-leitor">Achados do arquivo: desmarque o que não deve ser tarjado</caption>
        <thead>
          <tr>
            <th scope="col">Tarjar</th>
            <th scope="col">Tipo</th>
            <th scope="col">Trecho</th>
            <th scope="col">Motivo / base legal</th>
            <th scope="col" className="numero">
              Vezes
            </th>
          </tr>
        </thead>
        <tbody>
          {achados.map((a) => {
            const chave = chaveDo(a);
            const curto = a.valor.length > 80 ? `${a.valor.slice(0, 80)}…` : a.valor;
            const marcado = a.acao === "tarjar" && tarjar[chave] !== false;
            return (
              <tr key={chave} data-acao={a.acao === "tarjar" ? (marcado ? "tarjar" : "alertar") : "alertar"}>
                <td data-rotulo="Tarjar">
                  {a.acao === "tarjar" ? (
                    <input
                      type="checkbox"
                      checked={marcado}
                      onChange={(e) => mudar(chave, e.target.checked)}
                      aria-label={`Tarjar ${a.rotulo}: ${curto}`}
                    />
                  ) : (
                    <span className="alerta-rotulo">
                      <span aria-hidden>?</span> alerta
                    </span>
                  )}
                </td>
                <td data-rotulo="Tipo">{a.rotulo}</td>
                <td data-rotulo="Trecho" className="trecho">
                  {curto}
                </td>
                <td data-rotulo="Motivo / base legal" className="fundamento">
                  {fundamento(a)}
                </td>
                <td data-rotulo="Vezes" className="numero">
                  {a.ocorrencias || "—"}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="nota-apoio">
        Os desmarcados entram em “Nunca tarjar” na próxima execução. Para tarjar um alerta ou outro trecho, use
        “Sempre tarjar”, em Mais opções.
      </p>
    </section>
  );
}

function ResultadoLote({ execucao, qualidade }: { execucao: Execucao; qualidade?: Qualidade }) {
  const arquivos = execucao.resumo.arquivos ?? [];
  const anonimizados = arquivos.filter((a) => a.situacao === "anonimizado").length;
  return (
    <>
      <p className="dado resultado-numeros">
        <b>{anonimizados}</b> {anonimizados === 1 ? "arquivo anonimizado" : "arquivos anonimizados"} ·{" "}
        <b>{arquivos.length - anonimizados}</b> removidos · <b>{execucao.resumo.tarjados}</b> trechos tarjados
      </p>
      <Avisos avisos={execucao.resumo.avisos} />
      <AvisoRevisao qualidade={qualidade} />
      <table className="tabela tabela-lote">
        <caption className="so-leitor">Situação de cada arquivo, como no manifesto do ZIP</caption>
        <thead>
          <tr>
            <th scope="col">Arquivo</th>
            <th scope="col">Situação</th>
            <th scope="col">Motivo</th>
            <th scope="col" className="numero">
              Tarjados
            </th>
          </tr>
        </thead>
        <tbody>
          {arquivos.map((a, i) => (
            <tr key={`${a.arquivo}-${i}`} data-situacao={a.situacao}>
              <td data-rotulo="Arquivo" className="trecho">
                {a.arquivo}
              </td>
              <td data-rotulo="Situação">
                <span aria-hidden>{a.situacao === "anonimizado" ? "✓" : "■"}</span> {a.situacao}
              </td>
              <td data-rotulo="Motivo" className="fundamento">
                {a.motivo ?? ""}
              </td>
              <td data-rotulo="Tarjados" className="numero">
                {a.tarjados}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
