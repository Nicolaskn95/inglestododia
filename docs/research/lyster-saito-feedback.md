# Feedback Corretivo Oral em SLA — Lyster & Saito (2010)

## 1. Tese Central e Evidência Empírica
Meta-análise de 15 estudos quase-experimentais **exclusivamente em sala de aula** ($N = 827$; 43 tamanhos de efeito $d$ de Cohen *between-group* e 33 *within-group*) demonstra que o feedback corretivo (CF) oral produz ganhos significativos e duráveis no desenvolvimento da L2:
- **CF vs. Controle (sem CF):** Efeito *between-group* médio-grande de $d = 0.74$ ($SD = 0.47$, IC 95%: $0.58$–$0.90$ no texto; $0.58$–$0.86$ na Tabela 3). No contraste *within-group*, grupos com CF atingiram $d = 0.91$ (IC: $0.76$–$1.06$) contra $d = 0.39$ dos grupos controle (IC: $0.30$–$0.48$), sem sobreposição de intervalos de confiança (efeito líquido $\approx 0.52$).
- **Superioridade de Prompts sobre Recasts:** No contraste *within-group*, **Prompts** ($d = 1.14$, IC $\pm 0.25$) superaram significativamente **Recasts** ($d = 0.70$, IC $\pm 0.16$), sem sobreposição de IC. No *between-group*: Prompts $d = 0.83$ ($k=15$), Explicit Correction $d = 0.84$ ($k=10$) e Recasts $d = 0.53$ ($k=13$).
- **Durabilidade (2 a 6 semanas):** Sem queda entre pós-teste imediato ($\le 1$ sem.: *between* $d = 0.63$, *within* $d = 0.84$) e tardio (2–6 sem.: *between* $d = 0.84$, *within* $d = 1.01$).
- **Transferência comunicativa:** Ganhos significativamente maiores em produção livre (*Free Constructed-Response*, $d = 0.97$) do que em julgamentos metalinguísticos ($d = 0.45$), alinhado ao *transfer-appropriate processing*.

## 2. Mecanismos e Taxonomias
Classificação dicotômica (Ranta & Lyster, 2007; Lyster & Ranta, 1997) ao longo do contínuo implícito–explícito:
- **Reformulações (*Input-providing* — fornecem a forma-alvo, iniciam e completam o reparo):**
  1. **Recasts (implícito→explícito):** Reformulação do enunciado do aluno sem o erro. Fornece evidência positiva (e negativa apenas se o aprendiz perceber a intenção corretiva).
  2. **Explicit Correction (explícito):** Indica claramente o erro e fornece a forma correta (evidência negativa + positiva), às vezes com regra metalinguística.
- **Prompts (*Output-pushing* — retêm a forma correta e exigem *self-repair*):**
  3. **Clarification Requests (implícito):** Sinaliza incompreensão ("Pardon?").
  4. **Repetition (implícito):** Repete o enunciado errado com entonação/ênfase no erro.
  5. **Elicitation (explícito):** Pausa estratégica ou pergunta para o aprendiz completar/reformular.
  6. **Metalinguistic Clues (explícito):** Comentário ou pista sobre a boa formação sem dar a resposta (ex.: *"You need past tense"*).
  - *Nota:* Estudos combinam pistas metalinguísticas + repetição/elicitação; todos os prompts fornecem apenas evidência negativa com alta força ilocucionária (*demand* / *clueing*, McHoul, 1990) e consolidam automatização por prática de recuperação.
- **Medidas de desfecho (Norris & Ortega, 2000):** *Free Constructed-Response* (FR), *Constrained Constructed-Response* (CR), *Selected-Response* (SR) e *Metalinguistic Judgments* (MJ).

## 3. Limiares e Parâmetros Quantitativos
- **Classificação de Cohen's $d$:** pequeno ($0.20 \le d < 0.50$), médio ($0.50 \le d < 0.80$), grande ($d \ge 0.80$).
- **Duração do tratamento:** Tratamentos longos ($> 7\text{ h}$, $d = 1.13$, IC $0.82$–$1.44$) superaram significativamente tratamentos curtos-a-médios ($1$–$3\text{ h}$, $d = 0.57$, IC $0.44$–$0.70$); tratamentos breves ($< 1\text{ h}$, $d = 0.72$, IC $0.36$–$1.08$) ficaram inconclusivos.
- **Contexto (SL vs. FL):** Sem diferença significativa (*between*: SL $d = 0.74$ vs. FL $d = 0.70$).
- **Efeito da idade:** Correlação linear negativa significativa com a idade (*between*: $r = -0.51, F(1,41)=14.573, p < .0001$, 26.2% da variância; *within*: $r = -0.40, p < .02$, 16.4% da variância). Aprendizes mais jovens (10–12 anos) se beneficiam mais de CF (especialmente prompts) do que jovens adultos (17–20) e adultos ($> 23$).
- **Janelas de avaliação:** Imediato ($\le 7$ dias); Tardio ($14$ a $42$ dias).

## 4. Anti-Padrões (O que destrói o aprendizado segundo o estudo)
1. **Entregar a forma corrigida de imediato (recast/explicit correction na 1ª falha):** Elimina a oportunidade de recuperação na memória e de *self-repair*, reduzindo o ganho (*within* $d = 0.70$ vs. $1.14$ dos prompts).
2. **Recasts ambíguos em foco no significado:** Em tarefas comunicativas puras, o aprendiz interpreta o recast como confirmação de conteúdo/veracidade, anulando a evidência negativa.
3. **Treino restrito a múltipla escolha / julgamento gramatical (MJ):** Gera menor transferência ($d = 0.45$) para uso comunicativo espontâneo (FR, $d = 0.97$).
4. **Exposição sem intensidade/alvos planejados ou tratamento curto isolado ($1$–$3\text{ h}$):** Efeito cai pela metade frente a exposição intensiva e sustentada ($> 7\text{ h}$).

## 5. Tradução para Regras de Backend
- **FastAPI:** Implementar máquina de estados de reparo por turno em `/api/v1/practice/turn` (`attempt_count`: 1 → `clarification_request`/`repetition`; 2 → `elicitation`/`metalinguistic_clue`; $\ge 3$ → `explicit_correction` como último recurso). Priorizar tarefas de produção livre (`FR`) e restrita (`CR`) em vez de `MJ`/`SR`.
- **PostgreSQL / pgvector:** Registrar na tabela `feedback_events` os campos `cf_type` (`prompt_clarification`, `prompt_repetition`, `prompt_elicitation`, `prompt_metalinguistic`, `recast`, `explicit_correction`), `attempt_number`, `self_repaired` (bool), `task_measure_type` (`FR`/`CR`/`SR`/`MJ`) e `target_form_embedding VECTOR(...)` para rastrear CF intensivo por estrutura-alvo e retestar em janela tardia (14–42 dias).
- **FSRS:** Tratar `self_repaired == True` após prompt na 1ª–2ª tentativa como `Rating.Good` (ou `Hard` se exigiu pista metalinguística explícita); se o sistema precisou fornecer `explicit_correction` após falha nos prompts, registrar `Rating.Again` para reduzir estabilidade ($S$) e agendar re-elicitação.
- **Gemini API:** Configurar `system_instruction` proibindo reformulação direta na 1ª tentativa de erro; usar *Structured Outputs* (`response_schema`) exigindo `cf_move_type`, `withheld_target_form: true` (para tentativas $< 3$) e pista progressiva (implícita $\to$ metalinguística), reservando reformulação + explicação breve apenas para `attempt_number >= 3`.
