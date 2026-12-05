# Regras de Comportamento — Rascunho para Revisão

> **O que é este documento:** são as regras de comportamento do sistema ("o que acontece quando…") que ainda faltam na sessão de modelagem. Foram decididas com base nos estudos científicos de `docs/research/` e na documentação do projeto, respeitando tudo o que você já decidiu na sessão.
> **O que fazer:** leia cada regra e, se quiser mudar alguma, escreva embaixo dela em **"Sua decisão"**. Regras sem anotação serão tratadas como aprovadas quando voltarmos à sessão, mas você ainda vai confirmar cada uma com um "ok".
> **O que este documento não é:** não é especificação técnica nem plano de desenvolvimento. Ele não fixa valores concretos: onde aparece "configurável", o número exato é ajuste, não conceito.

---

## R1 — Correção de um Erro (pista → resposta → frase própria)

**Regra:** Quando o aprendiz comete um Erro, o sistema primeiro dá uma pista para que ele mesmo se corrija, nunca a resposta pronta de cara. As pistas vão da mais implícita para a mais explícita, e a quantidade de rodadas é configurável. Se a tentativa depois das pistas ainda falhar, o sistema mostra a forma correta com uma explicação curta da diferença. Em seguida pede uma frase nova, criada pelo próprio aprendiz, usando a estrutura. Copiar a forma mostrada não fecha o ciclo. Uma tentativa vazia ou igual à frase original não conta como tentativa. O Erro fica marcado como "precisou da resposta". Para a pessoa com TAB num dia de pouca energia, a pista é mais leve, traz mais apoio (pista parcial, banco de palavras) e vem em tom acolhedor. Qualquer aprendiz pode pedir para ver a resposta direto: a escolha é respeitada, com aviso.
**Se o aprendiz não consegue criar a frase própria** (desiste, cansa, encerra a sessão): o ciclo fica pendente, sem punição, e volta numa próxima sessão.

**Base:** Lyster & Saito (pista supera dar a resposta; pistas graduais); Swain e Schmidt (perceber a lacuna exige reproduzir); Sweller (retirada gradual de apoio); pesquisa TAB (tom acolhedor, reforço positivo).
**Decidido pelo agente:**
- Pistas em gradação, em vez de uma única pista. Isso segue a pesquisa de Lyster & Saito e combina com a sua regra de retirar o apoio aos poucos.
- Ciclo pendente em vez de bloqueio, como consequência da sua regra de constância sem punição.

**Sua decisão:**
pode seguir

---

## R2 — Quando um Erro é dado como superado

**Regra:** Fechar o ciclo de correção numa sessão não supera o Erro: ele passa a "em consolidação". O Erro só é dado como superado quando revisões espaçadas, em dias diferentes, mostram memória estável. Para isso é preciso pelo menos um uso correto espontâneo, em produção livre, sem opções nem pistas. Ver a correção, dizer "entendi" ou copiar a forma nunca supera um Erro.

**Base:** CLAUDE.md §4 (o erro não se resolve só por ser visto); `pedagogy-engine.md` §1.2 e §2.3; FSRS (consolidação espaçada); sua regra de que só a evocação sem opções conta como domínio.
**Decidido pelo agente:** a documentação se contradiz. O CLAUDE.md dá a entender que basta uma frase original para "resolver"; o `pedagogy-engine` exige consolidação espaçada. Foi escolhida a consolidação espaçada, por ser coerente com a regra de domínio que você já aprovou.

**Sua decisão:**
seguir o pedagogy-engine
---

## R3 — Fases de um Erro, e quando ele volta

**Regra:** Todo Erro passa por estas fases, sem pular nenhuma:

1. Detectado
2. Pista dada
3. Resposta mostrada (só se a autocorreção falhar)
4. Em consolidação
5. Superado
6. Fora da revisão, quando a memória já é de longo prazo

Se aparecer uma nova Ocorrência do mesmo Erro, ou se ele falhar numa revisão, ele volta a "Detectado", mesmo que já estivesse superado ou fora da revisão. Para ser superado de novo, a exigência fica mais rígida.

**Base:** `pedagogy-engine.md` §1.1–1.2 e §2.3; FSRS (lapsos).
**Decidido pelo agente:** um Erro que já saiu da revisão também volta se reaparecer. A documentação não dizia isso.

