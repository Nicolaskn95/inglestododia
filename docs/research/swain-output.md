# Hipótese do Output e Prática Pedagógica — Pannell, Partsch & Fuller (2017) / Swain (1985–2005)

## 1. Tese Central e Evidência Empírica
Revisão de Pannell, Partsch & Fuller (2017) sobre a Hipótese do Output de Swain (1985, 1995, 2000, 2005) e a Negociação de Significado (Long, 1985, 1996): **input compreensível é condição necessária, porém insuficiente** para proficiência produtiva na L2.
- **Imersão em Francês (Swain, 1985, 1998):** Alunos com compreensão equiparável à de nativos após anos de input compreensível apresentaram atraso acentuado na produção oral por falta de oportunidades de uso produtivo.
- **Output vs. Input Modificado (Izumi, 2002):** Na aquisição de orações relativas em ESL, input modificado gerou ganho apenas marginal em *noticing*, enquanto a produção de output com formas-alvo correlacionou-se significativamente com *noticing* e traços de memória mais fortes via codificação gramatical integrativa.
- **Protocolos *Think-Aloud* (Swain & Lapkin, 1994/1995):** Estudantes da 8ª série escrevendo sem dicionário detectaram autonomamente lacunas linguísticas e engajaram processos cognitivos de reparo.
- **Produção vs. Compreensão (Leeser, 2008):** Grupo experimental com tarefa multifásica de reprodução (output) superou o grupo controle (apenas itens de compreensão) no pós-teste das formas-alvo (morfologia de passado).
- **Reflexão Metalinguística (LaPierre, 1994) e Interação (Mackey, 1999):** Em 140 episódios metalinguísticos em tarefas comunicativas, **80%** geraram evidência de aprendizagem; aprendizes que negociaram significado avançaram para estágios mais altos de formação de perguntas, ao contrário de grupos sem interação.

## 2. Mecanismos e Taxonomias
**As 3 Funções do Output (Swain, 1995, 2000, 2005):**
1. **Noticing / Triggering:** Ao tentar verbalizar uma intenção, o aprendiz percebe lacunas (*holes*) na interlíngua, contrasta sua forma com a forma-alvo (Schmidt & Frota, 1986) e identifica formas frequentes (Gass, 1997). Crucialmente, força a transição do **processamento semântico** (entender a mensagem apoiado em contexto/advérbios como *"yesterday"*) para o **processamento sintático** obrigatório.
2. **Hypothesis Testing:** O enunciado funciona como experimento (*trial run*) de codificação gramatical, sujeito a confirmação ou feedback negativo (pedidos de esclarecimento, recasts) para revisar ou descartar hipóteses falhas.
3. **Metalinguistic Reflection:** Diálogo colaborativo onde propriedades gramaticais viram objeto de discussão explícita; na via vygotskiana (Vygotsky, 1986), o conhecimento intermental é internalizado como conhecimento intramental.

**Preliminares do *Pushed Output* (Nation & Newton, 2009):**
- **Amplitude de tópicos e 5 pares de gêneros:** (1) interação vs. monólogo; (2) fala coloquial vs. formal; (3) turnos curtos vs. longos; (4) fala interacional vs. transacional; (5) narrativo vs. não-narrativo.
- **4 Condições de desempenho:** planejamento, pressão de tempo, quantidade de suporte e padrão de desempenho esperado.
- **Negociação de significado (Pica, 1994; Long, 1996):** Produz input compreensível sob demanda, segmentação gramatical e justaposição de formas agramaticais e alvo durante a tarefa.

## 3. Limiares e Parâmetros Quantitativos
- **80% de 140 casos** (112 episódios) de reflexão metalinguística em tarefas de significado resultaram em aprendizagem comprovada (LaPierre, 1994).
- **3 funções** do output; **5 pares** de tipos textuais; **4 condições** de desempenho.
- **Falha por excesso de planejamento prévio (Batstone, 2002):** Planejamento longo antes da fala induz foco defensivo em evitar erros, levando o aluno a simplificar estruturas e frear o crescimento gramatical e a fluência. O tempo cognitivo deve ocorrer **durante** a fala (com suporte do interlocutor), não apenas em roteirização prévia.
- **Falha por pressão prematura (Batstone, 2002):** Exigir alto padrão público sem suporte prévio intimida e reduz o aprendiz a frases decoradas. A sequência instrucional deve escalar em ondas (ex.: Unidade 1: tarefas com suporte e notas curtas $\to$ monólogo gravado $\to$ *role play* / entrevista simulada sob alta pressão temporal).

## 4. Anti-Padrões (O que destrói o aprendizado segundo o estudo)
1. **Confiar apenas em input compreensível e testes receptivos:** Permite compreensão sem jamais exigir processamento sintático.
2. **Validar enunciados pelo sentido ignorando erros morfossintáticos (ex.: *"yesterday I go"*):** Consolida processamento meramente semântico e estagna a interlíngua.
3. **Permitir roteiro *verbatim*, dicionário ou planejamento prévio ilimitado em tarefas de produção:** Mascara lacunas (impede *noticing*) e gera linguagem simplificada e aversa a risco.
4. **Impor pressão temporal alta ou avaliação rígida sem *scaffolding* prévio:** Provoca recuo para fórmulas básicas decoradas.

## 5. Tradução para Regras de Backend
- **FastAPI:** Criar rotas de tarefas de *pushed output* (`/api/v1/output/task`) com progressão obrigatória em 3 estágios (`scaffolded_dialogue` $\to$ `timed_monologue` $\to$ `high_pressure_roleplay`) variando os 5 pares de gênero. Bloquear progressão baseada apenas em questões receptivas. Impor *timeout* de planejamento prévio curto (ex.: notas em tópicos, nunca texto *verbatim*).
- **PostgreSQL / pgvector:** Modelar `output_episodes` com `output_function` (`noticing_gap`, `hypothesis_test`, `metalinguistic_reflection`), `genre_pair`, `time_pressure_sec`, `support_level` (1–3), `syntactic_error_flags` (JSONB) e `gap_embedding VECTOR(...)` para agrupar lacunas recorrentes de sintaxe (ex.: tempo verbal omitido quando há marcador lexical).
- **FSRS:** Separar cartões de reconhecimento (input) de cartões de produção sintática (*pushed output*). Apenas itens produzidos sob restrição sintática real contam para atualização de estabilidade ($S$) produtiva; falhas de hipótese testada e corrigida pelo próprio usuário após negociação geram `Rating.Hard`, não `Easy`.
- **Gemini API:** Configurar o agente interlocutor para atuar como parceiro de negociação de significado (não corretor passivo): se detectar omissão morfossintática compensada por advérbio/contexto, simular dúvida ou pedir esclarecimento que torne a forma obrigatória; variar o registro/gênero nos *prompts* e gerar perguntas de seguimento (*padded questions*) que empurrem o usuário a estruturas ainda não dominadas.
