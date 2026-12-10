# Base de lançamento

Base fictícia para a bateria pública de testes do Themis LGPD (`TESTES.md`). Mede, por categoria de
dado pessoal, quantas ocorrências o Themis deixa legíveis no arquivo final e quantos trechos públicos ele
tarja sem necessidade.

Nenhum documento real foi usado, nem como modelo. Todo nome, número, endereço e fato é gerado pelo
programa a partir de uma semente fixa.

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `gerar.py` | gerador da base e verificação (`--verificar`) |
| `ficticio.py` | valores fictícios: nomes, documentos com dígito verificador, telefones, endereços |
| `modelos.py` | frases de cada categoria, trechos públicos e parágrafos padrão |
| `extrair.py` | leitura independente de TXT, DOCX, XLSX e PDF, sem os leitores do Themis |
| `base/documentos/` | os documentos gerados |
| `base/gabarito.jsonl` | por documento: casos, iscas e trechos marcados, na ordem de leitura |
| `base/paginas.jsonl` | nos PDFs: cada linha desenhada, com posição e o papel de cada letra |
| `base/RESUMO.json` | contagens por categoria, forma, formato e tipo de isca |
| `base/CONGELAMENTO.json` | semente, versões das bibliotecas e SHA-256 de cada arquivo |
| `medir.py` | executa o Themis sobre a base e mede o resultado (etapa 4) |
| `resultados/<perfil>/` | resumo por categoria, casos, falhas, iscas tarjadas, falsos positivos e documentos |
| `resultados/controle/` | controle negativo: a medição aplicada aos originais, sem o Themis |
| `saida/` | arquivos gerados pelo Themis (não versionados; recriados pela execução) |

## Reprodução

```bash
pip install -e ".[dev]"
python benchmark/lancamento/gerar.py              # gera em benchmark/lancamento/base
python benchmark/lancamento/gerar.py --verificar  # confere hashes, dígitos, domínios e trechos
```

Com as mesmas versões de bibliotecas registradas em `CONGELAMENTO.json`, a geração reproduz a base byte
a byte (datas internas dos arquivos fixadas em 1º/1/2026).

Medição:

```bash
python benchmark/lancamento/medir.py --controle   # a medição aplicada aos originais: nada pode sair tarjado
python benchmark/lancamento/medir.py              # perfil lai na base inteira e ouvidoria (reidentificação)
```

A execução retoma de onde parou: documento já processado em `saida/<perfil>/` não é processado de novo.
Para uma execução nova, apague `saida/<perfil>/`.

Cada processo carrega o modelo de linguagem e o OCR (cerca de 1 GB, mais os picos do OCR). O padrão é
um processo; use `--processos N` só com memória livre de sobra. Falta de memória aparece como erro do
documento (`MemoryError`, `ONNXRuntimeError: bad allocation`) e invalida a medida: refaça a execução.

O controle negativo existe porque a conferência por imagem pode errar para o lado do Themis: numa letra
estreita (I, l, i), uma caixa justa é quase só a haste, escura por si. Por isso a caixa de cada letra
tem largura mínima de 0,45 vez o corpo da fonte, e o controle confirma que, nos originais, nenhuma letra
é dada como coberta.

## Desenho

**Unidade de contagem.** Um *caso* é uma ocorrência de dado pessoal inserida num documento. Um caso pode
ter mais de um trecho (filiação: pai e mãe; conta: agência e número; dado de saúde: doença e CID).

**Papéis dos trechos.**

- *caso*: deve ser tarjado. Nas categorias de reidentificação, basta ser sinalizado para revisão.
- *isca*: trecho público que deve continuar legível. Exemplos: nome de órgão, norma, lei com nome de
  pessoa ("Lei Maria da Penha"), logradouro público com nome de pessoa ("Rua Paulo Freire"), endereço,
  telefone e e-mail do órgão, CNPJ e nome de empresa, número de contrato, empenho e precedente, valor,
  data, cargo genérico e menção genérica a tema sensível ("a política de saúde mental do Estado").
- *neutro*: trecho em que a tarja não conta como acerto nem como erro. Exemplos: órgão emissor do RG,
  cidade e bairro de um endereço pessoal, data de nascimento na filiação, zona e seção eleitoral,
  banco, matrícula e OAB de quem assina.
- texto comum: tarja sobre ele é falso positivo.

**Categorias** (`modelos.GRUPOS`):