**Sua decisão:**
pode seguir
---

## R4 — Quando é a próxima revisão

**Regra:** Cada vez que o aprendiz pratica uma Unidade de Aprendizado, o sistema recalcula a força da memória dela. A próxima revisão fica marcada para quando a chance de lembrar cair até uma meta de retenção configurável. O resultado da prática define o peso:

| Resultado da prática | Avaliação |
|---|---|
| Acerto de primeira, espontâneo, em contexto novo | Melhor avaliação |
| Acerto de primeira | Bom |
| Acerto com apoio, ou autocorreção depois da pista | Difícil |
| Precisou da resposta | Falha |

O intervalo cresce com acertos e encurta com falhas, sem zerar. Só a primeira prática do dia de cada Unidade conta para remarcar a revisão, seja acerto ou falha. As seguintes ficam registradas, mas não alteram a memória.
**Hesitação e lentidão:** no perfil geral, muita hesitação num acerto pode baixar a avaliação de "bom" para "difícil". Para a pessoa com TAB, nunca contam, nem no Ensaio sob Pressão: lá elas aparecem como retorno sobre fluência, mas não mexem na memória.

**Base:** PRD RF-03; FSRS; `pedagogy-engine.md` §2.1–2.2; pesquisa TAB (Veeh: velocidade não responde a treino, e punir pausas desmotiva; Rotenberg: velocidade não é domínio).
**Decidido pelo agente:**
- Autocorreção depois da pista vale "difícil", como no PRD, e não "bom". Houve esforço de recuperação com ajuda.
- No Ensaio sob Pressão de quem tem TAB, a hesitação vira só informação. A evidência sobre velocidade é forte, e a pessoa escolheu a pressão, não a penalidade na memória.

**Sua decisão:**
pode seguir
---

## R5 — Vida de uma Expressão

**Regra:** Uma Expressão só nasce quando o aprendiz a usa corretamente numa frase própria. Ouvir, ler ou cantar junto não criam Expressão. A Expressão precisa ser nova para ele: acima do nível ou ainda não registrada para ele. Usos repetidos da mesma Expressão se juntam a ela, sem duplicar. Depois disso ela entra em revisão espaçada com tarefas de produção (criar uma frase nova com ela). Ela é dominada pelo mesmo critério de um Erro superado (R2). Uma falha a devolve para "em consolidação". Expressões não passam pelo ciclo pista/resposta, que é só dos Erros.

**Base:** Swain (produção); Schmidt (perceber não basta); `pedagogy-engine.md` §4.2; sua definição de Expressão.
**Decidido pelo agente:** no Treino com Música, uma expressão da letra só vira Expressão quando a pessoa cria uma frase com ela. Repetir ou cantar junto não conta.

**Sua decisão:**
pode seguir
---

## R6 — O que entra numa Sessão

**Regra:**

- **Ordem:** o aquecimento revisa primeiro as Unidades mais atrasadas, porque revisão vem antes de novidade.
- **Mistura do conteúdo:** a produção usa uma ampla maioria de conteúdo que o aprendiz já domina e uma pequena fatia configurável de alvos atrasados, escolhidos pelo risco de esquecimento e pela relação com o tema e o objetivo pessoal.
- **Memória única:** as duas modalidades de Sessão, e todos os objetivos, leem e alimentam a mesma memória.
- **Sair antes:** sair antes do previsto não é abandono e não reduz nada nas sessões seguintes.

**Para a pessoa com TAB:**

- **Categoria única:** os alvos vêm de uma única Categoria, em menor número.
- **Conteúdo agrupado:** o conteúdo conhecido chega em pequenos grupos temáticos, com começos de frase prontos e uma pergunta curta por vez.
- **Pouca energia:** num dia de pouca energia, as metas são reduzidas.
- **Agitação ou excesso:** num dia agitado, ou depois de um número configurável de sessões no mesmo dia, por padrão não entra nenhum alvo novo, só consolidação. Se ela escolher explicitamente mais intensidade, a escolha é respeitada, com aviso.

