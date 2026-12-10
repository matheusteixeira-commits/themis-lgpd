import { Popover } from "@base-ui/react/popover";
import { Select } from "@base-ui/react/select";
import { type RefObject, useId } from "react";
import type { Catalogo, Opcoes as OpcoesAnonimizacao } from "../api";

type Props = {
  catalogo: Catalogo | null;
  demo: boolean;
  opcoes: OpcoesAnonimizacao;
  mudar: (parcial: Partial<OpcoesAnonimizacao>) => void;
  /** Onde as listas e o popover são montados: dentro do <main>, para ficarem num landmark. */
  camada?: RefObject<HTMLDivElement | null>;
};

/** Linha de opções acima do documento: perfil, forma de substituição e o restante num popover. */
export function Opcoes({ catalogo, demo, opcoes, mudar, camada }: Props) {
  const perfis = catalogo?.perfis ?? [];
  // Na demonstração pública, o modo HMAC usaria uma chave do servidor compartilhada entre usuários.
  const modos = Object.entries(catalogo?.modos ?? {}).filter(([m]) => !(demo && m === "hmac"));
  const perfil = perfis.find((p) => p.nome === opcoes.perfil);

  return (
    <section className="opcoes" aria-label="Opções de anonimização">
      {/* Na tela larga, a descrição do perfil ocupa a linha de baixo; na estreita, vem logo após o Perfil. */}
      <div className="opcoes-linha">
        <Escolha
          classe="campo-perfil"
          rotulo="Perfil"
          valor={opcoes.perfil}
          itens={perfis.map((p) => ({ value: p.nome, label: p.titulo }))}
          aoMudar={(perfil) => mudar({ perfil })}
          camada={camada}
        />
        <Escolha
          rotulo="Como substituir"
          valor={opcoes.modo}
          itens={modos.map(([m]) => ({ value: m, label: m }))}
          aoMudar={(modo) => mudar({ modo })}
          detalhe={catalogo?.modos[opcoes.modo]}
          camada={camada}
        />
        <MaisOpcoes opcoes={opcoes} mudar={mudar} camada={camada} />
        {perfil && <p className="opcoes-descricao">{perfil.descricao}</p>}
      </div>
    </section>
  );
}

type Item = { value: string; label: string };

function Escolha(props: {
  rotulo: string;
  valor: string;
  itens: Item[];
  aoMudar: (v: string) => void;
  detalhe?: string;
  classe?: string;
  camada?: Props["camada"];
}) {
  const { rotulo, valor, itens, aoMudar, detalhe, classe, camada } = props;
  return (
    <div className={classe ? `campo ${classe}` : "campo"}>
      <Select.Root items={itens} value={valor} onValueChange={(v) => v && aoMudar(v as string)}>
        <Select.Label className="rotulo">{rotulo}</Select.Label>
        <Select.Trigger className="seletor">
          <Select.Value />
          <Select.Icon className="seletor-seta" aria-hidden>
            <Seta />
          </Select.Icon>
        </Select.Trigger>
        <Select.Portal container={camada}>
          <Select.Positioner className="seletor-posicao" sideOffset={6} alignItemWithTrigger={false}>
            <Select.Popup className="seletor-lista">
              <Select.List>
                {itens.map((item) => (
                  <Select.Item key={item.value} value={item.value} className="seletor-item">
                    <Select.ItemText>{item.label}</Select.ItemText>
                    <Select.ItemIndicator className="seletor-marca" aria-hidden>
                      <span className="losango" />
                    </Select.ItemIndicator>
                  </Select.Item>
                ))}
              </Select.List>
            </Select.Popup>
          </Select.Positioner>
        </Select.Portal>
      </Select.Root>
      {detalhe && <p className="campo-detalhe">{detalhe}</p>}
    </div>
  );
}

function MaisOpcoes({ opcoes, mudar, camada }: Pick<Props, "opcoes" | "mudar" | "camada">) {
  const id = useId();
  const extras = opcoes.permitir.length + opcoes.bloquear.length + (opcoes.preservar_agentes_publicos ? 1 : 0);
  return (
    <Popover.Root>
      <Popover.Trigger className="botao botao-contorno mais-opcoes">
        Mais opções
        {/* Sobreposto ao canto do botão: aparecer não muda a largura dele nem empurra os campos ao lado. */}
        {extras > 0 && (
          <>
            <span className="contagem" aria-hidden>
              {extras}
            </span>
            <span className="so-leitor">, {extras === 1 ? "1 ativa" : `${extras} ativas`}</span>
          </>
        )}
        <Seta />
      </Popover.Trigger>
      <Popover.Portal container={camada}>
        <Popover.Positioner sideOffset={8} align="end" className="popover-posicao">
          <Popover.Popup className="popover">
            <Popover.Title className="popover-titulo">Mais opções</Popover.Title>
            <label className="caixa">
              <input
                type="checkbox"
                checked={opcoes.preservar_agentes_publicos}
                onChange={(e) => mudar({ preservar_agentes_publicos: e.target.checked })}
              />
              <span>
                Manter nomes de agentes públicos em exercício da função
                <small>Ex.: “Secretária de Estado de Saúde, Fulana”. Valide com a área jurídica.</small>
              </span>
            </label>
            <label className="rotulo" htmlFor={`${id}-permitir`}>
              Nunca tarjar <small>um por linha</small>
            </label>
            <textarea
              id={`${id}-permitir`}
              className="area area-pequena"
              rows={3}
              placeholder="Hospital Regional de Taguatinga"
              defaultValue={opcoes.permitir.join("\n")}
              onBlur={(e) => mudar({ permitir: linhas(e.target.value) })}
            />
            <label className="rotulo" htmlFor={`${id}-bloquear`}>
              Sempre tarjar <small>um por linha</small>
            </label>
            <textarea
              id={`${id}-bloquear`}
              className="area area-pequena"
              rows={3}
              placeholder="Projeto Sigilo X"
              defaultValue={opcoes.bloquear.join("\n")}
              onBlur={(e) => mudar({ bloquear: linhas(e.target.value) })}
            />
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}

/** Itens não vazios de uma lista digitada um por linha (no máximo 200, como na API). */
export function linhas(texto: string): string[] {
  return texto
    .split("\n")
    .map((t) => t.trim())
    .filter(Boolean)
    .slice(0, 200);
}

function Seta() {
  return (
    <svg width="10" height="6" viewBox="0 0 10 6" aria-hidden focusable="false">
      <path d="M1 1l4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.5" />
    </svg>
  );
}
