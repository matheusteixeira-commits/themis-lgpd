import { type KeyboardEvent, type ReactNode, useLayoutEffect, useRef, useState } from "react";
import {
  type Acao,
  api,
  type Decisao,
  type Entidade,
  type EstadoModelo,
  type Opcoes,
  type Qualidade,
  type ResultadoTexto,
} from "../api";
import { baixar } from "../baixar";
import { useResultadoGuardado } from "../guardado";
import { trecho } from "../posicoes";
import { AvisoRevisao } from "./AvisoRevisao";
import { fundamento, Legenda, TextoResultado, TextoRevisao } from "./Marcas";
import { Relatorios } from "./Relatorios";
import { RotuloTroca } from "./RotuloTroca";

type Props = {
  opcoes: Opcoes;
  demo: boolean;
  modelo?: EstadoModelo;
  qualidade?: Qualidade;
  maxCaracteres?: number;
  /** Perfil e forma de substituição, entre o texto colado e o botão de analisar. */
  configuracao?: ReactNode;
};

type Analise = { assinatura: string; texto: string; entidades: Entidade[] };
type Saida = { assinatura: string; revisao: string; resultado: ResultadoTexto };

/** Itens não vazios de uma lista digitada um por linha (no máximo 200, como na API). */
function linhas(texto: string): string[] {
  return texto
    .split("\n")
    .map((t) => t.trim())
    .filter(Boolean)
    .slice(0, 200);
}

const porcentagem = (v: number) => `${Math.round(v * 100)}%`;

/**
 * Fluxo de texto: colar → 1 · Analisar → 2 · Revise (marcas, legenda e tabela) → "Tarjar também" →
 * 3 · Gerar versão anonimizada → resultado, avisos e downloads. A revisão humana é obrigatória: não há
 * atalho do texto colado direto para o resultado.
 */
