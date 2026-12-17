# Configuração

Há dois níveis de configuração:

* **do órgão** — perfis, listas, cargos, tipos e reconhecedores próprios —, num arquivo `themis.toml`
  aplicado igualmente pela CLI, pela API e pela interface;
* **do serviço** — limites, autenticação, processos —, por variáveis de ambiente com o prefixo
  `THEMIS_`, lidas em `src/themis_lgpd/config.py` quando a API ou a interface é iniciada.

Os valores padrão são os seguros para uso local. A biblioteca Python não lê variáveis de ambiente:
recebe a configuração pelos parâmetros do `Anonimizador` e de `anonimizar_arquivo` (ou por
`themis_lgpd.configuracao.carregar(caminho).argumentos()`).

## Configuração do órgão (`themis.toml`)

O arquivo é indicado com `--config` na CLI ou na variável `THEMIS_CONFIG` (CLI, API e interface). O
exemplo comentado [exemplos/orgao.toml](../exemplos/orgao.toml) mostra todas as seções:

| Seção | Conteúdo |
|---|---|
| `[padrao]` | `perfil`, `modo`, `preservar_agentes_publicos`, `usar_ner`, `ocr` usados quando a chamada não indica outros |
| `[listas]` | `permitir` e `bloquear` (listas de termos) e `permitir_arquivo`/`bloquear_arquivo` (arquivos de texto, um termo por linha, com caminho relativo ao `themis.toml`) |
| `[agentes_publicos]` | `cargos`: cargos do órgão somados aos que o Themis reconhece ("superintendente regional de ensino") |
| `[[tipos]]` | Tipos de dado próprios: `codigo`, `nome`, `categoria`, `etiqueta`, `prioridade` |
| `[[reconhecedores]]` | Regras próprias: `nome`, `tipo`, `regex` (com `grupo` nomeado para delimitar o dado), `score`, `contexto`, `contexto_obrigatorio`, `janela`, `validador` (`cpf`, `cnpj`, `pis`, `titulo_eleitor`, `cns`, `cnh`, `renavam`, `processo_cnj`, `luhn`, `ano_plausivel`), `score_invalido`, `ignorar_caixa` |
| `[perfis.<nome>]` | Perfis derivados de um perfil do Themis (`base`), com `regras` por categoria (`tarjar`, `alertar`, `manter`, `vinculado`), `score_minimo`, `score_alerta` e `tarjar_sensivel_sempre` |

Os reconhecedores próprios entram no registro do Presidio como os reconhecedores do Themis e seguem a
mesma política de decisão, propagação e verificação final. Um erro no arquivo — campo desconhecido,
expressão regular inválida ou que aceite texto vazio, tipo ou categoria inexistente, perfil sem base —
interrompe a execução com a indicação da seção e do campo: uma regra de proteção ignorada em silêncio
seria um vazamento. A API e a interface não iniciam com um arquivo inválido.

Na CLI, as opções informadas na linha de comando prevalecem sobre o `[padrao]`, e as listas de
permissão e de bloqueio são somadas às do arquivo. O manifesto de lote registra um resumo da
configuração efetiva: um lote retomado com outro `themis.toml` refaz os arquivos.

## Perfis

| Perfil | Finalidade |
|---|---|
| `lai` (padrão) | Publicação de respostas e documentos: tarja identificadores e dados sensíveis ligados a pessoas; cidades, CNPJ e termos genéricos viram alerta |
| `identificadores` | Somente o que identifica diretamente a pessoa; dados sensíveis viram alerta (bases de dados, pesquisa) |
| `saude` | Como `lai`, mas tarja qualquer menção a doenças, tratamentos e condições de saúde |
| `ouvidoria` | Manifestações de ouvidoria: preserva a identidade do manifestante (Lei nº 13.460/2017, art. 10, § 7º) tarjando também cidade, lotação, função e turno e demais quase-identificadores |
| `educacao` | Documentos escolares: RA, matrícula, dados de crianças e adolescentes (LGPD, art. 14; ECA, art. 17), turma, série e saúde de estudantes sempre tarjados |
| `maxima` | Tarja tudo o que for detectado, inclusive cidades, CNPJ e URLs |

A regra de cada perfil por categoria está em [TIPOS_DE_DADOS.md](TIPOS_DE_DADOS.md).

## Variáveis da API e da interface

