/**
 * Rótulo de botão que muda durante o processamento ("Analisar" → "Analisando…") sem mudar a largura do
 * botão: os dois textos ocupam a mesma célula, que fica com a largura do maior, e só o atual aparece e é
 * lido. A troca é um esmaecimento curto com desfoque leve, que funde os dois textos. Assim o botão e o que está ao lado dele não se movem no clique nem quando o pedido termina.
 */
export function RotuloTroca({ ocupado, normal, durante }: { ocupado: boolean; normal: string; durante: string }) {
  return (
    <span className="rotulo-troca">
      <span data-oculto={ocupado || undefined} aria-hidden={ocupado || undefined}>
        {normal}
      </span>
      <span data-oculto={!ocupado || undefined} aria-hidden={!ocupado || undefined}>
        {durante}
      </span>
    </span>
  );
}
