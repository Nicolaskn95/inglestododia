# PRD — English Cognitive System (Destravar a Fala)

> **Fonte de verdade conceitual:** este PRD segue o Modelo Conceitual de Domínio aceito em 2026-12-05 (`.socrates/model/deliverable/`: `glossary.md`, `structure.md`, `rules.md`). Os identificadores `(p…)` entre parênteses citam a proposição do modelo que sustenta cada requisito. Se este documento divergir do modelo, vale o modelo.
> **Valores concretos:** quando um parâmetro aparece como "configurável", o modelo define só que ele existe e que é ajustável. Quando há um valor inicial, ele está marcado como *padrão sugerido*: é configuração, não regra de negócio.

## 1. Visão do Produto & Fundamentação Científica

### 1.1 Necessidade
O sistema atende dois grupos.
- **Quem trava na hora de falar inglês.** Isso inclui quem sabe a teoria mas não consegue produzir, e quem está começando (mesmo do zero) e quer destravar a conversação sem passar antes por muita teoria.
- **Quem já é fluente e quer manter a fluência.**

As duas situações pedem uma prática **diária, curta e constante**, apoiada em evidências de neurociência e de aquisição de segunda língua (SLA). O objetivo dessa prática é levar a pessoa a produzir com naturalidade (ou a manter essa naturalidade) e a atingir seus objetivos pessoais. A prática se adapta também a quem tem **transtorno afetivo bipolar (TAB)**, cuja cognição oscila de um dia para o outro.

O produto leva o inglês do **conhecimento declarativo** (regras conscientes, tradução mental) para a **memória procedimental** (produção espontânea e fluida).

### 1.2 Público e escopo
- **Níveis:** do iniciante absoluto ao fluente. A prática se ajusta ao nível de cada aprendiz (p7).
- **Objetivos pessoais:** entrevista em inglês, viagem, conversar com outras pessoas, apresentar num congresso, TOEFL. Qualquer objetivo é aceito se envolver destravar ou manter a fala. Quem ainda não tem objetivo pratica guiado pelo seu nível, e o sistema pergunta o objetivo mais tarde (p9).
- **A fala é o eixo** (p1, p5):
  - A **escrita** é opcional. É uma ponte para a fala, ou um objetivo próprio quando o objetivo pessoal exige (ex.: entrevista escrita).
  - **Ouvir** (Treino com Música) e **ler** (textos de apoio) também são pontes para a fala.
  - Quem fica só escrevendo, ouvindo ou lendo é incentivado aos poucos a falar.
- **Fora do escopo:**
  - Quem quer **apenas compreender** inglês, sem intenção de chegar à fala (p5).
  - Adaptações para condições cognitivas além do TAB (ex.: TDAH). Ficam como pauta de evolução futura (p4).

### 1.3 Pilares científicos

| Pilar | Base empírica | Como aparece no produto |
| :--- | :--- | :--- |
| **Input compreensível (`i+1`)** | Krashen | A produção usa principalmente conteúdo já dominado e uma pequena fatia configurável de alvos atrasados (p21). |
| **Atenção consciente (*Noticing*)** | Schmidt | Destaques curtos, focados nas lacunas do próprio aprendiz. Ver ou ouvir sozinho não cria memória (p28). |
| **Produção ativa (*Output*)** | Swain | O foco é falar. Unidades nascem só da produção do aprendiz (p20, p28). |
| **Feedback corretivo com pista** | Lyster & Saito | Pista antes da resposta, da mais implícita à mais explícita. A resposta aparece só se a autocorreção falhar (p16). |
| **Recuperação ativa e espaçamento** | Roediger & Karpicke; FSRS | A evocação ativa vem antes do reconhecimento. A revisão é marcada para quando o item está prestes a ser esquecido (p12, p19). |
| **Carga cognitiva** | Sweller | O apoio é retirado aos poucos e há limite de novidade por dia (p12, p23). |
| **Adaptação ao TAB** | Ha, Sakın, Veeh, Rotenberg, Chau | Estado do dia, categoria única por sessão, sem penalidade por lentidão, acolhimento (p13, p16, p19, p21). |

