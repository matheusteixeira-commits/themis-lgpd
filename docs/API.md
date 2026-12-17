# API HTTP

A API HTTP expõe a anonimização de textos e arquivos para integração com outros sistemas
(sistemas de ouvidoria, e-SIC, fluxos de publicação). É implementada com FastAPI em
`src/themis_lgpd/api/app.py` e não armazena nenhum conteúdo.

## Execução

```bash
pip install "themis-lgpd[api,arquivos]"
python -m spacy download pt_core_news_lg
themis api                                   # http://127.0.0.1:8000
themis api --endereco 0.0.0.0 --porta 8000   # somente atrás de proxy com HTTPS
```

Com Docker:

```bash
docker run --rm -p 127.0.0.1:8000:8000 themis-lgpd api --endereco 0.0.0.0 --porta 8000
```

A documentação interativa (OpenAPI) fica em `/docs` e o esquema em `/openapi.json`, exceto quando
`THEMIS_DOCS=false` ou `THEMIS_DEMO=true`. A configuração é feita por variáveis de ambiente
([CONFIGURACAO.md](CONFIGURACAO.md)).

## Autenticação

Quando `THEMIS_CHAVES_API` está definida (chaves separadas por vírgula), as rotas `POST` exigem o
cabeçalho `X-API-Key` com uma das chaves; a comparação é feita em tempo constante. Sem a variável, a
API não exige chave — configuração adequada apenas para uso local.

```bash
# No servidor: chaves longas e aleatórias, separadas por vírgula.
export THEMIS_CHAVES_API="$(openssl rand -hex 32),$(openssl rand -hex 32)"

# No cliente: a chave fica em variável de ambiente, nunca no comando nem no histórico do shell.
curl -H "X-API-Key: ${THEMIS_CHAVE}" ...
```

### Proteção contra páginas da web no mesmo computador

Uma API sem chave em `127.0.0.1` pode ser alcançada por qualquer página aberta no navegador do mesmo
computador. Três verificações impedem que essa página use a API ou leia o que foi anonimizado:

- **Host:** o cabeçalho `Host` precisa ser um dos nomes de `THEMIS_HOSTS` (padrão: `127.0.0.1`,
  `localhost` e `::1`); caso contrário, 400. Isso impede o *DNS rebinding*, em que um domínio
  externo passa a apontar para `127.0.0.1`. Atrás de um proxy, inclua o domínio público, por exemplo
  `THEMIS_HOSTS=themis.exemplo.gov.br`; `*` desativa a verificação.
- **Origem:** requisições `POST` e `DELETE` com cabeçalho `Origin` só são aceitas se a origem for a
  própria API ou estiver em `THEMIS_CORS_ORIGENS`; caso contrário, 403. Requisições sem `Origin`
  (CLI, `curl`, sistemas do órgão) não são afetadas.
- **Token de sessão:** com `THEMIS_TOKEN_SESSAO` definida, toda rota `/v1` exige o cabeçalho
  `X-Themis-Sessao` com o mesmo valor (comparação em tempo constante); caso contrário, 401. O
  aplicativo de área de trabalho gera um token aleatório a cada abertura e o entrega à interface,
  de modo que nenhum outro programa ou página o conhece.

```bash
export THEMIS_TOKEN_SESSAO="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
curl -H "X-Themis-Sessao: ${THEMIS_TOKEN_SESSAO}" http://127.0.0.1:8000/v1/perfis
```

## Rotas

| Método | Rota | Autenticação | Descrição |
|---|---|---|---|
| `GET` | `/saude` | não | Estado do serviço, versão, OCR, processos, modo de demonstração e uso de configuração do órgão |
| `GET` | `/v1/perfis` | não | Perfis (do Themis e do órgão), perfil padrão e modos de saída |
| `GET` | `/v1/tipos` | não | Tipos de dado (inclusive os do órgão), categorias, etiquetas e base legal |
| `POST` | `/v1/anonimizar` | sim¹ | Anonimiza um texto |
| `POST` | `/v1/analisar` | sim¹ | Lista o que seria tarjado, sem alterar o texto |
| `POST` | `/v1/arquivos/anonimizar` | sim¹ | Anonimiza um arquivo e devolve o arquivo gerado (ou, em JSON, o arquivo e o relatório) |
| `POST` | `/v1/tarefas` | sim¹ | Agenda a anonimização de um arquivo e responde de imediato (202) |
| `GET` | `/v1/tarefas/{id}` | sim² | Situação da tarefa |
| `GET` | `/v1/tarefas/{id}/resultado` | sim² | Baixa o resultado e o apaga da memória |
| `DELETE` | `/v1/tarefas/{id}` | sim² | Apaga a tarefa e o resultado |
| `GET` | `/v1/resultados/{id}/paginas/{n}` | sim² | Página `n` do arquivo gerado, em PNG (pré-visualização) |
| `POST` | `/v1/resultados/{id}/relatorio` | sim² | Relatório de tarjamento (XLSX, JSON, nota em TXT ou CSV interno) |
| `DELETE` | `/v1/resultados/{id}` | sim² | Apaga o resultado guardado |

