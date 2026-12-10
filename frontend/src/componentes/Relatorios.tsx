import { useId, useState } from "react";
import { api, ErroApi, type FormatoRelatorio } from "../api";
import { baixar } from "../baixar";

const PUBLICAVEIS: { formato: FormatoRelatorio; rotulo: string }[] = [
  { formato: "xlsx", rotulo: "Relatório de tarjamento (XLSX)" },
  { formato: "json", rotulo: "Relatório (JSON)" },
  { formato: "nota", rotulo: "Nota de tarjamento (TXT)" },
];

/**
 * Relatórios de um resultado guardado no servidor local. Os publicáveis não têm os dados originais; o
 * interno (CSV com os valores) só existe fora da demonstração e exige confirmação explícita.
 */
export function Relatorios({ idResultado, demo }: { idResultado: string; demo: boolean }) {
  const [baixando, setBaixando] = useState<FormatoRelatorio | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [confirmado, setConfirmado] = useState(false);
  const id = useId();

  const pedir = async (formato: FormatoRelatorio) => {
    setBaixando(formato);
    setErro(null);
    try {
      const { nome, dados } = await api.relatorio(idResultado, formato, formato === "csv_interno" && confirmado);
      baixar(nome, dados);
    } catch (e) {
      setErro(
        e instanceof ErroApi && e.status === 404
          ? "O resultado expirou. Gere o resultado de novo para baixar os relatórios."
          : e instanceof Error
            ? e.message
            : "Não foi possível gerar o relatório.",
      );
    } finally {
      setBaixando(null);
    }
  };

  return (
    <section className="relatorios" aria-labelledby={`${id}-titulo`}>
      <h3 id={`${id}-titulo`} className="subtitulo">
        Relatórios
      </h3>
      <div className="relatorios-botoes">
        {PUBLICAVEIS.map(({ formato, rotulo }) => (
          <button
            key={formato}
            type="button"
            className="botao botao-contorno"
            onClick={() => pedir(formato)}
            disabled={baixando !== null}
            aria-busy={baixando === formato}
          >
            {rotulo}
          </button>
        ))}
      </div>
      <p className="nota-apoio">
        Estes relatórios <strong>não</strong> contêm os dados originais e podem acompanhar a resposta ao pedido.
      </p>
      {!demo && (
        <details className="interno">
          <summary>Relatório interno com os valores originais</summary>
          <p className="interno-aviso" role="note">
            Este arquivo <strong>contém dados pessoais</strong>. Use apenas internamente; não publique.
          </p>
          <label className="caixa">
            <input type="checkbox" checked={confirmado} onChange={(e) => setConfirmado(e.target.checked)} />
            <span>Entendo e quero gerar</span>
          </label>
          <button
            type="button"
            className="botao botao-contorno"
            disabled={!confirmado || baixando !== null}
            onClick={() => pedir("csv_interno")}
            aria-busy={baixando === "csv_interno"}
          >
            Baixar relatório interno (CSV)
          </button>
        </details>
      )}
      {erro && (
        <p className="erro" role="alert">
          {erro}
        </p>
      )}
    </section>
  );
}
