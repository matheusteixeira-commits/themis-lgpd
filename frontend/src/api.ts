// Cliente da API local. Mesma origem da página: sem CORS, sem chave, nada sai da máquina.
//
// O servidor da interface escreve um token de sessão aleatório na <meta name="themis-sessao"> do
// index.html a cada início. Toda chamada o envia em X-Themis-Sessao: sem ele, a API recusa as rotas
// /v1, de modo que outra página aberta no navegador não consegue usá-la. O token fica só na memória
// da página; nunca vai para localStorage, cookie ou URL.
const TOKEN_SESSAO = document.querySelector<HTMLMetaElement>('meta[name="themis-sessao"]')?.content ?? "";

export type Perfil = { nome: string; titulo: string; descricao: string };
export type Catalogo = { perfis: Perfil[]; padrao: string; modos: Record<string, string> };
export type EstadoModelo = "sob_demanda" | "carregando" | "pronto" | "falhou";
export type Saude = { versao: string; demo: boolean; ocr: boolean; modelo?: EstadoModelo };

/** Qualidade medida no conjunto de referência (frações de 0 a 1), para o aviso de revisão humana. */
export type Qualidade = {
  documentos: number;
  documentos_com_escape: number;
  recall_por_dado: number;
  atencao: { rotulo: string; descricao: string; recall: number }[];
};

export type Acao = "tarjar" | "alertar" | "manter";

/**
 * Achado da análise. `inicio` e `fim` contam caracteres Unicode (como o Python), não unidades UTF-16:
 * converta com `posicoes.ts` antes de recortar uma string do JavaScript.
 */
export type Entidade = {
  inicio: number;
  fim: number;
  tipo: string;
  rotulo: string;
  categoria: string;
  acao: Acao;
  score: number;
  base_legal: string;
  motivo: string | null;
  inicio_saida?: number;
  fim_saida?: number;
};

export type ResultadoTexto = {
  texto_anonimizado: string;
  perfil: string;
  modo: string;
  estatisticas: { tarjadas: number; alertas: number };
  entidades: Entidade[];
  avisos: string[];
  id_resultado?: string;
};

export type Decisao = { inicio: number; fim: number; tipo: string; acao: "tarjar" | "alertar" };
export type FormatoRelatorio = "xlsx" | "json" | "nota" | "csv_interno";

export type Opcoes = {
  perfil: string;
  modo: string;
  preservar_agentes_publicos: boolean;
  permitir: string[];
  bloquear: string[];
};

export class ErroApi extends Error {
  constructor(
    mensagem: string,
    readonly status: number,
  ) {
    super(mensagem);
  }
}

async function chamar(caminho: string, init?: RequestInit): Promise<Response> {
  const cabecalhos = new Headers(init?.headers);
  if (TOKEN_SESSAO) cabecalhos.set("X-Themis-Sessao", TOKEN_SESSAO);
  const resposta = await fetch(caminho, {
    ...init,
    headers: cabecalhos,
    credentials: "same-origin",
    cache: "no-store",
  });
  if (!resposta.ok) {
    // A API nunca repete o conteúdo enviado nas mensagens de erro.
    const corpo = await resposta.json().catch(() => ({}));
    throw new ErroApi(mensagemDeErro(corpo, resposta.status), resposta.status);
  }
  return resposta;
}

function mensagemDeErro(corpo: { erro?: unknown }, status: number): string {
  if (status === 401) return "A sessão da interface expirou. Recarregue a página para continuar.";
  if (status === 429) return "Muitos pedidos seguidos. Aguarde um pouco e tente de novo.";
  return typeof corpo.erro === "string" ? corpo.erro : "Não foi possível concluir o pedido.";
}

/** Nome do anexo em `Content-Disposition: attachment; filename*=UTF-8''...`, como a API o envia. */
function nomeDoArquivo(resposta: Response, padrao: string): string {
  const codificado = /filename\*=UTF-8''([^;]+)/i.exec(resposta.headers.get("Content-Disposition") ?? "")?.[1];
  if (!codificado) return padrao;
  try {
    return decodeURIComponent(codificado);
  } catch {
    return padrao;
  }
}

async function pedir<T>(caminho: string, init?: RequestInit): Promise<T> {
  return (await chamar(caminho, init)).json() as Promise<T>;
}

function postar<T>(caminho: string, corpo: unknown, sinal?: AbortSignal): Promise<T> {
  return pedir<T>(caminho, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(corpo),
    signal: sinal,
  });
}

export const api = {
  saude: () => pedir<Saude>("/saude"),
  catalogo: () => pedir<Catalogo>("/v1/perfis"),
  analisar: (texto: string, opcoes: Opcoes, sinal?: AbortSignal) =>
    postar<{ entidades: Entidade[] }>("/v1/analisar", { texto, ...opcoes }, sinal),
  anonimizar: (texto: string, opcoes: Opcoes, decisoes: Decisao[], tarjar_tambem: string[], sinal?: AbortSignal) =>
    postar<ResultadoTexto>(
      "/v1/anonimizar",
      { texto, ...opcoes, decisoes, tarjar_tambem, guardar: true },
      sinal,
    ),
  /** Relatório de um resultado guardado, como arquivo. O nome vem do servidor. */
  relatorio: async (id: string, formato: FormatoRelatorio, confirmar = false) => {
    const resposta = await chamar(`/v1/resultados/${encodeURIComponent(id)}/relatorio`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ formato, confirmar_dados_pessoais: confirmar }),
    });
    return { nome: nomeDoArquivo(resposta, `relatorio.${formato}`), dados: await resposta.blob() };
  },
  /** Descarta um resultado guardado (texto anonimizado e relatórios) antes de ele expirar. */
  descartar: (id: string, aoSair = false) =>
    chamar(`/v1/resultados/${encodeURIComponent(id)}`, { method: "DELETE", keepalive: aoSair }).then(() => undefined),
};

export type DadosIniciais = {
  saude: Saude;
  catalogo: Catalogo;
  qualidade?: Qualidade;
  limites?: { max_caracteres: number };
};

/**
 * Dados que o servidor escreve na página (versão, demonstração, OCR, perfis e modos). Com eles, a
 * primeira renderização já tem o layout final. `null` no servidor de desenvolvimento do Vite, que não
 * os escreve: a página então os busca na API.
 */
export function dadosIniciais(): DadosIniciais | null {
  const conteudo = document.querySelector<HTMLMetaElement>('meta[name="themis-dados"]')?.content;
  if (!conteudo) return null;
  try {
    return JSON.parse(conteudo) as DadosIniciais;
  } catch {
    return null;
  }
}