### 1.4 Princípios transversais
- **Respaldo científico obrigatório (p12).** Toda atividade de prática precisa de respaldo científico e entra só da forma que a evidência sustenta.
  - Flashcards e múltipla escolha são permitidos como **degrau**: para itens recém-aprendidos ou para nuances sutis (ex.: *in/on/at*).
  - Sair do degrau é gradual, com pistas parciais.
  - **Só a evocação livre, sem opções, conta como domínio.**
- **Evidência mais específica e escolha explícita (p12).**
  - Quando as evidências se chocam, vale por padrão a mais específica para a pessoa: para quem declarou TAB, a evidência sobre TAB.
  - A **escolha explícita do aprendiz vale mais que esse padrão**. Ela é respeitada e o aprendiz recebe um **aviso**. A regra vale em todo o produto (p13, p16, p21, p23).
- **Constância sem punição (p6).**
  - Quem volta depois de uma ausência é acolhido e recomeça de forma mais leve.
  - A sequência de dias tolera uma **margem de ausência configurável**. Passada a margem, o destaque é o **total de dias praticados**, que nunca diminui.
  - Excesso de prática no mesmo dia é tratado com cuidado, e não celebrado.

---

## 2. Conceitos do Domínio (resumo)

| Conceito | Definição | Ref. |
| :--- | :--- | :--- |
| **Aprendiz** | A pessoa que pratica. O nível é definido no início e muda com o tempo: o sistema **propõe** a mudança (por evolução ou queda) e o aprendiz confirma ou ajusta. O aprendiz também pode mudar o nível quando quiser. Pode declarar motivações, objetivo pessoal e TAB. Só quem declarou TAB informa o **estado do dia** (pouca energia / estável / agitado). | p25 |
| **Unidade de Aprendizado** | O que o sistema guarda para trazer de volta depois. Tem dois tipos: **Erro** e **Expressão**. | p10 |
| **Erro** | Um problema específico a superar. Exemplo: "não usar o passado" é um Erro e "forma irregular errada" é outro. Cada frase errada é uma **Ocorrência** do Erro. | p10 |
| **Categoria** | Agrupamento amplo de Erros (ex.: tempo verbal). Só agrupa: não é ela que se pratica. | p10 |
| **Expressão** | Algo usado corretamente pelo aprendiz numa frase própria que é novo para ele ou está acima do seu nível. | p10, p20 |
| **Sessão** | Período de prática. Tem dois tipos: **Ensaio sob Pressão** e **Sessão Livre**. | p11 |
| **Ensaio sob Pressão** | Ativado pelo aprendiz para simular, com pressão, uma entrevista que **ele mesmo define**. Quem tem TAB também pode ativar. | p11 |
| **Sessão Livre** | O aprendiz estima quanto tempo vai gastar, mas **não há relógio**: o tempo é estimativa, não limite. Vale o que foi praticado, mesmo que a pessoa pare antes. | p11 |
| **Resumo do Dia** | **Um por dia**, juntando todas as Sessões daquele dia. Sem prática, não há resumo. O aprendiz o vê ao fim do dia e o sistema o guarda como memória. | p15 |

---

## 3. Fluxo do Usuário

Identidade visual motivacional: um foco por micro-tarefa, progresso contínuo, sequência tolerante, total de dias praticados e micro-celebrações.

### 3.1 Primeiro acesso
1. **Nivelamento inicial.** Define o nível de partida, inclusive o iniciante absoluto (p7, p25).
2. **Motivações.** O sistema pergunta por que a pessoa quer aprender inglês. Responder é **opcional**: se pular, o sistema pergunta de novo depois (p3).
3. **Objetivo pessoal.** Opcional, com data também opcional (p9, p26).
4. **TAB.** Autodeclaração opcional. O sistema confia no que a pessoa diz, e ela pode ligar ou desligar as adaptações **a qualquer momento** (p4).

### 3.2 Início de cada Sessão
- **Tipo de Sessão.** O aprendiz escolhe:
  - **Sessão Livre**, com tempo estimado. *Padrão sugerido de opções:* 5, 10, 15, 20 ou 30 min. É uma estimativa, sem cronômetro.
  - **Ensaio sob Pressão**, com a entrevista definida por ele.
- **Estado do dia.** Para quem declarou TAB, é pedido **uma vez por dia**, com um toque (p25).
- **Uma só memória.** Os dois tipos de Sessão, todos os objetivos e todos os canais (fala, escrita, música, leitura) leem e alimentam a mesma memória de Unidades (p21).

