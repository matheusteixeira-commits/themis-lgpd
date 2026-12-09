// Cliente da API local. Mesma origem da página: sem CORS, sem chave, nada sai da máquina.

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
  const resposta = await fetch(caminho, { ...init, credentials: "same-origin", cache: "no-store" });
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