export function FluxoTexto({ opcoes, demo, modelo, qualidade, maxCaracteres, configuracao }: Props) {
  const [texto, setTexto] = useState("");
  const [analise, setAnalise] = useState<Analise | null>(null);
  const [tarjar, setTarjar] = useState<boolean[]>([]);
  const [manuais, setManuais] = useState("");
  const [saida, setSaida] = useState<Saida | null>(null);
  const [ocupado, setOcupado] = useState<"analisar" | "gerar" | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [anuncio, setAnuncio] = useState("");
  const pedido = useRef<AbortController | null>(null);
  const tituloRevisao = useRef<HTMLHeadingElement>(null);
  const tituloResultado = useRef<HTMLHeadingElement>(null);
  const focar = useRef<"revisao" | "resultado" | null>(null);

  // A análise e o resultado só valem para o mesmo texto e as mesmas opções.
  const assinatura = JSON.stringify([texto, opcoes]);
  const analiseValida = analise?.assinatura === assinatura ? analise : null;
  const acoes: Acao[] = analiseValida
    ? analiseValida.entidades.map((e, i) => (e.acao === "manter" ? "manter" : tarjar[i] ? "tarjar" : "alertar"))
    : [];
  const revisao = JSON.stringify([acoes, linhas(manuais)]);
  const saidaValida = analiseValida && saida?.assinatura === assinatura ? saida : null;

  // Antes da pintura: a rolagem até o título acontece no mesmo quadro do conteúdo novo, sem um quadro
  // intermediário com o conteúdo deslocado.
  useLayoutEffect(() => {
    if (focar.current === "revisao") tituloRevisao.current?.focus();
    if (focar.current === "resultado") tituloResultado.current?.focus();
    focar.current = null;
  });

  // O resultado guardado no servidor local é descartado quando substituído ou ao sair da página.
  const guardar = useResultadoGuardado();

  const iniciar = () => {
    pedido.current?.abort();
    pedido.current = new AbortController();
    setErro(null);
    return pedido.current.signal;
  };

  const falhou = (e: unknown) => {
    if (e instanceof DOMException && e.name === "AbortError") return;
    setErro(e instanceof Error ? e.message : "Não foi possível concluir o pedido.");
    setAnuncio("");
  };

  const analisar = async () => {
    if (!texto.trim() || ocupado) return;
    const sinal = iniciar();
    setOcupado("analisar");
    setAnuncio("Analisando o texto…");
    try {
      const { entidades } = await api.analisar(texto, opcoes, sinal);
      setAnalise({ assinatura, texto, entidades });
      setTarjar(entidades.map((e) => e.acao === "tarjar"));
      setSaida(null);
      guardar(undefined);
      setManuais("");
      const tarjados = entidades.filter((e) => e.acao === "tarjar").length;
      setAnuncio(`Análise concluída: ${entidades.length} achados, ${tarjados} marcados para tarjar.`);
      focar.current = "revisao";
    } catch (e) {
      falhou(e);
    } finally {
      setOcupado(null);
    }
  };

  const gerar = async () => {
    if (!analiseValida || ocupado) return;
    const sinal = iniciar();
    setOcupado("gerar");
    setAnuncio("Gerando a versão anonimizada…");
    const decisoes: Decisao[] = analiseValida.entidades.flatMap((e, i) =>
      acoes[i] === "manter" ? [] : [{ inicio: e.inicio, fim: e.fim, tipo: e.tipo, acao: acoes[i] as Decisao["acao"] }],
    );
    try {
      const resultado = await api.anonimizar(analiseValida.texto, opcoes, decisoes, linhas(manuais), sinal);
      setSaida({ assinatura, revisao, resultado });
      guardar(resultado.id_resultado);
      const { tarjadas, alertas } = resultado.estatisticas;
      setAnuncio(`Versão anonimizada pronta: ${tarjadas} trechos tarjados, ${alertas} alertas.`);
      focar.current = "resultado";
    } catch (e) {
      falhou(e);
    } finally {
      setOcupado(null);
    }
  };

  // Ctrl+Enter (ou Cmd+Enter) executa o passo do campo em foco.
  const atalho = (acao: () => void) => (e: KeyboardEvent) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      acao();
    }
  };

  const mudarTodos = (valor: boolean) =>
    setTarjar((atual) => atual.map((v, i) => (analiseValida?.entidades[i].acao === "manter" ? v : valor)));

  return (
    <>
      {/* Entrada à esquerda (cerca de 3/4); opções e o botão de executar na lateral, na ordem da jornada. */}
      <div className="entrada-e-opcoes">
        <div className="entrada">
          <label className="rotulo" htmlFor="texto">
            Cole o texto
          </label>
          <textarea
            id="texto"
            className="area"
            rows={7}
            value={texto}
            maxLength={maxCaracteres}
            onChange={(e) => setTexto(e.target.value)}
            onKeyDown={atalho(analisar)}
            aria-describedby="texto-atalho"
            placeholder="Ex.: Eu, Maria Aparecida Souza, CPF 529.982.247-25, moradora da QNM 12 Conjunto B Casa 4, solicito cópia do processo 00410.002123/2024-11…"
          />
        </div>
        <div className="lateral">
          {configuracao}
          <div className="acoes">
            <button
              type="button"
              className="botao botao-primario"
              disabled={!texto.trim() || ocupado !== null}
              aria-busy={ocupado === "analisar"}
              onClick={analisar}
            >
              <span className="passo">1</span>{" "}
              <RotuloTroca ocupado={ocupado === "analisar"} normal="Analisar" durante="Analisando…" />
            </button>
            <span id="texto-atalho" className="dado">
              Ctrl+Enter
            </span>
            <EstadoDoModelo modelo={modelo} />
          </div>
        </div>
      </div>

      <p className="so-leitor" role="status" aria-live="polite">
        {anuncio}
      </p>
      {erro && (
        <p className="erro" role="alert">
          {erro}
        </p>
      )}

      {/* Região viva sempre presente: o aviso que aparece dentro dela é lido pelos leitores de tela. */}
      <div role="status">
        {analise && !analiseValida && (
          <p className="nota-apoio desatualizado">
            O texto ou as opções mudaram desde a análise. Analise de novo para revisar.
          </p>
        )}
      </div>

      {analiseValida && (
        <section className="passo-bloco" aria-labelledby="titulo-revisao">
          <h2 id="titulo-revisao" className="passo-titulo" tabIndex={-1} ref={tituloRevisao}>
            <span className="passo-numero">2 ·</span> Revise
          </h2>
          <AvisoRevisao qualidade={qualidade} />
          {analiseValida.entidades.length === 0 ? (
            <p className="nota-apoio">
              Nenhum dado pessoal encontrado. Leia o texto mesmo assim e use “Tarjar também” para o que escapou.
            </p>
          ) : (
            <>
              <TextoRevisao texto={analiseValida.texto} entidades={analiseValida.entidades} acoes={acoes} />
              <Legenda />
              <TabelaRevisao
                texto={analiseValida.texto}
                entidades={analiseValida.entidades}
                acoes={acoes}
                mudar={(i, v) => setTarjar((atual) => atual.map((x, j) => (j === i ? v : x)))}
                mudarTodos={mudarTodos}
              />
            </>
          )}

          <label className="rotulo rotulo-espacado" htmlFor="manuais">
            Tarjar também <small>um trecho por linha</small>
          </label>
          <textarea
            id="manuais"
            className="area area-pequena"
            rows={3}
            value={manuais}
            onChange={(e) => setManuais(e.target.value)}
            onKeyDown={atalho(gerar)}
          />
          <div className="acoes">
            <button
              type="button"
              className="botao botao-primario"
              disabled={ocupado !== null}
              aria-busy={ocupado === "gerar"}
              onClick={gerar}
            >
              <span className="passo">3</span>{" "}
              <RotuloTroca ocupado={ocupado === "gerar"} normal="Gerar versão anonimizada" durante="Gerando…" />
            </button>
          </div>
        </section>
      )}

      {saidaValida && (
        <section className="passo-bloco" aria-labelledby="titulo-resultado">
          <h2 id="titulo-resultado" className="passo-titulo" tabIndex={-1} ref={tituloResultado}>
            Resultado
          </h2>
          <p className="dado resultado-numeros">
            <b>{saidaValida.resultado.estatisticas.tarjadas}</b> tarjados ·{" "}
            <b>{saidaValida.resultado.estatisticas.alertas}</b> alertas
          </p>
          <div role="status">
            {saidaValida.revisao !== revisao && (
              <p className="nota-apoio desatualizado">
                A revisão mudou depois desta versão. Gere de novo para aplicar as mudanças.
              </p>
            )}
          </div>
          <TextoResultado
            texto={saidaValida.resultado.texto_anonimizado}
            entidades={saidaValida.resultado.entidades}
          />
          {saidaValida.resultado.avisos.length > 0 && (
            <ul className="avisos" aria-label="Avisos">
              {saidaValida.resultado.avisos.map((a) => (
                <li key={a}>{a}</li>
              ))}
            </ul>
          )}
          <div className="acoes">
            <button
              type="button"
              className="botao botao-primario"
              onClick={() =>
                baixar(
                  "texto_anonimizado.txt",
                  new Blob([saidaValida.resultado.texto_anonimizado], { type: "text/plain;charset=utf-8" }),
                )
              }
            >
              Baixar texto anonimizado (TXT)
            </button>
          </div>
          {saidaValida.resultado.id_resultado && (
            <Relatorios idResultado={saidaValida.resultado.id_resultado} demo={demo} />
          )}
        </section>
      )}
    </>
  );
}