| Variável | Padrão | Padrão com `THEMIS_DEMO=true` | Efeito |
|---|---|---|---|
| `THEMIS_DEMO` | `false` | — | Modo de demonstração pública: reduz os limites, exibe a faixa "não envie documentos reais", desativa o modo `hmac`, o relatório com valores e a documentação interativa da API |
| `THEMIS_CONTATO` | vazio | — | Contato dos responsáveis por uma instância pública: um ou mais e-mails, separados por vírgula, mostrados no aviso de privacidade da demonstração (rodapé) e em `/saude`; vazio omite a linha de contato |
| `THEMIS_MAX_CARACTERES` | `500000` | `20000` | Tamanho máximo do texto por requisição (API e campo de texto da interface) |
| `THEMIS_MAX_MB` | `50` | `5` | Tamanho máximo de arquivo e de corpo de requisição, em MB; também é o limite de envio da interface (um arquivo ou vários somados) |
| `THEMIS_MAX_PAGINAS` | `500` | `10` | Número máximo de páginas de PDF |
| `THEMIS_LIMITE_REQ_MINUTO` | `120` | `10` | Requisições `POST` por minuto por endereço IP na API |
| `THEMIS_CONCORRENCIA` | `2` | `2` | Processamentos simultâneos na API; os excedentes aguardam até 15 segundos e recebem 503 |
| `THEMIS_TIMEOUT_S` | `300` | `60` | Tempo máximo de processamento por requisição na API, em segundos |
| `THEMIS_CHAVES_API` | vazio | vazio | Chaves aceitas no cabeçalho `X-API-Key`, separadas por vírgula. Vazio: API sem autenticação |
| `THEMIS_CORS_ORIGENS` | vazio | vazio | Origens autorizadas a chamar a API pelo navegador, separadas por vírgula. Vazio: CORS desativado |
| `THEMIS_DOCS` | `true` | `false` | Publica a documentação interativa (`/docs` e `/openapi.json`) |
| `THEMIS_CONFIAR_PROXY` | `false` | `false` | Usa o primeiro endereço de `X-Forwarded-For` como IP do cliente. Habilite somente atrás de proxy reverso confiável |
| `THEMIS_HOSTS` | `127.0.0.1,localhost,::1` | `127.0.0.1,localhost,::1` | Nomes aceitos no cabeçalho `Host` da API (proteção contra *DNS rebinding*). Atrás de um proxy, inclua o domínio público; `*` desativa a verificação |
| `THEMIS_TOKEN_SESSAO` | vazio | vazio | Token exigido no cabeçalho `X-Themis-Sessao` em todas as rotas `/v1` da API. Vazio: sem exigência |
| `THEMIS_USAR_NER` | `true` | `true` | Usa o modelo de linguagem no reconhecimento de nomes |
| `THEMIS_MODELO_SPACY` | `pt_core_news_lg` | `pt_core_news_lg` | Pacote do modelo spaCy |
| `THEMIS_CONFIG` | vazio | vazio | Arquivo `themis.toml` da configuração do órgão |
| `THEMIS_PROCESSOS` | `1` | `1` | Processos de análise da API (`themis api --processos`). A concorrência passa a ser o maior entre este valor e `THEMIS_CONCORRENCIA` |
| `THEMIS_ISOLAR` | `true` | `true` | Cada análise da API, da interface e do lote roda num processo de trabalho, com o próprio modelo (cerca de 1 GB por processo), encerrado à força quando passa do tempo (`THEMIS_TIMEOUT_S`, `THEMIS_TAREFA_TIMEOUT_S`, `THEMIS_TIMEOUT_ARQUIVO_S`) ou da memória (`THEMIS_MEMORIA_MB`); a vaga volta na hora. `false` analisa no próprio processo, sem esses limites |
| `THEMIS_MEMORIA_MB` | `4096` | `1400` | Memória máxima de um processo de trabalho, incluído o modelo de linguagem; acima dela, a análise é interrompida (422 na API, arquivo rejeitado no lote). Também o padrão de `--limite-memoria` na CLI |
| `THEMIS_MAX_CELULAS` | `2000000` | `2000000` | Maior aba de planilha aceita (linhas × colunas, da coluna A); acima disso, o arquivo é recusado |
| `THEMIS_MAX_PIXELS_DOCUMENTO` | `200000000` | `200000000` | Soma dos pixels das páginas de um TIFF ou das imagens analisadas de um documento; acima disso, o arquivo é recusado |
| `THEMIS_PAGINAS_PARALELAS` | `2` | `2` | Páginas de PDF rasterizadas em paralelo (cada uma ocupa centenas de MB durante a composição) |
| `THEMIS_TIMEOUT_ARQUIVO_S` | `1800` | `1800` | Tempo máximo de análise de cada arquivo na linha de comando (`--limite-tempo`) |
| `THEMIS_MAX_TAREFAS` | `20` | `2` | Tarefas assíncronas (`/v1/tarefas`) mantidas em memória ao mesmo tempo, incluídas as concluídas ainda não baixadas; acima disso, 503. Cada cliente mantém no máximo metade; acima disso, 429 |
| `THEMIS_TAREFA_TTL_S` | `900` | `900` | Tempo, em segundos, em que o resultado de uma tarefa concluída aguarda o download antes de ser apagado da memória; também o prazo, sem uso, de um resultado guardado para a revisão |
| `THEMIS_MAX_RESULTADOS` | `20` | `10` | Resultados guardados em memória para a revisão na interface (`guardar` em `/v1/anonimizar` e `/v1/arquivos/anonimizar`); acima disso, é apagado o usado há mais tempo do cliente que guarda mais resultados |
| `THEMIS_TAREFA_TIMEOUT_S` | `3600` | `300` | Tempo máximo de processamento de uma tarefa assíncrona, em segundos |
| `THEMIS_SOFFICE` | vazio | vazio | Executável do LibreOffice usado para converter `.doc`, `.xls`, `.ppt` e `.rtf` (também na CLI). Vazio: procura nas pastas absolutas do `PATH`, sem a pasta atual, e nos locais de instalação padrão |
| `THEMIS_TESSERACT` | vazio | vazio | Executável do Tesseract usado no OCR (também na CLI). Vazio: procura nas pastas absolutas do `PATH`, sem a pasta atual, e no local de instalação padrão do Windows |

