// Download de um arquivo gerado na própria página. O conteúdo fica só na memória do navegador: o
// endereço blob: é revogado logo depois do clique, e nada é gravado fora da pasta que a pessoa escolher.

export function baixar(nome: string, dados: Blob): void {
  const url = URL.createObjectURL(dados);
  const link = document.createElement("a");
  link.href = url;
  link.download = nome;
  link.rel = "noopener";
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