### 3.3 Estrutura de uma Sessão Livre (p21, p22)
1. **Aquecimento de recuperação ativa.** Primeiro vêm as Unidades mais atrasadas, porque revisão vem antes de novidade. O exercício é um microdesafio de produção, não um reconhecimento passivo.
2. **Produção (fala, ou escrita como ponte).** A maior parte do conteúdo é material que o aprendiz já domina. Uma pequena fatia configurável é de alvos atrasados, escolhidos pelo risco de esquecimento e pela relação com o tema e com o objetivo pessoal.
   - **Fala:** o interlocutor faz perguntas em texto e voz (TTS) e o aprendiz responde em áudio.
   - **Escrita:** editor limpo, sem corretor ortográfico.
   - Quando há Erro, **a pista vem logo depois da fala**, como um pedido de esclarecimento natural.
3. **Fechamento.** Os ciclos de correção pendentes seguem a seção 4.1.

Sair antes do previsto **não é abandono** e não reduz nada nas próximas sessões (p21).

### 3.4 Estrutura de um Ensaio sob Pressão (p22)
1. **Aquecimento breve.** A pressão funciona melhor depois de prática com apoio.
2. **Simulação.** O interlocutor conduz a entrevista definida pelo aprendiz e **não interrompe para corrigir**. Os Erros ficam guardados.
3. **Correção pós-ensaio.** O ciclo pista → nova tentativa → resposta acontece só depois do ensaio.

### 3.5 Incentivo gradual à fala (p1, p5, p13)
- **Quem fica só escrevendo, ouvindo ou lendo** é incentivado aos poucos a falar, entendendo que o objetivo é destravar a conversação. No Treino com Música, por exemplo: ouvir e tentar falar para completar o trecho.
- **Para quem declarou TAB:**
  - **Sem convite em dia difícil.** Num dia de pouca energia ou de agitação, o convite à fala **não acontece**.
  - **Recusar não custa nada.** Quando há convite, é algo que a pessoa pode recusar sem perder nada.
  - **Recusas repetidas.** O convite **cessa** e dá lugar a uma abordagem menos incisiva, que traz de volta as **motivações** declaradas (p3).
  - **Pedido num dia agitado.** Se a própria pessoa pede para praticar, a prática começa **mais leve por padrão**. Se ela escolher explicitamente mais intensidade (ex.: Ensaio sob Pressão), a escolha é respeitada, com aviso.

### 3.6 Fim do dia: Resumo do Dia (p15, p27)
- **Um resumo por dia** de prática. Ele reúne:
  - os temas praticados e os principais travamentos;
  - o que virou memória estável;
  - de 1 a 3 pontos exatos de melhoria;
  - o plano de revisão do dia seguinte.
- **Sem respostas reveladas.** O resumo não revela a resposta de Erros que ainda estão na fase da pista.
- **Uso pelo sistema:**
  - Os resumos recentes alimentam as próximas Sessões, para dar continuidade aos temas e não repetir cenários. **Nunca** servem como alvo de revisão.
  - Ajudam a perceber mudanças de nível e de objetivo.
- **Histórico.** Depois de um tempo configurável, o sistema deixa de consultar os resumos antigos, mas o aprendiz **continua vendo todo o histórico**.

---

## 4. Regras de Comportamento

### 4.1 Ciclo de correção de um Erro (p16)
1. **Pista primeiro, nunca a resposta pronta de cara.** As pistas vão da mais implícita à mais explícita, em um **número configurável de rodadas**.
2. **Se a autocorreção falhar,** o sistema mostra a forma correta com uma explicação curta da diferença.
3. **Frase original obrigatória.** O ciclo só fecha com uma frase **nova e original** do aprendiz usando a estrutura.
   - Copiar a forma mostrada não conta.
   - Uma tentativa vazia, ou idêntica à frase original, não conta como tentativa.
4. **Marcação.** O Erro fica marcado como **"precisou da resposta"**.
5. **Ciclo pendente.** Se o aprendiz não consegue criar a frase (desiste, cansa ou encerra a sessão), o ciclo fica pendente, **sem punição**, e volta numa próxima Sessão.
6. **TAB em dia de pouca energia.** A pista é mais leve, traz mais apoio (pista parcial, banco de palavras) e vem em tom acolhedor. **A pista continua vindo primeiro.**
7. **Resposta direta a pedido.** Qualquer aprendiz pode pedir para ver a resposta direto. O pedido é respeitado, com aviso.