Valores booleanos aceitam `1`, `true`, `sim`, `yes` e `on` (sem distinção de caixa) como verdadeiro;
qualquer outro valor é falso. Valores numéricos inválidos são substituídos pelo padrão.

Os limites efetivamente aplicados por cada interface:

| Limite | API | Interface |
|---|---|---|
| `THEMIS_MAX_CARACTERES` | Validação do campo `texto` | Campo de texto |
| `THEMIS_MAX_MB` | Corpo e arquivo (413) | Envio de arquivo |
| `THEMIS_MAX_PAGINAS` | Arquivos PDF | Arquivos PDF |
| `THEMIS_LIMITE_REQ_MINUTO`, `THEMIS_CONCORRENCIA`, `THEMIS_TIMEOUT_S` | Sim | Sim¹ |

¹ A interface usa a mesma API e está sujeita aos mesmos limites, por cliente (endereço de origem, ou
`X-Forwarded-For` com `THEMIS_CONFIAR_PROXY`). Não há limite de análises por hora. Na demonstração
pública, o proxy aplica também limites próprios ([DEPLOY.md](DEPLOY.md)).

## Variáveis da linha de comando

| Variável | Uso |
|---|---|
| `THEMIS_CHAVE_HMAC` | Chave do modo `hmac` em `themis anonimizar --modo hmac` e `themis analisar --modo hmac`. Sem ela, uma chave aleatória é gerada a cada execução e os códigos não se repetem entre execuções |
| `THEMIS_SENHA_COFRE` | Senha do cofre em `themis anonimizar --cofre` e `themis reverter`. Sem ela, a senha é solicitada no terminal |

Não grave a chave HMAC nem a senha do cofre em arquivos versionados ou em histórico do shell.

## Classificador de dados sensíveis

Além das regras, a detecção usa um classificador de trechos treinado (componente `spancat` do spaCy, em
`src/themis_lgpd/dados/modelos/sensivel`), acrescentado ao pipeline do `pt_core_news_lg` com o mesmo
vocabulário e os mesmos vetores. Ele foi treinado com pedidos de acesso à informação (EliMC/esic-ner), com
um corpus de documentos oficiais fictícios de produção própria (laudos, prontuários, relatórios sociais,
portarias, processos disciplinares) e com textos-modelo em inglês e texto de preenchimento, sem nada
anotado, para que não reaja a mestres de apresentações e cabeçalhos de planilhas. Cada rótulo tem limiar
próprio, definido pela ablação no sistema completo e registrado em `meta.json`:

