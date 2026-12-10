import { Switch } from "@base-ui/react/switch";
import { type PointerEvent, useEffect, useId, useRef, useState } from "react";
import { api } from "../api";

/** Região de uma página em frações (0 a 1) da largura e da altura exibidas, a partir do canto superior esquerdo. */
export type Regiao = { pagina: number; x0: number; y0: number; x1: number; y1: number };

/** Região no formato da API: `página:x0,y0,x1,y1`, em porcentagem. */
export const regiaoParaApi = (r: Regiao) =>
  `${r.pagina}:${[r.x0, r.y0, r.x1, r.y1].map((v) => Number((v * 100).toFixed(2))).join(",")}`;

const pct = (v: number) => `${Number((v * 100).toFixed(1)).toLocaleString("pt-BR")}%`;

export const descreverRegiao = (r: Regiao) =>
  `Página ${r.pagina}: de ${pct(r.x0)} a ${pct(r.x1)} da largura e de ${pct(r.y0)} a ${pct(r.y1)} da altura`;

const limitar = (v: number) => Math.min(Math.max(v, 0), 1);
/** Arrastos menores que 1% da página em qualquer direção são cliques, não regiões. */
const MINIMO = 0.01;

type Ponto = { x: number; y: number };

type Props = {
  idResultado: string;
  paginas: number;
  /** Largura e altura de cada página: o quadro tem a proporção certa antes de a imagem chegar. */
  tamanhos?: [number, number][];
  regioes: Regiao[];
  /** Regiões já aplicadas no arquivo exibido, no formato da API. */
  aplicadas: ReadonlySet<string>;
  adicionar: (r: Regiao) => void;
  remover: (r: Regiao) => void;
};

/**
 * Pré-visualização paginada do arquivo gerado e tarja manual de regiões (assinaturas, fotos, carimbos):
 * arrastando sobre a página, com Pointer Events, ou digitando as coordenadas em porcentagem. A página
 * vem da API em PNG e é desenhada num <canvas>, sem URL `blob:` (a CSP da interface aceita só 'self').
 */