### 4.2 Fases de um Erro (p17, p18)
`Detectado → Pista dada → Resposta mostrada (só se a autocorreção falhar) → Em consolidação → Superado → Fora da revisão`
- **Nenhuma fase é pulada.**
- **Fechar o ciclo não supera o Erro.** Fechar o ciclo numa sessão leva o Erro só a **"em consolidação"**.
- **Critério de superação.** O Erro é **superado** só quando revisões espaçadas, em **dias diferentes**, mostram memória estável. Isso inclui pelo menos um uso correto **espontâneo** em produção livre, sem opções nem pistas.
- **O que nunca supera um Erro:** ver a correção, dizer "entendi" ou copiar.
- **Volta ao início.** Uma nova Ocorrência, ou uma falha numa revisão, devolve o Erro a **Detectado**, mesmo que ele já estivesse superado ou fora da revisão. Para ser superado de novo, a exigência fica mais rígida.

### 4.3 Expressões (p20)
- **Origem.** Uma Expressão nasce **só** quando o aprendiz a usa corretamente numa frase própria. Ouvir, ler ou cantar junto não cria Expressão.
- **Novidade.** Ela precisa ser nova para o aprendiz: acima do nível dele, ou ainda não registrada para ele. Usos repetidos se juntam numa única Expressão.
- **Revisão.** É espaçada, com tarefas de produção (criar uma frase nova com a Expressão). O critério de domínio é o mesmo de um Erro superado. Uma falha devolve a Expressão para "em consolidação".
- **Sem ciclo de pista e resposta.** Esse ciclo é exclusivo dos Erros.

### 4.4 O que não é Erro e quais tratar primeiro (p29)
- **Não viram Erro nem Ocorrência:**
  - digitação;
  - ruído ou baixa confiança no reconhecimento da fala;
  - **autocorreção imediata** na mesma fala, que conta como sinal de domínio;
  - simples preferência de estilo.
- **Prioridade.** Em cada produção, o sistema trata poucos Erros, nesta ordem:
  1. os que atrapalham a compreensão;
  2. os recorrentes;
  3. os gramaticais pontuais.

### 4.5 Só ver ou ouvir não cria memória (p28)
- **O que conta.** Material apenas visto ou ouvido (texto de apoio, música, destaques) nunca cria nem fortalece uma Unidade. Só conta o que foi produzido, ou o que foi percebido e logo confirmado com uma tarefa.
- **Destaques.** São poucos, priorizam as lacunas do aprendiz e não trazem tradução pronta.
- **Português.** Pistas e instruções podem vir em português, em linguagem simples, para **iniciantes e para quem declarou TAB**.

### 4.6 Limite de novidade (p23, p6)
- **Limite diário.** Há um **limite configurável de Unidades novas por dia**. Repetições de Unidades existentes não contam.
- **Dívida de revisão.** Com revisões atrasadas acima de um ponto configurável, nenhuma Unidade nova entra até a dívida cair.
- **Excedente.** O que passa do limite **não é descartado**. Fica como Ocorrência e pode entrar nos dias seguintes, a começar pelo que atrapalha a compreensão.
- **TAB.** Para quem declarou TAB, o limite é menor.
- **Escolha explícita.** O aprendiz pode pedir mais novidade, com aviso.

### 4.7 Seleção de conteúdo para quem declarou TAB (p21)
- **Uma Categoria só.** Os alvos de uma Sessão vêm de **uma única Categoria**, em menor número.
- **Pequenos grupos.** O conteúdo conhecido chega em pequenos grupos temáticos, com começos de frase prontos e uma pergunta curta por vez.
- **Pouca energia.** As metas são reduzidas.
- **Agitação ou muitas sessões.** Num dia agitado, ou depois de um número configurável de Sessões no mesmo dia, **por padrão** não entra nenhum alvo novo, só consolidação. A escolha explícita de mais intensidade é respeitada, com aviso.