¹ Somente quando `THEMIS_CHAVES_API` está definida.
² Com a mesma chave que criou a tarefa ou o resultado; para outra chave, eles não existem (404).

A especificação OpenAPI de cada versão está versionada em [openapi.json](openapi.json) (gerada por
`scripts/gerar_openapi.py`; um teste falha se a API mudar sem que o arquivo seja atualizado), o que
permite gerar clientes para sistemas como o SEI ou portais de transparência.

### `GET /saude`

```json
{"status": "ok", "versao": "1.1.3", "ocr": true, "demo": false, "contato": null, "processos": 1,
 "configuracao_do_orgao": false, "modelo": "pronto"}
```

`modelo` informa a carga do modelo de linguagem: `sob_demanda` (carregado na primeira análise, como na
API usada por integrações), `carregando`, `pronto` ou `falhou`. A interface local carrega o modelo em
segundo plano assim que o serviço inicia (cerca de 20 s) e mostra que ele está sendo preparado; uma
análise pedida antes disso espera o fim da carga. `contato` traz os responsáveis pela instância
(`THEMIS_CONTATO`, um ou mais e-mails separados por vírgula), mostrados no aviso de privacidade da
demonstração; `null` quando não definido.

### `GET /v1/perfis`

```json
{
  "perfis": [{"nome": "lai", "titulo": "Transparência (LAI)", "descricao": "..."}, "..."],
  "modos": {"etiqueta": "Etiqueta do tipo de dado — ex.: [CPF], [NOME]. Padrão.", "...": "..."}
}
```

### `GET /v1/tipos`

```json
[
  {"tipo": "NOME", "nome": "Nome de pessoa", "categoria": "PESSOA", "etiqueta": "[NOME]",
   "base_legal": "LGPD, art. 5º, I; LAI, art. 31, § 1º, I"},
  {"tipo": "CPF", "nome": "CPF", "categoria": "DOCUMENTO", "etiqueta": "[CPF]",
   "base_legal": "LGPD, art. 5º, I; LAI, art. 31, § 1º, I"}
]
```

### `POST /v1/anonimizar`

Corpo (JSON):

