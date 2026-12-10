import { Tabs } from "@base-ui/react/tabs";
import { useEffect, useState } from "react";
import { api, type Catalogo, dadosIniciais, type Opcoes as OpcoesAnonimizacao, type Saude } from "./api";
import { Opcoes } from "./componentes/Opcoes";
import logoMatheus from "./marcas/matheus-oliveira-negativa-losango-amarelo.svg";

const INICIAIS = dadosIniciais();

const OPCOES_INICIAIS: OpcoesAnonimizacao = {
  perfil: INICIAIS?.catalogo.padrao ?? "",
  modo: "etiqueta",
  preservar_agentes_publicos: false,
  permitir: [],
  bloquear: [],
};

export function App() {
  const [saude, setSaude] = useState<Saude | null>(INICIAIS?.saude ?? null);
  const [catalogo, setCatalogo] = useState<Catalogo | null>(INICIAIS?.catalogo ?? null);
  const [opcoes, setOpcoes] = useState<OpcoesAnonimizacao>(OPCOES_INICIAIS);
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    if (INICIAIS) return; // já vieram na página
    Promise.all([api.saude(), api.catalogo()])
      .then(([s, c]) => {
        setSaude(s);
        setCatalogo(c);
        setOpcoes((o) => ({ ...o, perfil: o.perfil || c.padrao }));
      })
      .catch(() => setErro("Não foi possível falar com o serviço local do Themis."));
  }, []);

  const mudar = (parcial: Partial<OpcoesAnonimizacao>) => setOpcoes((o) => ({ ...o, ...parcial }));

  // Dois blocos verdes, um em cada dobra (regra do design system): o topo, com a capa, e o rodapé.
  return (
    <>
      <header className="verde">
        <div className="conteudo topo">
          <span className="assinatura">
            themis lgpd<span className="losango" aria-hidden />
          </span>
          <span className="dado">
            {saude && <>v{saude.versao} · </>}LGPD · LAI · <b>processamento local</b>
          </span>
        </div>
      </header>

      <main>
        <section className="verde capa">
          <div className="conteudo">
            {saude?.demo && (
              <p className="aviso" role="note">
                <span className="dado">Demonstração pública</span>
                Use só dados fictícios. Para uso real, instale o Themis no seu computador: é gratuito e funciona
                sem internet.
              </p>
            )}
            <p className="dado">Transparência · Privacidade</p>
            <h1>Anonimização de documentos públicos</h1>
            <p className="apoio">
              Tarja nomes, CPF, CNPJ, RG, CNH, PIS, título de eleitor, Cartão SUS, contatos, endereços, dados
              bancários, processos e dados sensíveis (LGPD art. 5º, II), <em>com relatório de fundamentação (LAI
              art. 31).</em>
            </p>
          </div>
        </section>

        <div className="conteudo area-de-trabalho">
          {erro && (
            <p className="erro" role="alert">
              {erro}
            </p>
          )}

          <Opcoes catalogo={catalogo} demo={!!saude?.demo} opcoes={opcoes} mudar={mudar} />

          <Tabs.Root defaultValue="texto" className="abas">
            <Tabs.List className="abas-lista" aria-label="O que anonimizar" activateOnFocus>
              <Tabs.Tab value="texto" className="aba">
                Texto
              </Tabs.Tab>
              <Tabs.Tab value="arquivos" className="aba">
                Arquivos <span className="aba-detalhe">PDF, Office, ODF, HTML, e-mail, imagem, ZIP</span>
              </Tabs.Tab>
              <Tabs.Indicator className="abas-indicador" />
            </Tabs.List>
            {/* Os painéis têm campos focáveis; o próprio painel sai da ordem do Tab. */}
            <Tabs.Panel value="texto" className="painel" tabIndex={-1}>
              <FluxoTexto />
            </Tabs.Panel>
            <Tabs.Panel value="arquivos" className="painel" tabIndex={-1}>
              <p className="em-breve">O envio de arquivos chega na próxima etapa.</p>
            </Tabs.Panel>
          </Tabs.Root>
        </div>
      </main>

      <footer className="verde rodape-verde">
        <div className="conteudo">
          <div className="garantias">
            <p>
              <span className="dado">Privacidade</span>O conteúdo é processado em memória e descartado ao fim da
              sessão. Nada é gravado, registrado em log ou enviado a terceiros.
            </p>
            <p>
              <span className="dado">Revisão humana</span>A ferramenta apoia, mas não substitui, a revisão humana
              do documento antes da publicação.
            </p>
          </div>
          <div className="realizacao">
            <span className="dado">Realização</span>
            <ul className="marcas">
              <li>
                {/* Arquivo oficial da assinatura (horizontal, negativa), com o losango em amarelo a pedido do autor. */}
                <img src={logoMatheus} width={6519} height={1773} alt="matheus oliveira" className="marca-matheus" />
              </li>
              <li>
                {/* Assinatura de Gilson Maciel, com o ponto rubi do próprio site dele. */}
                <span className="marca-gilson">
                  Gilson Maciel
                  <span className="marca-gilson-ponto" aria-hidden>
                    .
                  </span>
                </span>
              </li>
            </ul>
          </div>
          <div className="rodape">
            <span className="dado">Themis LGPD · software livre (MIT) · processamento local</span>
            <a className="dado" href="https://github.com/matheusteixeira-commits/themis-lgpd" rel="noopener noreferrer"
              target="_blank">
              código-fonte
            </a>
          </div>
        </div>
      </footer>
    </>
  );
}

/** Etapa 1 da migração: só o campo e o botão. A revisão trecho a trecho entra na etapa 2. */
function FluxoTexto() {
  const [texto, setTexto] = useState("");
  return (
    <>
      <label className="rotulo" htmlFor="texto">
        Cole o texto
      </label>
      <textarea
        id="texto"
        className="area"
        rows={7}
        value={texto}
        onChange={(e) => setTexto(e.target.value)}
        placeholder="Ex.: Eu, Maria Aparecida Souza, CPF 529.982.247-25, moradora da QNM 12 Conjunto B Casa 4, solicito cópia do processo 00410.002123/2024-11…"
      />
      <div className="acoes">
        <button type="button" className="botao botao-primario" disabled={!texto.trim()}>
          <span className="passo">1</span> Analisar
        </button>
      </div>
    </>
  );
}