### 4.8 Mudança de nível (p24, p25)
- **O que o sistema observa.** Ao longo de um período configurável, ele acompanha a produção livre: Expressões acima do nível, Erros em queda, Erros típicos do nível superados.
- **Proposta.** Quando os sinais apontam **evolução ou queda**, o sistema **propõe** a mudança e o aprendiz confirma ou ajusta. O aprendiz também pode ajustar quando quiser.
- **Dias atípicos.** Os dias de pouca energia ou agitação de quem declarou TAB ficam **fora** dessa avaliação.
- **Apoios.** Quando o nível sobe, os apoios são retirados aos poucos.

### 4.9 Objetivos e motivações (p3, p26)
- **Quando o sistema pergunta.** Ele pergunta se o objetivo foi atingido, mudou ou continua valendo quando:
  - a data do objetivo passou;
  - o aprendiz fica um período configurável sem praticar nada ligado a ele;
  - o aprendiz comenta que alcançou o objetivo.
- **Nunca presume.** A decisão é sempre confirmada com o aprendiz.
- **Objetivo atingido.** É comemorado e fica no histórico. Nada aprendido se perde.
- **Motivações.** Podem mudar. O sistema as usa para reconectar o aprendiz quando ele se afasta ou recusa a prática repetidamente.

---

## 5. Requisitos Funcionais

### RF-01: Motor de Análise Multimodal (Gemini API)
- **Entradas:** áudio (`.webm`/`.wav`) e texto.
- **Saída:** exclusivamente JSON estruturado, com:
  - transcrição fiel, incluindo hesitações relevantes no áudio;
  - Erros detectados, cada um com `original_span`, `error_category`, `hint_prompt` (pista sem resposta pronta, com gradações do implícito ao explícito) e `target_correction` (oculto no frontend até a resposta ser mostrada ou pedida explicitamente);
  - Expressões novas ou acima do nível usadas corretamente pelo aprendiz;
  - sinais de fluência e hesitação.
- **Filtro e priorização.** O motor descarta o que não é Erro e prioriza conforme a seção 4.4.

### RF-02: Memória Semântica Atômica (RAG com MongoDB Atlas Local `$vectorSearch`)
- **Documentos vetoriais**, no MongoDB Atlas Local com 768 dimensões `cosine`:
  1. **`ErrorNode`** (Erro): Categoria, Ocorrências, forma corrigida e fase do ciclo de vida (seção 4.2).
  2. **`ActiveChunk`** (Expressão): a expressão e a frase âncora criada pelo próprio aprendiz.
  3. **`EpisodicSummary`** (Resumo do Dia): **um por dia**, consolidando todas as Sessões do dia.
- **Base unificada.** Uma única base atende todos os tipos de Sessão, objetivos e canais.
- **Antes de cada Sessão.** Uma busca vetorial filtrada (`$vectorSearch` + filtros FSRS) calibra o contexto `i+1` e passa ao avaliador os Erros ativos mais críticos.
- **Ingestão atômica.** Nunca indexar transcrições brutas. Só Unidades de Aprendizado e resumos diários são indexados.

### RF-03: Agendador FSRS (Repetição Espaçada)
- **Estado completo.** Cada `ErrorNode` e `ActiveChunk` tem estado FSRS completo (`due`, `stability`, `difficulty`, `elapsed_days`, `scheduled_days`, `reps`, `lapses`, `state`). A meta de retenção é configurável (*padrão sugerido:* 90%).
- **Rating inferido pelo motor de feedback (seção 4, p19):**

  | Resultado | Rating |
  | :--- | :--- |
  | Acerto de primeira, espontâneo, em contexto novo | `Easy` (4) |
  | Acerto de primeira | `Good` (3) |
  | Acerto com apoio, ou autocorreção depois da pista | `Hard` (2) |
  | Precisou da resposta | `Again` (1) |

- **Uma revisão por dia.** Só a primeira prática do dia de cada Unidade remarca a revisão, seja acerto ou falha.
- **Hesitação.** No perfil geral, muita hesitação pode rebaixar `Good` para `Hard`. Para quem declarou TAB, **hesitação e latência nunca penalizam**, nem no Ensaio sob Pressão: lá elas aparecem só como retorno de fluência.

### RF-04: Gerador de Cenários `i+1`
- **Nível.** O prompt de conversa ou escrita é gerado para o **nível atual do aprendiz**, do iniciante absoluto ao fluente.
- **Objetivo.** Ele se orienta pelo **objetivo pessoal**. Sem objetivo definido, segue o nível.
- **Conteúdo.** Usa maioria de conteúdo dominado e uma fatia configurável de estruturas-alvo atrasadas no FSRS.
- **Ensaio sob Pressão.** Gera a simulação da entrevista **definida pelo aprendiz**, que não fica limitada a roteiros de RH ou técnicos.

