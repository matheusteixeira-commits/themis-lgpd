// Cliente da API local. Mesma origem da página: sem CORS, sem chave, nada sai da máquina.
//
// O servidor da interface escreve um token de sessão aleatório na <meta name="themis-sessao"> do
// index.html a cada início. Toda chamada o envia em X-Themis-Sessao: sem ele, a API recusa as rotas
// /v1, de modo que outra página aberta no navegador não consegue usá-la. O token fica só na memória
// da página; nunca vai para localStorage, cookie ou URL.
const TOKEN_SESSAO = document.querySelector<HTMLMetaElement>('meta[name="themis-sessao"]')?.content ?? "";

export type Perfil = { nome: string; titulo: string; descricao: string };
export type Catalogo = { perfis: Perfil[]; padrao: string; modos: Record<string, string> };
export type Saude = { versao: string; demo: boolean; ocr: boolean };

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

async function pedir<T>(caminho: string, init?: RequestInit): Promise<T> {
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
    throw new ErroApi(corpo.erro ?? "Não foi possível concluir o pedido.", resposta.status);
  }
  return resposta.json() as Promise<T>;
}

export const api = {
  saude: () => pedir<Saude>("/saude"),
  catalogo: () => pedir<Catalogo>("/v1/perfis"),
};

export type DadosIniciais = { saude: Saude; catalogo: Catalogo };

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
