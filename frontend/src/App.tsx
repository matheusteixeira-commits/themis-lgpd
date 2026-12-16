import { Tabs } from "@base-ui/react/tabs";
import { useEffect, useRef, useState } from "react";
import { api, type Catalogo, dadosIniciais, type Opcoes as OpcoesAnonimizacao, type Saude } from "./api";
import { FluxoArquivos } from "./componentes/FluxoArquivos";
import { FluxoTexto } from "./componentes/FluxoTexto";
import { Opcoes } from "./componentes/Opcoes";
import logoMatheus from "./marcas/matheus-oliveira-negativa-losango-amarelo.svg";

const INICIAIS = dadosIniciais();

type Aba = "texto" | "arquivos";

// Páginas dos autores, nas assinaturas do rodapé.
const SITE_MATHEUS = "https://matheustoliveira.com.br/";
const SITE_GILSON = "https://gilsonmaciel.com.br/";
// Instalação local, oferecida na demonstração pública.
const INSTALAR = "https://github.com/matheusteixeira-commits/themis-lgpd#instale-na-sua-m%C3%A1quina";
const BAIXAR_WINDOWS = "https://github.com/matheusteixeira-commits/themis-lgpd/releases/latest";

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
  const camada = useRef<HTMLDivElement>(null);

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

  // Enquanto o modelo de linguagem carrega em segundo plano, a página consulta o estado a cada 2 s.
  const modelo = saude?.modelo;
  useEffect(() => {
    if (modelo !== "carregando") return;
    const relogio = setInterval(() => {
      api
        .saude()
        .then(setSaude)
        .catch(() => undefined);
    }, 2000);
    return () => clearInterval(relogio);
  }, [modelo]);

  const mudar = (parcial: Partial<OpcoesAnonimizacao>) => setOpcoes((o) => ({ ...o, ...parcial }));
  // As opções são as mesmas para as duas abas; aparecem só na ativa (os painéis ficam montados).
  const [aba, setAba] = useState<Aba>("texto");
  const configuracao = (
    <Opcoes catalogo={catalogo} demo={!!saude?.demo} opcoes={opcoes} mudar={mudar} camada={camada} />
  );
  // THEMIS_CONTATO: um ou mais e-mails, separados por vírgula.
  const contatos = (saude?.contato ?? "")
    .split(",")
    .map((c) => c.trim())
    .filter(Boolean);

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
            {saude?.demo && (
              <>
                {" · "}
                <a href="#demonstracao">demonstração pública</a>
              </>
            )}
          </span>
        </div>
      </header>

      <main>
        <section className="verde capa">
          <div className="conteudo">
            <p className="dado">Transparência · Privacidade</p>
            {/* A tarja de entrada (estilo.css, "capa") cobre e revela o título uma vez, ao abrir a página. */}
            <h1>
              <span className="tarja-entrada">Anonimização de documentos públicos</span>
            </h1>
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

          {/* Jornada: escolher texto ou arquivos, colar ou enviar, escolher perfil e substituição, executar. */}
          <Tabs.Root value={aba} onValueChange={(v) => setAba(v as Aba)} className="abas">
            <Tabs.List className="abas-lista" aria-label="O que anonimizar" activateOnFocus>
              <Tabs.Tab value="texto" className="aba">
                Texto
              </Tabs.Tab>
              <Tabs.Tab value="arquivos" className="aba">
                Arquivos <span className="aba-detalhe">PDF, Office, ODF, HTML, e-mail, imagem, ZIP</span>
              </Tabs.Tab>
              <Tabs.Indicator className="abas-indicador" />
            </Tabs.List>
            {/* Os painéis têm campos focáveis; o próprio painel sai da ordem do Tab. Ficam montados ao trocar
                de aba, para que o texto, os arquivos e a revisão de um não se percam ao abrir o outro. */}
            <Tabs.Panel value="texto" className="painel" tabIndex={-1} keepMounted>
              <FluxoTexto
                opcoes={opcoes}
                demo={!!saude?.demo}
                modelo={modelo}
                qualidade={INICIAIS?.qualidade}
                maxCaracteres={INICIAIS?.limites?.max_caracteres}
                configuracao={aba === "texto" ? configuracao : null}
              />
            </Tabs.Panel>
            <Tabs.Panel value="arquivos" className="painel" tabIndex={-1} keepMounted>
              <FluxoArquivos
                opcoes={opcoes}
                demo={!!saude?.demo}
                ocr={saude?.ocr}
                modelo={modelo}
                qualidade={INICIAIS?.qualidade}
                limites={INICIAIS?.limites}
                configuracao={aba === "arquivos" ? configuracao : null}
              />
            </Tabs.Panel>
          </Tabs.Root>
        </div>
        {/* Listas dos seletores e o popover de "Mais opções" abrem aqui, dentro do landmark principal. */}
        <div ref={camada} />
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
            {saude?.demo && (
              <div id="demonstracao" className="demonstracao" role="note">
                <p>
                  <span className="dado">Demonstração pública</span>Use só dados fictícios. Para uso real,{" "}
                  <a href={INSTALAR} rel="noopener noreferrer" target="_blank">
                    instale o Themis no seu computador
                  </a>
                  : é gratuito e funciona sem internet.
                </p>
                <p className="baixar">
                  <a href={BAIXAR_WINDOWS} rel="noopener noreferrer" target="_blank">
                    Baixar para Windows
                  </a>{" "}
                  · pacote portátil, sem instalar Python
                </p>
                <details className="privacidade">
                  <summary>Aviso de privacidade</summary>
                  <p>
                    Esta demonstração processa o texto e os arquivos enviados apenas em memória, para gerar a versão
                    anonimizada, e os descarta ao fim da sessão. Nada é armazenado, registrado em log ou compartilhado.
                    Não envie documentos reais com dados pessoais: para uso real, instale o Themis LGPD localmente.
                  </p>
                  {contatos.length > 0 && (
                    <p>
                      {contatos.length > 1 ? "Contato dos responsáveis: " : "Contato do responsável: "}
                      {contatos.map((email, i) => (
                        <span key={email}>
                          {i > 0 && ", "}
                          <a href={`mailto:${email}`}>{email}</a>
                        </span>
                      ))}
                    </p>
                  )}
                </details>
              </div>
            )}
          </div>
          <div className="realizacao">
            <span className="dado">Realização</span>
            <ul className="marcas">
              <li>
                {/* Arquivo oficial da assinatura (horizontal, negativa), com o losango em amarelo a pedido do autor. */}
                <a href={SITE_MATHEUS} rel="noopener noreferrer" target="_blank" className="marca-link">
                  <img src={logoMatheus} width={6519} height={1773} alt="matheus oliveira" className="marca-matheus" />
                </a>
              </li>
              <li>
                {/* Assinatura de Gilson Maciel, com o ponto rubi do próprio site dele. */}
                <a href={SITE_GILSON} rel="noopener noreferrer" target="_blank" className="marca-link marca-gilson">
                  Gilson Maciel
                  <span className="marca-gilson-ponto" aria-hidden>
                    .
                  </span>
                </a>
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