### RF-05: Painel de Telemetria Cognitiva
- **Migração de memória.** Proporção de Unidades em consolidação versus superadas ou de longo prazo.
- **Lacunas recorrentes.** Categorias com mais Ocorrências num período recente configurável.
- **Constância:**
  - sequência de dias com **margem de ausência configurável**;
  - **total de dias praticados**, que nunca diminui;
  - minutos reais de produção ativa.

### RF-06: Perfil do Aprendiz
- **Dados do perfil.** Nível (com proposta de mudança e confirmação), motivações (opcionais e revisitáveis), objetivo pessoal (opcional, com data opcional e histórico).
- **TAB.** Autodeclaração, que pode ser ligada e desligada a qualquer momento.
- **Estado do dia.** Só para quem declarou TAB, uma vez por dia.

### RF-07: Adaptações TAB
- **O que é adaptado.** Todas as regras marcadas "TAB" nas seções 3.5, 4.1, 4.6, 4.7 e 4.8 e em RF-03.
- **Escolha explícita.** Toda adaptação tem padrão, mas a escolha explícita da pessoa prevalece, com aviso.

### RF-08: Avisos de Escolha Explícita
- **Quando aparece.** Sempre que o aprendiz escolhe algo que a evidência desaconselha para ele. Exemplos: ver a resposta direto, só múltipla escolha, mais novidade, Ensaio sob Pressão num dia agitado.
- **Como funciona.** O sistema respeita a escolha e mostra um aviso curto, em linguagem simples, sem bloquear.

### RF-09: Treino com Música
- **Formato.** Trechos curtos de música com o mapeamento entre a forma cantada e a forma padrão.
- **Papel no produto.** É uma ponte para a fala (seção 3.5).
- **Múltipla escolha.** Só como degrau (seção 1.4).
- **Expressões.** Uma expressão da letra só vira Expressão quando o aprendiz cria uma frase própria com ela (seção 4.3).

---

## 6. Requisitos Não Funcionais
- **Latência de feedback.** A análise multimodal (transcrição + JSON estruturado) deve responder em menos de 4 segundos para áudios de até 60 segundos.
- **Confiabilidade de schema.** 100% das respostas da Gemini API passam por validação Pydantic antes de chegar ao banco de dados ou ao frontend.
- **Privacidade e portabilidade.** Dados de aprendizado, embeddings e áudios temporários rodam em containers isolados via Docker Compose. O único serviço proprietário de terceiros é a Gemini API.
- **Linguagem simples.** Instruções, pistas e avisos são escritos em linguagem simples, sem redundância.

---

## 7. Roadmap de Implementação (Fatias Verticais)
- **Milestone 1 — Core Memory & Quick Setup:**
  - setup do monorepo, MongoDB Atlas Local (`$vectorSearch`), modelos Pydantic v2 / PyMongo Async e FSRS;
  - endpoints de sessão e RAG no FastAPI;
  - tela inicial com escolha do tipo de Sessão.
- **Milestone 2 — Cognitive Pipeline & Production:**
  - integração com a Gemini API (`gemini-3.5-flash-lite` para áudio e texto + `gemini-3.8-flash-lite-tts`), com *Structured Outputs*;
  - aquecimento FSRS;
  - Speaking Studio (Web Audio API) e Writing Editor sem spellcheck.
- **Milestone 3 — Correção com pista & Resumo do Dia:**
  - ciclo de correção (pistas graduais, frase original, ciclo pendente);
  - fases do Erro;
  - ingestão atômica;
  - Resumo do Dia consolidado por dia.
- **Milestone 4 — Perfil, TAB e Ensaio sob Pressão:**
  - perfil do aprendiz (motivações, objetivos, proposta de nível);
  - adaptações TAB com escolha explícita e avisos;
  - Ensaio sob Pressão definido pelo aprendiz;
  - incentivo gradual à fala.
- **Milestone 5 — Telemetria:**
  - dashboard de evolução FSRS e lacunas recorrentes;
  - sequência tolerante e total de dias praticados.
