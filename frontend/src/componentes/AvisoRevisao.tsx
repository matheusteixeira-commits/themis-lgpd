import { useId } from "react";
import type { Qualidade } from "../api";

const pct = (v: number) => `${(v * 100).toLocaleString("pt-BR", { maximumFractionDigits: 1 })}%`;

/**
 * Aviso de revisão humana com a taxa de escape medida no conjunto de referência e os tipos que mais
 * escapam. Os números vêm do servidor (themis_lgpd.qualidade), conferidos com o benchmark por teste.
 */
export function AvisoRevisao({ qualidade }: { qualidade?: Qualidade }) {
  const id = useId();
  return (
    <aside className="aviso-revisao" aria-labelledby={id}>
      <p id={id} className="dado">
        Revisão humana obrigatória
      </p>
      {qualidade ? (
        <>
          <p>
            Leia o texto inteiro antes de publicar. Nos {qualidade.documentos} documentos de referência,{" "}
            <strong>{pct(qualidade.documentos_com_escape)} tiveram algum dado pessoal que escapou</strong> da
            tarja, embora {pct(qualidade.recall_por_dado)} dos dados tenham sido tarjados.
          </p>
          <p>Atenção redobrada a:</p>
          <ul>
            {qualidade.atencao.map((a) => (
              <li key={a.rotulo}>
                {a.descricao} <span className="dado">{pct(a.recall)} tarjados</span>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p>Leia o texto inteiro antes de publicar: a ferramenta não encontra todos os dados pessoais.</p>
      )}
    </aside>
  );
}
