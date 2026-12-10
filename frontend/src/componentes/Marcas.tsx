import type { ReactNode } from "react";
import type { Acao, Entidade } from "../api";
import { conversor } from "../posicoes";

// Texto com as marcas da revisão e do resultado. Tudo é texto do React (escapado na renderização):
// nenhum trecho do documento vira HTML. A ação nunca depende só da cor: cada marca tem símbolo, estilo
// de sublinhado e rótulo do tipo, e um texto para leitores de tela com a ação, o tipo e a base legal.

type Apresentacao = { simbolo: string; descricao: string; sublinhado: string };

export const ACOES: Record<Acao, Apresentacao> = {
  tarjar: { simbolo: "■", descricao: "será tarjado", sublinhado: "contínuo" },
  alertar: { simbolo: "?", descricao: "alerta para revisão, não será tarjado", sublinhado: "tracejado" },
  manter: { simbolo: "✓", descricao: "mantido", sublinhado: "pontilhado" },
};

/** Base legal e motivo de um achado, em uma linha. */
export function fundamento(e: Pick<Entidade, "base_legal" | "motivo">): string {
  return e.motivo ? `${e.base_legal} (${e.motivo})` : e.base_legal;
}

type Trecho = { inicio: number; fim: number; filho: ReactNode };

/** Intercala o texto simples com os trechos marcados; sobreposições: a primeira marca prevalece. */
function intercalar(texto: string, trechos: Trecho[]): ReactNode[] {
  const partes: ReactNode[] = [];
  let cursor = 0;
  for (const t of [...trechos].sort((a, b) => a.inicio - b.inicio || b.fim - a.fim)) {
    if (t.inicio < cursor) continue;
    if (t.inicio > cursor) partes.push(texto.slice(cursor, t.inicio));
    partes.push(t.filho);
    cursor = t.fim;
  }
  partes.push(texto.slice(cursor));
  return partes;
}

/** Texto original com cada achado marcado pela ação decidida na revisão. */
export function TextoRevisao({
  texto,
  entidades,
  acoes,
}: {
  texto: string;
  entidades: Entidade[];
  acoes: Acao[];
}) {
  const indice = conversor(texto);
  const trechos = entidades.map((e, i): Trecho => {
    const acao = acoes[i];
    const a = ACOES[acao];
    const inicio = indice(e.inicio);
    const fim = indice(e.fim);
    return {
      inicio,
      fim,
      filho: (
        <span key={i} className="marca-grupo">
          <mark className={`marca marca-${acao}`}>{texto.slice(inicio, fim)}</mark>
          <span className="marca-rotulo" aria-hidden>
            {a.simbolo} {e.rotulo}
          </span>
          <span className="so-leitor">
            {` (${e.rotulo}: ${a.descricao}. ${fundamento(e)})`}
          </span>
        </span>
      ),
    };
  });
  return (
    <div className="texto-marcado" role="region" aria-label="Texto com as marcas da revisão" tabIndex={0}>
      {intercalar(texto, trechos)}
    </div>
  );
}

/** Texto anonimizado com as substituições destacadas. */
export function TextoResultado({ texto, entidades }: { texto: string; entidades: Entidade[] }) {
  const indice = conversor(texto);
  const trechos = entidades.flatMap((e, i): Trecho[] => {
    if (e.inicio_saida == null || e.fim_saida == null) return [];
    const inicio = indice(e.inicio_saida);
    const fim = indice(e.fim_saida);
    return [
      {
        inicio,
        fim,
        filho: (
          <span key={i}>
            <mark className="marca marca-substituida">{texto.slice(inicio, fim)}</mark>
            <span className="so-leitor">{` (${e.rotulo} substituído)`}</span>
          </span>
        ),
      },
    ];
  });
  return (
    <div className="texto-marcado" role="region" aria-label="Texto anonimizado" tabIndex={0}>
      {intercalar(texto, trechos)}
    </div>
  );
}

export function Legenda() {
  return (
    <div className="legenda">
      <ul aria-label="Legenda das marcas">
        {(Object.keys(ACOES) as Acao[]).map((acao) => (
          <li key={acao}>
            <mark className={`marca marca-${acao}`} aria-hidden>
              {ACOES[acao].simbolo}
            </mark>{" "}
            {ACOES[acao].descricao[0].toUpperCase() + ACOES[acao].descricao.slice(1)}{" "}
            <span className="legenda-sublinhado">(sublinhado {ACOES[acao].sublinhado})</span>
          </li>
        ))}
      </ul>
      <p>
        A base legal de cada trecho é lida pelos leitores de tela junto com o trecho e consta da tabela de
        revisão.
      </p>
    </div>
  );
}