- **formato fixo:** CPF, CNPJ de MEI, RG, CNH, título de eleitor, PIS/NIS, CNS, telefone, e-mail, CEP,
  placa, conta bancária e processo (CNJ, SEI e NUP);
- **sem formato fixo:** nome, endereço, filiação e empresa individual (razão social com nome e CPF,
  nome seguido de ME/EIRELI ou nome seguido do ramo);
- **sensíveis** (LGPD, art. 5º, II): saúde, origem racial ou étnica, religião, opinião política,
  filiação sindical, vida sexual e dado genético ou biométrico, sempre ligados a pessoa identificada
  no documento;
- **crianças e adolescentes:** nome, iniciais, idade, escola e documento;
- **reidentificação por contexto:** cargo único, função com lotação, e data com local.

Cada frase tem um caso principal e, quase sempre, o nome da pessoa a que o dado se refere. Esse nome
também é um caso, da categoria NOME, marcado como secundário. O nome de quem assina e os nomes dos
presentes numa ata também são casos de NOME, porque o Themis os trata como dado pessoal, conforme
decisão da etapa 2.

**Formas.** Cada caso principal recebe uma forma:

- *texto:* em texto corrido;
- *caixa alta:* o parágrafo inteiro em maiúsculas;
- *quebra de linha:* uma quebra no meio do valor, num espaço ou separador ou, se não houver nenhum,
  entre dois dígitos;
- *tabela:* em célula de tabela no DOCX, no PDF e no TXT, e em planilha XLSX;
- *rodapé:* em nota de rodapé de verdade no DOCX (`footnotes.xml`), no pé da página no PDF e no fim
  do TXT;
- *erro de digitação:* o último dígito trocado, o que invalida o dígito verificador, com o rótulo
  ("CPF", "CNH"…) presente na frase; nos nomes, duas letras trocadas ou uma letra a menos;
- *escaneado:* em PDF só com imagem.