| Campo | Tipo | Padrão | Descrição |
|---|---|---|---|
| `texto` | string | obrigatório | Texto a anonimizar; de 1 a `THEMIS_MAX_CARACTERES` caracteres |
| `perfil` | string | do órgão (`lai`) | `lai`, `identificadores`, `saude`, `ouvidoria`, `educacao`, `maxima` ou um perfil do `themis.toml` |
| `modo` | string | do órgão (`etiqueta`) | `etiqueta`, `tarja`, `mascara`, `pseudonimo` ou `hmac` (indisponível na demonstração) |
| `permitir` | lista de strings | `[]` | Termos que nunca são tarjados (até 200 termos de até 200 caracteres), somados aos do `themis.toml` |
| `bloquear` | lista de strings | `[]` | Termos sempre tarjados (mesmos limites), somados aos do `themis.toml` |
| `preservar_agentes_publicos` | booleano | do órgão (`false`) | Mantém nomes acompanhados de cargo público |
| `incluir_valores` | booleano | `false` | Inclui o valor original de cada entidade na resposta |
| `decisoes` | lista | `[]` | Decisões da revisão humana: `{"inicio", "fim", "tipo", "acao"}` de cada achado de `/v1/analisar`, com `acao` `tarjar` ou `alertar` (até 20.000) |
| `tarjar_tambem` | lista de strings | `[]` | Trechos adicionais a tarjar, como a lista "Sempre tarjar" (até 200 de até 200 caracteres) |
| `guardar` | booleano | `false` | Guarda o resultado em memória para os relatórios (ver [Resultados guardados](#resultados-guardados-para-a-revisão)); a resposta traz `id_resultado` |

**Revisão humana.** O fluxo da interface é analisar → revisar → gerar: `/v1/analisar` lista os
achados; o revisor desmarca o que não deve ser tarjado e acrescenta trechos; `/v1/anonimizar` recebe as
`decisoes` e `tarjar_tambem`. O texto é analisado de novo (com os trechos extras na lista de bloqueio) e
cada decisão é reaplicada pelo par `(inicio, fim, tipo)`. Achados sem decisão seguem o perfil, e os que
o perfil mantém não mudam. Um achado desmarcado (`alertar`) fica no texto e aparece no relatório como
item para revisão.

```json
{"texto": "...", "decisoes": [{"inicio": 21, "fim": 35, "tipo": "CPF", "acao": "alertar"}],
 "tarjar_tambem": ["Projeto Sigilo X"], "guardar": true}
```

No modo `hmac`, a API usa uma chave aleatória por requisição: os códigos não se repetem entre
requisições. Para códigos estáveis, use a biblioteca ou a CLI com chave definida.

Exemplo:

```bash
curl -s http://127.0.0.1:8000/v1/anonimizar \
  -H "Content-Type: application/json" \
  -d '{"texto": "Eu, Ana Lima, CPF 529.982.247-25, moro em Taguatinga.", "perfil": "lai"}'
```

Resposta (resumida):

```json
{
  "texto_anonimizado": "Eu, [NOME], CPF [CPF], moro em [ENDEREÇO].",
  "perfil": "lai",
  "modo": "etiqueta",
  "estatisticas": {
    "tarjadas": 3, "alertas": 0,
    "por_tipo": {"NOME": 1, "CPF": 1, "ENDERECO": 1},
    "por_categoria": {"PESSOA": 1, "DOCUMENTO": 1, "LOCALIZACAO": 1},
    "caracteres_original": 53, "caracteres_saida": 42
  },
  "entidades": [
    {
      "inicio": 4, "fim": 12, "tipo": "NOME", "rotulo": "Nome de pessoa", "categoria": "PESSOA",
      "acao": "tarjar", "score": 0.85, "camada": "contextual", "validado_por_digito": null,
      "origem": "nomes:gatilho", "base_legal": "LGPD, art. 5º, I; LAI, art. 31, § 1º, I",
      "motivo": "", "inicio_saida": 4, "fim_saida": 10
    }
  ],
  "avisos": [],
  "nota_de_tarjamento": "NOTA DE TARJAMENTO — o texto\n\nForam tarjados 3 trecho(s)..."
}
```

Campos de cada entidade:

| Campo | Descrição |
|---|---|
| `inicio`, `fim` | Posição no texto original (fim exclusivo) |
| `inicio_saida`, `fim_saida` | Posição do substituto no texto anonimizado (somente entidades tarjadas) |
| `tipo`, `rotulo`, `categoria` | Tipo de dado, nome legível e categoria ([TIPOS_DE_DADOS.md](TIPOS_DE_DADOS.md)) |
| `acao` | `tarjar` ou `alertar` (mantido no texto e sinalizado para revisão) |
| `score` | Confiança, entre 0 e 1 |
| `camada` | `estrutural`, `contextual`, `semantica` ou `ner` |
| `validado_por_digito` | `true`/`false` quando o dígito verificador foi conferido; `null` quando não se aplica |
| `origem` | Reconhecedor e, quando houver, a palavra de contexto que reforçou a confiança |
| `base_legal`, `motivo` | Fundamento legal da categoria e justificativa específica da decisão |
| `valor` | Trecho original; somente com `incluir_valores=true` |

O texto original nunca é devolvido.

### `POST /v1/analisar`

Mesmo corpo de `/v1/anonimizar`. Devolve as entidades sem aplicar substituições:

```json
{"entidades": [{"inicio": 0, "fim": 8, "tipo": "NOME", "acao": "tarjar", "...": "..."}]}
```

### `POST /v1/arquivos/anonimizar`

Requisição `multipart/form-data`:

| Campo | Tipo | Padrão | Descrição |
|---|---|---|---|
| `arquivo` | arquivo | obrigatório | Qualquer formato suportado (PDF, DOCX, XLSX, PPTX, ODT, ODS, CSV, TXT, HTML, EML, PNG, JPEG, TIFF, ZIP; DOC, XLS, PPT e RTF com o LibreOffice no servidor), até `THEMIS_MAX_MB` |
| `perfil` | texto | do órgão (`lai`) | Perfil |
| `modo` | texto | do órgão (`etiqueta`) | Modo de saída |
| `permitir`, `bloquear` | texto (repetível) | — | Termos nunca ou sempre tarjados, somados aos do `themis.toml` |
| `preservar_agentes_publicos` | booleano | do órgão | Mantém nomes acompanhados de cargo público |
| `coluna_integral` | texto (repetível) | — | Em planilhas, coluna (pelo cabeçalho) tarjada por inteiro |
| `ocr` | booleano | `true` | Permite OCR em páginas digitalizadas e imagens |
| `pdfa` | booleano | `false` | Em PDFs, gera PDF/A-2b para arquivamento |
| `regiao` | texto (repetível) | — | Tarja manual de uma região de PDF ou imagem, `página:x0,y0,x1,y1` em porcentagem da página exibida (ex.: `1:10,70,45,85`); até 200. Região inválida, fora do documento ou em formato sem páginas: 422 |
| `resposta` | texto | `arquivo` | `arquivo` devolve o arquivo gerado; `json` devolve o arquivo em base64 com o relatório de tarjamento (resumo, itens sem valores originais) e a nota de tarjamento |
| `guardar` | booleano | `false` | Guarda o resultado para a pré-visualização de páginas e os relatórios; informa `id_resultado` e `paginas` (JSON) ou `X-Themis-Resultado` e `X-Themis-Paginas` (cabeçalhos) |

```bash
curl -s http://127.0.0.1:8000/v1/arquivos/anonimizar \
  -F "arquivo=@despacho.pdf" -F "perfil=lai" -F "permitir=Hospital Regional de Taguatinga" \
  -o despacho_anonimizado.pdf -D cabecalhos.txt
```

A resposta é o arquivo gerado, com os cabeçalhos:

| Cabeçalho | Conteúdo |
|---|---|
| `Content-Type` | Tipo MIME do arquivo gerado (PNG e JPEG são devolvidos em PNG; formatos antigos do Office, no formato aberto) |
| `Content-Disposition` | `attachment; filename*=UTF-8''<nome>_anonimizado.<ext>` |
| `X-Themis-Tarjados` | Quantidade de trechos tarjados |
| `X-Themis-Para-Revisar` | Quantidade de alertas para revisão |
| `X-Themis-Avisos` | Avisos ao usuário, separados por ` \| ` e codificados para URL (até 4.000 caracteres) |

Os avisos informam conteúdo removido, convertido ou não analisado (anexos, comentários, imagens não
analisadas, páginas rasterizadas) e nunca repetem conteúdo do documento. O arquivo gerado passa pela
verificação final descrita em [SEGURANCA_E_PRIVACIDADE.md](SEGURANCA_E_PRIVACIDADE.md#verificação-final).

### Tarefas assíncronas: `POST /v1/tarefas`

Documentos longos — um PDF digitalizado de dezenas de páginas, que exige OCR — podem exceder o tempo
de uma requisição (`THEMIS_TIMEOUT_S`). A rota `/v1/tarefas` recebe os mesmos campos de
`/v1/arquivos/anonimizar`, responde imediatamente com HTTP 202 e processa o arquivo em segundo plano,
com o limite `THEMIS_TAREFA_TIMEOUT_S`:

```bash
curl -s http://127.0.0.1:8000/v1/tarefas -H "X-API-Key: ${THEMIS_CHAVE}" -F "arquivo=@processo.pdf"
# {"id": "k3J…", "situacao": "na_fila", "consulta": "/v1/tarefas/k3J…",
#  "resultado": "/v1/tarefas/k3J…/resultado", "expira_apos_conclusao_s": 900}

curl -s http://127.0.0.1:8000/v1/tarefas/k3J… -H "X-API-Key: ${THEMIS_CHAVE}"
# {"id": "k3J…", "situacao": "concluida", "nome": "processo_anonimizado.pdf", "tarjados": 41, …}

curl -s http://127.0.0.1:8000/v1/tarefas/k3J…/resultado -H "X-API-Key: ${THEMIS_CHAVE}" -o processo_anonimizado.pdf
```

A situação é `na_fila`, `processando`, `concluida` ou `falhou` (com `mensagem`, que nunca repete
conteúdo do documento). O identificador é aleatório (192 bits) e a tarefa só é visível para a chave de
API que a criou. Nada é gravado em disco: o arquivo enviado e o resultado ficam em memória, e o
resultado é apagado após o download, após `DELETE /v1/tarefas/{id}` ou `THEMIS_TAREFA_TTL_S` segundos
depois da conclusão. No máximo `THEMIS_MAX_TAREFAS` tarefas são mantidas; além disso, a rota responde
503 com `Retry-After`. Cada cliente (endereço de origem, ou `X-Forwarded-For` com `THEMIS_CONFIAR_PROXY`)
mantém no máximo metade delas; além disso, 429.

### Resultados guardados para a revisão

Com `guardar=true` em `/v1/anonimizar` ou `/v1/arquivos/anonimizar`, o resultado fica em memória para
a interface mostrar as páginas e oferecer os relatórios sem reenviar o documento. Ele é apagado por
`DELETE /v1/resultados/{id}`, depois de `THEMIS_TAREFA_TTL_S` segundos sem uso ou quando há mais de
`THEMIS_MAX_RESULTADOS` resultados: sai o usado há mais tempo do cliente que guarda mais (no empate, o do
cliente que fez o pedido), de modo que os pedidos de um cliente não apagam os resultados de outro. Como nas
tarefas, o
identificador é aleatório e só a chave de API que criou o resultado o enxerga.

**Páginas:** `GET /v1/resultados/{id}/paginas/{n}` devolve a página `n` (a partir de 1) do arquivo
gerado em PNG. Só PDFs e imagens PNG e TIFF têm páginas (o campo `paginas` informa quantas); nos
demais, 404. A página é desenhada na orientação exibida, com 1,3 pixel por ponto nos PDFs, e as
frações de uma região marcada sobre ela valem para o campo `regiao`.

**Relatórios:** `POST /v1/resultados/{id}/relatorio` com `{"formato": ...}`:

| `formato` | Arquivo | Contém os valores originais |
|---|---|---|
| `xlsx` | `<nome>_relatorio_tarjamento.xlsx`, com as abas "Resumo" e "Itens" | não |
| `json` | `<nome>_relatorio_tarjamento.json` | não |
| `nota` | `<nome>_nota_de_tarjamento.txt`, para acompanhar a resposta ao pedido | não |
| `csv_interno` | `<nome>_auditoria_INTERNO.csv` | **sim**: exige `"confirmar_dados_pessoais": true` (senão, 422) e não existe na demonstração (403) |

`<nome>` é `texto` para textos e o nome do arquivo gerado, sem a extensão, para arquivos.

## Erros

Todas as respostas de erro têm o formato `{"erro": "<mensagem>"}`; erros de validação acrescentam a
lista `detalhes`.

| Código | Situação | Corpo |
|---|---|---|
| 400 | Cabeçalho `Host` fora de `THEMIS_HOSTS` | `{"erro": "Endereço não autorizado."}` |
| 401 | Chave de API ausente ou inválida | `{"erro": "Chave de API ausente ou inválida."}` |
| 401 | Token de sessão ausente ou inválido (com `THEMIS_TOKEN_SESSAO`) | `{"erro": "Sessão inválida."}` |
| 403 | `POST` ou `DELETE` com `Origin` de outro site | `{"erro": "Origem não autorizada."}` |
| 413 | Corpo maior que `THEMIS_MAX_MB` (pelo cabeçalho `Content-Length` ou pelos bytes recebidos, também em corpo enviado em partes) | `{"erro": "Requisição maior que N MB."}` |
| 413 | Arquivo maior que `THEMIS_MAX_MB` | `{"erro": "Arquivo maior que N MB."}` |
| 422 | Parâmetros inválidos (perfil ou modo inexistente, texto vazio ou longo demais), em qualquer rota | `{"erro": "Requisição inválida.", "detalhes": [{"campo": "body.perfil", "erro": "..."}]}` |
| 422 | Arquivo inválido, corrompido, protegido por senha, de formato não suportado ou acima dos limites | `{"erro": "<mensagem>"}` |
| 422 | A análise passou do limite de memória (`THEMIS_MEMORIA_MB`) ou de CPU e foi interrompida; nenhum arquivo é devolvido | `{"erro": "O processamento excedeu o limite de memória e foi interrompido. …"}` |
| 429 | Limite de requisições por IP por minuto excedido; cabeçalho `Retry-After: 60` | `{"erro": "Muitas requisições. Tente novamente em instantes."}` |
| 500 | A verificação final encontrou valor tarjado no arquivo gerado; nenhum arquivo é devolvido | `{"erro": "N trecho(s) tarjado(s) ainda ..."}` |
| 500 | Erro interno | `{"erro": "Erro interno ao processar."}` |
| 503 | Concorrência máxima atingida por mais de 15 segundos, ou processamento acima de `THEMIS_TIMEOUT_S` | `{"erro": "Servidor ocupado. Tente novamente."}` ou `{"erro": "Tempo de processamento excedido."}` |
| 503 | O arquivo exige OCR (PDF digitalizado, imagem ou texto em contornos) e nenhum mecanismo está instalado, ou o OCR falhou | `{"erro": "<mensagem>"}` |

Cada análise roda num processo de trabalho isolado (`THEMIS_ISOLAR`, padrão). No tempo limite, ou acima
do limite de memória, o processo é encerrado à força, com os programas que ele iniciou (LibreOffice,
Tesseract), e a vaga de concorrência volta na hora; um novo processo é preparado em seguida. O número de
análises em execução nunca excede `THEMIS_CONCORRENCIA`. `DELETE /v1/tarefas/{id}` retira da fila uma
tarefa que ainda não começou e encerra a que está em andamento.

Erros de validação nunca devolvem o valor recebido, e nenhuma mensagem contém trechos do texto ou do
arquivo enviado.

## Limites

| Limite | Padrão | Demonstração (`THEMIS_DEMO=true`) | Variável |
|---|---|---|---|
| Tamanho de texto | 500.000 caracteres | 20.000 | `THEMIS_MAX_CARACTERES` |
| Tamanho de arquivo e de corpo | 50 MB | 5 MB | `THEMIS_MAX_MB` |
| Páginas de PDF | 500 | 10 | `THEMIS_MAX_PAGINAS` |
| Requisições `POST` por IP por minuto | 120 | 10 | `THEMIS_LIMITE_REQ_MINUTO` |
| Processamentos simultâneos | 2 | 2 | `THEMIS_CONCORRENCIA` |
| Tempo máximo por requisição | 300 s | 60 s | `THEMIS_TIMEOUT_S` |

O controle de taxa é mantido em memória, por processo. Atrás de um proxy reverso, defina
`THEMIS_CONFIAR_PROXY=true` para que o IP seja lido de `X-Forwarded-For`; não habilite a opção sem
proxy, pois o cabeçalho pode ser forjado pelo cliente.

## Garantias de privacidade

- Nenhum texto ou arquivo é gravado em disco ou em log; o processamento ocorre em memória.
- Respostas com `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`,
  `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY` e `Content-Security-Policy` restritiva
  (exceto em `/docs`).
- CORS desativado por padrão; com `THEMIS_CORS_ORIGENS`, somente as origens listadas, sem credenciais,
  com os métodos `GET`, `POST` e `DELETE` e os cabeçalhos `Content-Type`, `X-API-Key` e `X-Themis-Sessao`.
- Exceções inesperadas são registradas apenas pelo tipo, sem mensagem; o cliente recebe mensagem
  genérica. Os registros de exceção do Uvicorn passam pelo mesmo filtro e também são reduzidos ao
  tipo do erro, sem rastreamento.
- `themis api` inicia o Uvicorn sem log de acesso e sem o cabeçalho `Server`.

## Implantação

Para expor a API publicamente, use um proxy reverso com HTTPS, defina `THEMIS_CHAVES_API` e
`THEMIS_CONFIAR_PROXY=true`, inclua o domínio público em `THEMIS_HOSTS`, e restrinja `THEMIS_CORS_ORIGENS` às origens necessárias. Ver
[DEPLOY.md](DEPLOY.md#api).
