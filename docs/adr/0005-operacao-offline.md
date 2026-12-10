# 0005. Operação sem acesso à internet

- Estado: Aceito
- Data: 2026-11-15

## Contexto

Os documentos processados contêm dados pessoais, muitas vezes sensíveis, sob responsabilidade de
órgãos públicos. Enviar esse conteúdo a serviços externos, ou mesmo permitir que a ferramenta faça
requisições de rede durante o processamento, cria risco de vazamento, exige avaliação de operadores
de dados e impede o uso em redes isoladas.

Componentes comuns fazem requisições de rede sem que isso seja evidente: o Streamlit envia
estatísticas de uso por padrão; os reconhecedores de e-mail e URL do Presidio usam a biblioteca
tldextract, que consulta a lista pública de sufixos de domínio; o spaCy pode baixar modelos sob
demanda.

## Decisão

Depois de instalado, o Themis não faz nenhuma requisição de rede:

- o modelo spaCy é carregado do disco e nunca baixado automaticamente; a ausência do modelo gera erro
  com a instrução de instalação;
- os reconhecedores de e-mail e URL do Presidio não são registrados; o Themis tem reconhecedores
  próprios para esses tipos, sem consulta externa;
- a interface é iniciada com `gatherUsageStats=false` e sem recursos externos (fontes, imagens,
  scripts), pelo lançador `themis_lgpd.ui.iniciar`, que desativa as consultas do Streamlit ao IP
  externo (`checkip.amazonaws.com`) e ao IP da rede local (socket para `8.8.8.8`), feitas quando o
  servidor escuta em `0.0.0.0` sem navegador, como no contêiner;
- o OCR é local (Tesseract ou RapidOCR); o RapidOCR recebe o caminho de cada modelo incluído no
  pacote, o que impede o download automático (sem os modelos, o OCR fica indisponível e a página é
  recusada), e a telemetria do ONNX Runtime (eventos ETW no Windows) é desligada;
- a imagem Docker inclui o modelo de linguagem e o Tesseract;
- o teste `tests/test_offline.py` bloqueia o acesso à rede e confirma que nenhuma conexão é tentada
  durante a carga do motor, a anonimização, o OCR (inclusive sem os modelos) e as consultas de
  endereço da interface.

Em 2026-12-09, a revisão feita para a bateria de testes de lançamento encontrou as consultas de
endereço do Streamlit e o download de modelos do RapidOCR, que contrariavam esta decisão e não eram
cobertos pelo teste; ambos foram corrigidos.

O reconhecedor GLiNER é a única exceção: opcional, ativado explicitamente e dependente do download do
modelo na primeira execução.

## Consequências

- O Themis pode ser usado em redes isoladas e sem avaliação de terceiros no tratamento de dados.
- A instalação exige um passo explícito para o modelo de linguagem.
- A detecção de domínios de e-mail e URL não usa a lista pública de sufixos; o reconhecimento é feito
  por padrões próprios.

## Alternativas consideradas

- **Serviços de nuvem de detecção de dados pessoais.** Descartados pelo envio de conteúdo a terceiros
  e por cobertura limitada de documentos brasileiros.
- **Download automático do modelo na primeira execução.** Conveniente, mas abre uma conexão de rede
  implícita e falha em redes isoladas.
- **Lista de sufixos de domínio embutida.** Possível evolução, sem necessidade atual.