export function EstadoDoModelo({ modelo }: { modelo?: EstadoModelo }) {
  const mensagem =
    modelo === "carregando"
      ? "Preparando o modelo de linguagem… A primeira análise espera por ele."
      : modelo === "falhou"
        ? "O modelo de linguagem não carregou: a análise tenta de novo e, sem ele, nomes podem escapar."
        : "";
  return (
    <span className="estado-modelo" role="status">
      {mensagem}
    </span>
  );
}

function TabelaRevisao({
  texto,
  entidades,
  acoes,
  mudar,
  mudarTodos,
}: {
  texto: string;
  entidades: Entidade[];
  acoes: Acao[];
  mudar: (indice: number, tarjar: boolean) => void;
  mudarTodos: (tarjar: boolean) => void;
}) {
  const revisaveis = acoes.filter((a) => a !== "manter");
  const marcados = revisaveis.filter((a) => a === "tarjar").length;
  return (
    <div className="revisao">
      <div className="revisao-topo">
        <p className="dado">
          <b>{marcados}</b> de {revisaveis.length} para tarjar · desmarque para manter o trecho como alerta
        </p>
        <div className="revisao-todos">
          <button type="button" className="botao-texto" onClick={() => mudarTodos(true)}>
            Marcar todos
          </button>
          <button type="button" className="botao-texto" onClick={() => mudarTodos(false)}>
            Desmarcar todos
          </button>
        </div>
      </div>
      <table className="tabela">
        <caption className="so-leitor">Achados da análise: marque o que será tarjado</caption>
        <thead>
          <tr>
            <th scope="col">Tarjar</th>
            <th scope="col">Tipo</th>
            <th scope="col">Trecho</th>
            <th scope="col">Motivo / base legal</th>
            <th scope="col" className="numero">
              Confiança
            </th>
          </tr>
        </thead>
        <tbody>
          {entidades.map((e, i) => {
            const valor = trecho(texto, e.inicio, e.fim);
            const curto = valor.length > 80 ? `${valor.slice(0, 80)}…` : valor;
            return (
              <tr key={i} data-acao={acoes[i]}>
                <td data-rotulo="Tarjar">
                  {acoes[i] === "manter" ? (
                    <span className="mantido">
                      <span aria-hidden>✓</span> mantido pelo perfil
                    </span>
                  ) : (
                    <input
                      type="checkbox"
                      checked={acoes[i] === "tarjar"}
                      onChange={(ev) => mudar(i, ev.target.checked)}
                      aria-label={`Tarjar ${e.rotulo}: ${curto}`}
                    />
                  )}
                </td>
                <td data-rotulo="Tipo">{e.rotulo}</td>
                <td data-rotulo="Trecho" className="trecho">
                  {curto}
                </td>
                <td data-rotulo="Motivo / base legal" className="fundamento">
                  {fundamento(e)}
                </td>
                <td data-rotulo="Confiança" className="numero">
                  {porcentagem(e.score)}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