**Base:** Krashen (i+1); Sweller (carga cognitiva); pesquisa TAB (Sakın: custo alto de alternar categorias; Ha: relação entre mania e memória); `pedagogy-engine.md` §3 e §6; suas regras de constância, escolha explícita e Sessão Livre.
**Decidido pelo agente:**
- A trava do dia agitado deixa de ser absoluta, como você decidiu.
- O estado do dia é informado uma vez por dia, e não a cada sessão.
- Sair cedo não é penalizado.

**Sua decisão:**
pode seguir
---

## R7 — Como cada modalidade de Sessão corre

**Regra:**

- **Sessão Livre:** não tem relógio. A pista vem logo depois da fala com Erro, porque pedir esclarecimento é natural na conversa.
- **Ensaio sob Pressão:** começa com um aquecimento breve, já que a pressão funciona melhor depois de prática com apoio. Durante a simulação, o interlocutor não interrompe para corrigir. Os Erros são guardados, e o ciclo pista → nova tentativa → resposta acontece depois do ensaio.

**Base:** Swain (pressão só depois de apoio); Krashen (não corrigir no meio da conversa sob pressão); Lyster (pedir esclarecimento na fala); `prompts-spec.md` §3.1.
**Decidido pelo agente:** aquecimento breve antes do Ensaio, e correção só no fim dele.

**Sua decisão:**
pode seguir
---

## R8 — Limite de novidade por dia

**Regra:**

- **Limite diário:** existe um limite configurável de Unidades novas por dia. Repetições de Unidades que já existem não contam como novas.
- **Dívida de revisões:** quando as revisões atrasadas acumulam acima de um ponto configurável, nenhuma Unidade nova entra até essa dívida cair.
- **O que excede o limite:** não é descartado. Fica registrado como Ocorrência e pode entrar nos dias seguintes, priorizando os Erros que atrapalham a compreensão.
- **TAB:** para a pessoa com TAB, o limite é menor.
- **Escolha explícita:** o aprendiz pode pedir mais novidade; a escolha é respeitada, com aviso.

**Base:** Sweller (memória de trabalho); Ha (menor capacidade de memória imediata na TAB); FSRS (dívida de revisões); `pedagogy-engine.md` §4.2.
**Decidido pelo agente:**
- O que passa do limite espera, não se perde.
- A regra de escolha explícita vale também aqui.

**Sua decisão:**
pode seguir
---

## R9 — Como o nível muda

**Regra:** Ao longo de um período configurável, o sistema observa a produção livre: Expressões acima do nível, Erros caindo, Erros típicos do nível superados. Quando os sinais apontam evolução, ou queda, o sistema **propõe** a mudança de nível, e o aprendiz confirma ou ajusta. O aprendiz também pode ajustar a qualquer momento. Dias atípicos da pessoa com TAB (pouca energia ou agitação) ficam fora dessa avaliação. Quando o nível sobe, os apoios são retirados aos poucos.

**Base:** Sweller (retirar apoio conforme o domínio cresce); pesquisa TAB (o desempenho oscila com o estado do dia); `prompts-spec.md` §5. Os documentos quase não tratam disso.
**Decidido pelo agente:**
- O sistema propõe e não muda sozinho, o que preserva a autonomia da pessoa.
- O nível pode baixar.
- Dias atípicos da TAB não contam.

**Sua decisão:**
pode seguir
---

## R10 — Quando um objetivo deixa de valer

**Regra:** O sistema pergunta se o objetivo foi atingido, mudou ou continua valendo quando:

- o objetivo tinha uma data e ela passou;
- o aprendiz fica um período configurável sem praticar nada ligado a ele;
- o aprendiz comenta, durante a prática, que o alcançou.

O sistema nunca presume. Um objetivo atingido é comemorado e fica no histórico. Nada aprendido se perde, porque a memória é a mesma para todos os objetivos.

**Base:** não há estudo direto. Apoio indireto vem da pesquisa TAB (a motivação sustenta o engajamento) e da ADR-001 (memória única).
**Decidido pelo agente:**
- O objetivo pode ter uma data, opcional.
- O sistema pode perceber pelo que a pessoa diz, mas sempre confirma com ela.

**Sua decisão:**
pode seguir
---

## R11 — Para que serve o Resumo do Dia depois

**Regra:**