export function Previa({ idResultado, paginas, tamanhos, regioes, aplicadas, adicionar, remover }: Props) {
  const id = useId();
  const [pagina, setPagina] = useState(1);
  const [imagem, setImagem] = useState<ImageBitmap | null>(null);
  const [carregando, setCarregando] = useState(false);
  const [erro, setErro] = useState<string | null>(null);
  const [marcar, setMarcar] = useState(false);
  const [anuncio, setAnuncio] = useState("");
  const tela = useRef<HTMLCanvasElement>(null);
  const cache = useRef(new Map<string, ImageBitmap>());
  // O arrasto não passa pelo estado do React: o retângulo provisório é movido direto no elemento, sem
  // renderizar a pré-visualização a cada movimento do ponteiro.
  const arrasto = useRef<{ inicio: Ponto; ponteiro: number } | null>(null);
  const retangulo = useRef<HTMLDivElement>(null);

  const atual = Math.min(pagina, paginas);

  // Páginas já baixadas ficam na memória da página enquanto o resultado é o mesmo.
  useEffect(() => {
    for (const [chave, b] of cache.current) {
      if (!chave.startsWith(`${idResultado}:`)) {
        b.close();
        cache.current.delete(chave);
      }
    }
  }, [idResultado]);
  useEffect(() => {
    const paginasGuardadas = cache.current;
    return () => {
      for (const b of paginasGuardadas.values()) b.close();
      paginasGuardadas.clear();
    };
  }, []);

  useEffect(() => {
    const chave = `${idResultado}:${atual}`;
    const pronta = cache.current.get(chave);
    if (pronta) {
      setImagem(pronta);
      setErro(null);
      return;
    }
    const pedido = new AbortController();
    setCarregando(true);
    api
      .pagina(idResultado, atual, pedido.signal)
      .then((png) => createImageBitmap(png))
      .then((b) => {
        cache.current.set(chave, b);
        setImagem(b);
        setErro(null);
      })
      .catch((e) => {
        if (!pedido.signal.aborted) setErro(e instanceof Error ? e.message : "Não foi possível mostrar a página.");
      })
      .finally(() => {
        if (!pedido.signal.aborted) setCarregando(false);
      });
    return () => pedido.abort();
  }, [idResultado, atual]);

  useEffect(() => {
    const c = tela.current;
    if (!c || !imagem) return;
    c.width = imagem.width;
    c.height = imagem.height;
    c.getContext("2d")?.drawImage(imagem, 0, 0);
  }, [imagem]);

  const ponto = (e: PointerEvent<HTMLDivElement>): Ponto => {
    const caixa = e.currentTarget.getBoundingClientRect();
    return { x: limitar((e.clientX - caixa.left) / caixa.width), y: limitar((e.clientY - caixa.top) / caixa.height) };
  };

  const marcarRegiao = (r: Regiao) => {
    adicionar(r);
    setAnuncio(`Região marcada, pendente até anonimizar de novo. ${descreverRegiao(r)}.`);
  };
  const removerRegiao = (r: Regiao) => {
    remover(r);
    setAnuncio(`Região removida. ${descreverRegiao(r)}.`);
  };
  const irPara = (n: number) => {
    setPagina(n);
    setAnuncio(`Página ${n} de ${paginas}.`);
  };

  const desenhar = (inicio: Ponto, fim: Ponto | null) => {
    const el = retangulo.current;
    if (!el) return;
    el.hidden = fim === null;
    if (fim) Object.assign(el.style, estilo(caixa(atual, inicio, fim)));
  };
  const comecar = (e: PointerEvent<HTMLDivElement>) => {
    // Só o ponteiro principal, e um arrasto por vez: um segundo dedo não faz a região pular.
    if (!marcar || e.button !== 0 || !e.isPrimary || arrasto.current) return;
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    const p = ponto(e);
    arrasto.current = { inicio: p, ponteiro: e.pointerId };
    desenhar(p, p);
  };
  const mover = (e: PointerEvent<HTMLDivElement>) => {
    const a = arrasto.current;
    if (a && e.pointerId === a.ponteiro) desenhar(a.inicio, ponto(e));
  };
  const terminar = (e: PointerEvent<HTMLDivElement>) => {
    const a = arrasto.current;
    if (!a || e.pointerId !== a.ponteiro) return;
    arrasto.current = null;
    desenhar(a.inicio, null);
    const r = caixa(atual, a.inicio, ponto(e));
    if (r.x1 - r.x0 >= MINIMO && r.y1 - r.y0 >= MINIMO) marcarRegiao(r);
  };
  const cancelar = (e: PointerEvent<HTMLDivElement>) => {
    const a = arrasto.current;
    if (!a || e.pointerId !== a.ponteiro) return;
    arrasto.current = null;
    desenhar(a.inicio, null);
  };

  const daPagina = regioes.filter((r) => r.pagina === atual);
  const tamanho = tamanhos?.[atual - 1];
  const proporcao = tamanho ? `${tamanho[0]} / ${tamanho[1]}` : imagem ? `${imagem.width} / ${imagem.height}` : "210 / 297";

  return (
    <section className="previa" aria-labelledby={`${id}-titulo`}>
      <h3 id={`${id}-titulo`} className="subtitulo">
        Pré-visualização
      </h3>
      <div className="previa-barra">
        <label className="chave">
          <Switch.Root className="chave-trilho" checked={marcar} onCheckedChange={setMarcar}>
            <Switch.Thumb className="chave-botao" />
          </Switch.Root>
          <span>
            Tarjar regiões manualmente <small>assinaturas, fotos, carimbos</small>
          </span>
        </label>
        {paginas > 1 && (
          <div className="paginacao">
            <button type="button" className="botao-texto" disabled={atual <= 1} onClick={() => irPara(atual - 1)}>
              <span aria-hidden>‹</span> Anterior
            </button>
            <label className="dado paginacao-campo">
              Página
              <input
                type="number"
                min={1}
                max={paginas}
                value={atual}
                onChange={(e) => {
                  const n = Number(e.target.value);
                  if (Number.isInteger(n) && n >= 1 && n <= paginas) irPara(n);
                }}
              />
              de {paginas}
            </label>
            <button
              type="button"
              className="botao-texto"
              disabled={atual >= paginas}
              onClick={() => irPara(atual + 1)}
            >
              Próxima <span aria-hidden>›</span>
            </button>
          </div>
        )}
      </div>
      {/* Sempre visível: se surgisse ao ligar a chave, empurraria a página para baixo bem na hora de desenhar. */}
      <p className="nota-apoio previa-instrucao">
        Com a chave ligada, arraste sobre a página para marcar uma região. Ela é coberta quando você anonimiza o
        arquivo de novo.
      </p>
      <p className="so-leitor" role="status">
        {anuncio}
      </p>

      <div className="previa-folha" style={{ aspectRatio: proporcao }} aria-busy={carregando}>
        <canvas
          ref={tela}
          role="img"
          aria-label={`Página ${atual} de ${paginas} do arquivo anonimizado`}
          className={imagem ? undefined : "previa-vazia"}
        />
        <div
          className={marcar ? "previa-camada previa-marcando" : "previa-camada"}
          onPointerDown={comecar}
          onPointerMove={mover}
          onPointerUp={terminar}
          onPointerCancel={cancelar}
          data-testid="camada-regioes"
        >
          {daPagina.map((r) => (
            <div
              key={regiaoParaApi(r)}
              className={aplicadas.has(regiaoParaApi(r)) ? "regiao" : "regiao regiao-pendente"}
              style={estilo(r)}
              aria-hidden
            />
          ))}
          <div ref={retangulo} className="regiao regiao-desenho" hidden aria-hidden />
        </div>
      </div>
      {erro && (
        <p className="erro" role="alert">
          {erro}
        </p>
      )}

      {marcar && <Coordenadas pagina={atual} adicionar={marcarRegiao} />}

      {regioes.length > 0 && (
        <ul className="regioes" aria-label="Regiões marcadas">
          {regioes.map((r) => {
            const texto = descreverRegiao(r);
            const aplicada = aplicadas.has(regiaoParaApi(r));
            return (
              <li key={regiaoParaApi(r)}>
                <span className={aplicada ? "dado regiao-estado" : "dado regiao-estado regiao-estado-pendente"}>
                  <span aria-hidden>{aplicada ? "■" : "□"}</span> {aplicada ? "aplicada" : "pendente"}
                </span>
                <span>{texto}</span>
                <button
                  type="button"
                  className="botao-texto"
                  aria-label={`Remover região: ${texto}`}
                  onClick={() => removerRegiao(r)}
                >
                  Remover
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

function caixa(pagina: number, a: Ponto, b: Ponto): Regiao {
  const arred = (v: number) => Math.round(v * 10000) / 10000;
  return {
    pagina,
    x0: arred(Math.min(a.x, b.x)),
    y0: arred(Math.min(a.y, b.y)),
    x1: arred(Math.max(a.x, b.x)),
    y1: arred(Math.max(a.y, b.y)),
  };
}

const estilo = (r: Regiao) => ({
  left: `${r.x0 * 100}%`,
  top: `${r.y0 * 100}%`,
  width: `${(r.x1 - r.x0) * 100}%`,
  height: `${(r.y1 - r.y0) * 100}%`,
});

const CAMPOS = [
  ["x0", "Esquerda (%)", "0"],
  ["y0", "Topo (%)", "0"],
  ["x1", "Direita (%)", "100"],
  ["y1", "Base (%)", "100"],
] as const;

/** Região digitada em porcentagem da página, para quem não usa o mouse. */
function Coordenadas({ pagina, adicionar }: { pagina: number; adicionar: (r: Regiao) => void }) {
  const id = useId();
  const [valores, setValores] = useState<Record<string, string>>(
    Object.fromEntries(CAMPOS.map(([k, , v]) => [k, v])),
  );
  const [erro, setErro] = useState<string | null>(null);

  const incluir = () => {
    const [x0, y0, x1, y1] = CAMPOS.map(([k]) => Number(valores[k].replace(",", ".")) / 100);
    const validos = [x0, y0, x1, y1].every((v) => Number.isFinite(v) && v >= 0 && v <= 1);
    if (!validos || x0 >= x1 || y0 >= y1) {
      setErro("A região deve ter início antes do fim, dentro da página (de 0% a 100%).");
      return;
    }
    setErro(null);
    adicionar({ pagina, x0, y0, x1, y1 });
  };

  return (
    <fieldset className="coordenadas">
      <legend className="nota-apoio">
        Ou informe as coordenadas, em porcentagem da página, a partir do canto superior esquerdo:
      </legend>
      <div className="coordenadas-campos">
        {CAMPOS.map(([k, rotulo]) => (
          <label key={k} className="campo-numero">
            <span className="rotulo">{rotulo}</span>
            <input
              type="text"
              inputMode="decimal"
              className="area area-numero"
              value={valores[k]}
              onChange={(e) => setValores({ ...valores, [k]: e.target.value })}
              aria-describedby={erro ? `${id}-erro` : undefined}
            />
          </label>
        ))}
        <button type="button" className="botao botao-contorno" onClick={incluir}>
          Adicionar região na página {pagina}
        </button>
      </div>
      {erro && (
        <p id={`${id}-erro`} className="erro" role="alert">
          {erro}
        </p>
      )}
    </fieldset>
  );
}
