// Posições da API (caracteres Unicode, como no Python) convertidas para índices de string do JavaScript
// (unidades UTF-16). Sem a conversão, um emoji ou outro caractere fora do plano básico antes de um
// achado deslocaria todas as marcas seguintes.

/** Converte posições em caracteres Unicode para índices UTF-16 de `texto`. */
export function conversor(texto: string): (posicao: number) => number {
  // Caso comum: sem pares substitutos, as duas contagens coincidem.
  if (!/[\uD800-\uDBFF]/.test(texto)) return (p) => Math.max(0, Math.min(p, texto.length));
  const indices: number[] = [];
  let i = 0;
  for (const caractere of texto) {
    indices.push(i);
    i += caractere.length;
  }
  indices.push(i);
  return (p) => indices[Math.max(0, Math.min(p, indices.length - 1))];
}

/** Trecho `[inicio, fim)` de `texto`, com posições em caracteres Unicode. */
export function trecho(texto: string, inicio: number, fim: number): string {
  const indice = conversor(texto);
  return texto.slice(indice(inicio), indice(fim));
}