- **Conteúdo:** o Resumo do Dia reúne os temas praticados, os principais travamentos, o que virou memória estável, poucos pontos exatos de melhoria e o plano de revisão do dia seguinte.
- **O que fica de fora:** ele não revela a resposta de Erros que ainda estão na fase da pista.
- **Uso pelo sistema:** os resumos recentes alimentam as próximas sessões, para dar continuidade aos temas sem repetir cenários. Eles não servem como alvo de revisão. Também ajudam a perceber a mudança de nível (R9) e de objetivo (R10).
- **Consulta e histórico:** depois de um tempo configurável, o sistema deixa de consultar os resumos antigos, mas o aprendiz continua vendo todo o seu histórico.

**Base:** PRD Bloco 3; `pedagogy-engine.md` §3.1 e §4.2; CLAUDE.md §4 (só unidades atômicas na memória).
**Decidido pelo agente:**
- O histórico do aprendiz nunca some.
- O resumo alimenta a percepção de nível e de objetivo.

**Sua decisão:**
pode seguir
---

## R12 — Só ver ou ouvir não cria nem fortalece Unidade

**Regra:** O que é apenas visto ou ouvido (texto de apoio, música, destaques) nunca cria nem fortalece uma Unidade de Aprendizado. Só entra em revisão o que o aprendiz produziu, ou o que ele percebeu e confirmou com uma tarefa logo em seguida. Os destaques no texto são poucos, priorizam as lacunas da própria pessoa e não trazem tradução pronta. Pistas e instruções podem vir em português para iniciantes e para a pessoa com TAB, em linguagem simples.

**Base:** Schmidt (perceber), Swain (produzir); pesquisa TAB (Chau: linguagem simples); `pedagogy-engine.md` §2.1 e §3.3.
**Decidido pelo agente:** português é permitido em pistas e instruções para iniciantes e TAB. A documentação proibia tradução de forma ampla, o que travaria iniciantes absolutos.

**Sua decisão:**
pode seguir
---

## R13 — O que não conta como Erro, e quais Erros tratar primeiro

**Regra:** Não vira Erro nem Ocorrência:

- erro de digitação;
- ruído ou baixa confiança no reconhecimento da fala;
- autocorreção imediata na mesma fala, que conta como sinal de domínio;
- mera preferência de estilo.

Em cada produção, o sistema trata poucos Erros, os de maior impacto, nesta ordem:

1. os que atrapalham a compreensão;
2. os recorrentes;
3. os gramaticais pontuais.

**Base:** Krashen (priorizar o que atrapalha a comunicação e o que é frequente); Sweller (carga cognitiva); `pedagogy-engine.md` §4.1–4.2.
**Decidido pelo agente:** a ordem de prioridade acima.

**Sua decisão:**
pode seguir
---

## Anexo — Divergências entre a documentação atual e o que você decidiu

*Só para registro. Isto não entra no modelo; serve para alinhar os documentos depois, quando você decidir começar o desenvolvimento.*

- **Sessão:** os docs fixam durações e proporções com cronômetro. Você decidiu pela Sessão Livre sem relógio, e o tempo é só uma estimativa.
- **Modo entrevista:** os docs limitam a entrevista a RH ou técnica, com personagens fixos. Você decidiu por um Ensaio sob Pressão definido pelo aprendiz, com qualquer objetivo.
- **Resumo:** os docs geram um resumo por sessão. Você decidiu por um por dia, e qualquer prática conta.
- **Sair cedo:** nos docs, sair cedo é "abandono", com perda de crédito. Você decidiu que vale o que foi praticado.
- **Sequência:** só a TAB tinha margem de ausência, e a sequência zerava. Você decidiu por uma margem para todos e por destacar o total de dias, que nunca diminui.
- **Ativar TAB:** nos docs, só depois do nivelamento. Você decidiu que se liga e desliga quando quiser.
- **Fala e escrita:** os docs tratam as duas como equivalentes. Você decidiu que a fala é o eixo e a escrita é ponte.
- **Múltipla escolha:** o PRD a proíbe. Você decidiu que ela entra como degrau.
- **Público:** os docs assumem aprendiz intermediário (B1/B2). Você decidiu incluir do iniciante absoluto ao fluente.
- **Ausências nos docs:** não há motivações, objetivos pessoais, convite gradual à fala nem percepção de mudança de nível.
- **TAB com pouca energia:** os docs pulam a pista. Você decidiu que a pista vem sempre, mais leve.