| Rótulo | Achado | Tratamento no perfil LAI |
|---|---|---|
| `DADO_SAUDE` | `SAUDE` (camada semântica) | Regra de vínculo: tarjado em frase que se refere a uma pessoa, sinalizado nos demais casos |
| `DADO_SENSIVEL` | `ORIGEM_RACIAL`, `RELIGIAO`, `OPINIAO_POLITICA`, `FILIACAO_SINDICAL`, `VIDA_SEXUAL` ou `GENETICO_BIOMETRICO`, conforme o vocabulário do trecho; sem indicação da categoria, nenhum achado | Regra de vínculo |
| `NOME_PESSOA` | `NOME` (nomes em caixa alta, em tabelas, em assinaturas, iniciais) | Tarjado. Nomes de homenageados em instituições, logradouros, normas e honrarias e nomes de municípios são descartados |
| `QUASI_IDENTIFICADOR` | `QUASE_IDENTIFICADOR` | Desativado: sinalizava frases de expediente e funções descritas em abstrato; as regras cobrem os quase-identificadores |

Um rótulo sem limiar em `meta.json` não produz achados (`rotulos_desativados` registra o motivo). Um
rótulo só é desativado quando a ablação mostra dano (tarja indevida, perda de precisão ou de preservação,
portão reprovado); a falta de efeito numa partição de seleção pequena não basta. O campo
`limiares_contextuais` permite tarjar dados de saúde de alta probabilidade sem a regra de vínculo; fica
vazio por padrão, pois tarjava termos de saúde de interesse público em pedidos de acesso à informação.

| Variável | Padrão | Efeito |
|---|---|---|
| `THEMIS_MODELO_SENSIVEL` | definido no artefato (ligado) | `0` desliga e `1` liga o classificador na CLI, na API, na interface e na biblioteca. Lida quando o modelo de linguagem é carregado |

Sem o modelo de linguagem (`THEMIS_USAR_NER=false`) o classificador não é usado. O treino é reproduzido
por `benchmark/treino/treinar_spancat.py`; a ablação no sistema completo, a escolha da época e dos limiares
e a gravação da decisão no artefato, por `benchmark/treino/ablacao_spancat.py`.

## Configuração da interface

O comando `themis interface` serve a página e a API no mesmo servidor local (Uvicorn), com as proteções
abaixo, que não dependem de arquivo de configuração:

| Proteção | Como |
|---|---|
| Nada vem de fora da máquina | CSP `default-src 'none'`, com scripts, estilos, fontes e imagens só do próprio servidor; nenhuma CDN, fonte ou script de terceiros |
| Só a página aberta usa a API | Token de sessão aleatório a cada início, escrito na página (`Cache-Control: no-store`) e exigido em `X-Themis-Sessao` em todas as rotas `/v1` |
| Proteção contra outros sites | `THEMIS_HOSTS` (padrão `127.0.0.1,localhost,::1`) recusa outro `Host`; pedidos de alteração com `Origin` de outro site são recusados |
| Sem telemetria e sem registro | Sem log de acesso e sem cabeçalho de identificação do servidor; nada é gravado no navegador (sem cookies nem `localStorage`) |
| Limites | `THEMIS_MAX_CARACTERES`, `THEMIS_MAX_MB`, `THEMIS_MAX_PAGINAS` e `THEMIS_MAX_ARQUIVOS`, os mesmos da API |

Por padrão, o comando abre a página no navegador quando o servidor está pronto; `--sem-navegador`
evita isso. Com `--endereco 0.0.0.0` (contêiner atrás de um proxy), o navegador nunca é aberto.

## Configuração da demonstração pública

O arquivo `deploy/.env.exemplo` contém as variáveis da composição Docker:

| Variável | Descrição |
|---|---|
| `DOMINIO` | Domínio público, usado pelo Caddy para emitir o certificado TLS |
| `EMAIL_ACME` | E-mail de contato para a autoridade certificadora (Let's Encrypt) |
| `THEMIS_IMAGEM` | Imagem da aplicação; padrão: a versão publicada no GHCR |
| `THEMIS_DEMO`, `THEMIS_CONTATO`, `THEMIS_MAX_MB`, `THEMIS_MAX_PAGINAS`, `THEMIS_MAX_CARACTERES` | Repassadas ao contêiner da aplicação |

Ver [DEPLOY.md](DEPLOY.md).

## Exemplos

Uso local com autenticação:

```bash
export THEMIS_CHAVES_API="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
themis api
```

API atrás de proxy, aceitando chamadas de um portal:

```bash
export THEMIS_CHAVES_API="..."
export THEMIS_CONFIAR_PROXY=true
export THEMIS_CORS_ORIGENS="https://portal.exemplo.gov.br"
export THEMIS_DOCS=false
themis api --endereco 0.0.0.0
```

Contêiner com limites próprios:

```bash
docker run --rm -p 127.0.0.1:8501:8501 \
  -e THEMIS_MAX_MB=20 -e THEMIS_MAX_PAGINAS=100 \
  --read-only --tmpfs /tmp themis-lgpd
```
