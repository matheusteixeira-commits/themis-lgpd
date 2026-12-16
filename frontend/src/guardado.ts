import { useCallback, useEffect, useRef } from "react";
import { api } from "./api";

/**
 * Resultado guardado no servidor local (relatórios e pré-visualização). O anterior é descartado quando
 * outro o substitui, e o atual, quando a pessoa sai da página; o servidor também os apaga depois de um
 * tempo sem uso. Devolve a função que registra o resultado atual (`undefined` para nenhum).
 */
export function useResultadoGuardado(): (id: string | undefined) => void {
  const atual = useRef<string | undefined>(undefined);
  useEffect(() => {
    const sair = () => atual.current && api.descartar(atual.current, true).catch(() => undefined);
    addEventListener("pagehide", sair);
    return () => removeEventListener("pagehide", sair);
  }, []);
  return useCallback((id: string | undefined) => {
    if (atual.current && atual.current !== id) void api.descartar(atual.current).catch(() => undefined);
    atual.current = id;
  }, []);
}