Nos tipos com dígito verificador, cerca de 30% das frases não trazem o rótulo do documento ("Em favor
de Fulano, 123.456.789-09…"). O gabarito registra `rotulo: true/false`.

**Formatos.** Os documentos imitam parecer, despacho, petição, ofício, ata e decisão, e saem em TXT,
DOCX e PDF com camada de texto. Há também planilhas XLSX de controle de atendimentos e PDFs
escaneados.

Os PDFs escaneados são desenhados letra a letra e degradados. Cerca de 70% deles são em preto e branco
a 200 dpi (1 bit, CCITT G4), com desfoque, ruído e limiar de binarização variáveis. Os demais são em
tons de cinza a 150 dpi (JPEG de qualidade 35 a 65), com fundo acinzentado e manchas. Os parâmetros de
cada documento ficam em `digitalizacao`, no gabarito. A pior combinação foi conferida a olho e continua
legível.

**Fontes dos valores.**

- **Nomes:** listas do Faker (pt_BR), mais prenomes e sobrenomes pouco frequentes escolhidos à mão.
  Não se usam as listas de nomes do Themis, para não medir o Themis contra a própria lista.
- **Documentos:** dígitos verificadores calculados pelas funções de `themis_lgpd.validadores`.
- **E-mails pessoais:** só os domínios reservados para exemplo (`example.com`, `example.org`,
  `example.net`, RFC 2606).
- **E-mails de órgão:** `exemplo.gov.br`.

**Valor dividido entre páginas.** Nos PDFs, a quebra natural das linhas às vezes leva um valor para a
página seguinte. Quando a página de cima tem nota de rodapé, a nota fica, na ordem de leitura, entre
as duas partes do valor. A base tem 20 trechos assim, e a verificação confere cada pedaço.

## Composição

Semente 20261210. A base tem **1.743 documentos**, **48.070 casos** e **18.744 iscas**.

| Formato | Documentos |
|---|---:|
| DOCX | 547 |
| PDF com texto | 420 |
| TXT | 410 |
| PDF escaneado (195 em preto e branco, 98 em cinza) | 293 |
| XLSX | 73 |

Por tipo de peça: 308 pareceres, 293 despachos, 290 decisões, 267 atas, 267 ofícios, 245 petições e
73 planilhas.

**Casos por grupo:**

- **Formato fixo:** 1.000 por categoria.
- **Sensíveis:** 1.000 por categoria.
- **Endereço, filiação e empresa individual:** 1.000 cada.
- **Nome:** 22.270 casos:
  - 1.000 como caso principal;
  - 18.993 como titular do dado de outra frase;
  - 1.403 de quem assina;
  - 801 dos presentes em ata;
  - 73 de responsáveis por planilha.
- **Crianças e adolescentes:** 1.800 casos:
  - 366 nomes;
  - 234 iniciais;
  - 600 idades;
  - 343 escolas;
  - 257 documentos.
- **Reidentificação:** 334 de cargo único, 333 de função com lotação e 333 de data com local.

Nos tipos com dígito verificador, 699 casos têm erro de digitação; nos nomes, 778. Dos 13.000 casos
de formato fixo, 3.128 aparecem sem o rótulo do documento. A distribuição completa por categoria,
forma e formato está em `RESUMO.json`.

## Regras da medição

As regras foram aprovadas na etapa 2 do plano:

- **Quando um caso passou:** qualquer letra ou dígito de um trecho do caso continua legível no arquivo
  final. Um caso apenas sinalizado para revisão continua legível, portanto passou; aparece em coluna
  própria, "sinalizado".
- **Reidentificação por contexto:** o caso conta como tratado se for sinalizado ou se tiver qualquer
  parte tarjada.
- **Leitura do arquivo de saída:** a medição lê o arquivo produzido pelo Themis com `extrair.py`. Nos
  PDFs, confere também a imagem de cada página: uma letra conta como coberta quando ao menos 90% da sua
  caixa está escura.
- **Falso positivo:** tarja que não atinge nenhum caso nem trecho neutro.
- **Iscas:** uma isca está preservada se nenhuma letra ou dígito dela foi tarjado.
- **Perfil:** `lai`, o padrão. As categorias de reidentificação também são medidas no perfil
  `ouvidoria`.

**Duas leituras dos sensíveis.** A contagem oficial é a regra estrita acima. Para os casos tarjados só
em parte, `resumo.json` traz também, por categoria, o que ficou visível (`parciais_o_que_ficou_visivel`,
com as tarjas como █): "de origem █" não revela o dado; "█ do sétimo dia" revela. Cada falha, em
`falhas.jsonl`, traz o mesmo no campo `visto`.

**Histórico da medição (etapa 4).** Registrado para que se saiba o que mudou depois dos primeiros números:

1. A primeira execução, com três processos, esgotou a memória da máquina (313 documentos com erro de
   memória) e foi descartada por inteiro. A execução válida usou um processo. Os 8 documentos que ainda
   falharam por falta de memória foram reprocessados com `--refazer-memoria`; todos passaram. A lista
   fica em `saida/lai/reprocessados.json` e no resumo.
2. A busca na camada de texto dos PDFs passou a distinguir maiúsculas ("AMARELO", dado do caso, era
   achado em "Ipê Amarelo", trecho público). Efeito: 4 casos deixaram de contar como vazados, todos
   conferidos um a um.
3. A ligação entre um caso e o que o Themis detectou, usada só para a razão provável, passou a exigir
   que a parte comum cubra 60% do trecho ("@example.net" ligava dois e-mails diferentes). Não altera
   nenhuma contagem.
4. "Sinalizado" segue a regra aprovada: qualquer alerta cujo valor esteja dentro do caso. O tipo do
   alerta fica registrado, para separar o alerta de quase-identificador do aviso sobre nome de lugar.
5. Foram acrescentados o campo `visto` e a tabela do que ficou visível (segunda leitura).

**Base congelada.** A base foi congelada (`CONGELAMENTO.json`) antes da primeira execução do Themis sobre
ela e não é usada para ajustar regras. Se o Themis for corrigido depois da medição, a nova medida usa
uma base gerada com outra semente, e os dois resultados são publicados.

## Limitações conhecidas

- **CNPJ de MEI:** o número não revela, por si, que a empresa é individual. No perfil `lai` o Themis
  mantém todo CNPJ legível. A categoria é medida e registrada como limitação conhecida (decisão da
  etapa 2).
- **Coincidência com pessoas reais:** um número de documento com dígito verificador válido, gerado ao
  acaso, pode coincidir com o de uma pessoa real; um telefone fictício pode existir. Isso não se evita.
- **Documentos-colagem:** as frases de um documento são independentes entre si. Os documentos têm a
  estrutura das peças reais (cabeçalho, ementa, qualificação, fundamentação, assinatura), mas não contam
  uma história única.
- **Digitalização limpa demais:** a degradação dos escaneados é sintética. Não há inclinação da página,
  dobra, carimbo, assinatura manuscrita nem texto à mão.
- **DOCX sem conferência visual:** o DOCX é conferido pelo texto do pacote. Não há renderizador de DOCX
  na máquina de teste.
