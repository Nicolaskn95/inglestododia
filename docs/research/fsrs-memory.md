# Otimização de Repetição Espaçada (DHP / SSP-MMC → FSRS) — Ye, Su & Cao (2022)

## 1. Tese Central e Evidência Empírica
Baseado em **220 milhões de logs** temporais de **828 mil estudantes** no MaiMemo (~100 mil palavras; logs iniciados em $r=1$ filtrados para eliminar memória prévia), Ye et al. (2022) modelam a memória como processo de Markov (**DHP**, precursor direto do **FSRS/DSR**) e otimizam intervalos via Programação Dinâmica Estocástica (**SSP-MMC**) para minimizar o custo total até a memória de longo prazo.
- **Precisão DHP vs. HLR (Tabela 3):** Ao preservar a sequência histórica de intervalos ($\Delta t_{1:i-1}$) e resultados ($r_{1:i-1}$), o DHP reduziu drasticamente o erro na meia-vida:
  - *Após acerto (Recall):* DHP **MAE = 11.93 / MAPE = 26.16%** vs. HLR **MAE = 41.70 / MAPE = 45.75%**.
  - *Após esquecimento (Forget):* DHP **MAE = 0.44 / MAPE = 31.99%** vs. HLR **MAE = 7.08 / MAPE = 112.7%**.
- **Desempenho do SSP-MMC vs. Baselines (simulação 1.000 dias, teto de 600 s/dia, $h_N = 360$ dias):** Para levar **6.000 palavras** à meia-vida alvo (THR = 6.000), o **SSP-MMC levou 466 dias**, contra **533 dias** no THRESHOLD (90%, padrão SuperMemo), **569 dias** no ANKI (SM-2) e **793 dias** no MEMORIZE — economia de **12.6%** de tempo de revisão sobre o melhor baseline (THRESHOLD) e maior soma de retenção (SRP).

## 2. Mecanismos e Taxonomias
**Variáveis de Estado do Modelo DHP (base do framework DSR no FSRS):**
1. **Half-life ($h \equiv S$ / Estabilidade, *storage strength*):** Tempo para $p$ cair a 50%. Inicializado via $h_1 = -1/\log_2(0.925 - 0.05 \cdot d_0)$. Cresce após acerto (amplificado pelo *spacing effect* quanto menor $p_i$, com retorno marginal decrescente em $h_i$ alto) e decai após erro preservando traço residual ($h_i^{0.377}$).
2. **Recall probability ($p \equiv R$ / Recuperabilidade, *retrieval strength*):** Curva exponencial $p_i = 2^{-\Delta t_i / h_{i-1}}$, com $r_i \sim \text{Bernoulli}(p_i)$.
3. **Difficulty ($d \equiv D$, grupos $1 \dots 10$):** Calibrada pelo $P(\text{recall})$ no dia seguinte ao 1º contato; mantida em $d_{i-1}$ no acerto e incrementada ($d_{i-1} + \theta_3$, com teto $d_N$) no lapso.
4. **Recall result ($r_i \in \{0,1\}$):** Desfecho binário por revisão.

**Otimização SSP-MMC & *Desirable Difficulties*:**
- Equação de Bellman: $J(h_k, d_k) = \min_{\Delta t_k} E[g(r_k) + J(f(h_k, d_k, \Delta t_k, r_k))]$, discretizando $h$ em escala logarítmica ($h_{\text{index}} = \lfloor \log(h)/\log(\text{base}) \rfloor$) até o estado terminal $h_N$.
- **Política ótima emergente:** Para $h$ baixo, recomenda revisões com $p$ mais baixo (*desirable difficulty*, Bjork & Bjork, 1992) para maximizar ganho de estabilidade; conforme $h \to h_N$, o $p$ alvo converge para ~100%. Para itens fáceis ($d$ baixo), agenda intervalos relativamente mais curtos para evitar que um lapso eleve $d$ e encareça o custo futuro.
- **Cold Start (Apêndice A):** Inicia com heurística simples (ex.: SM-2), coleta logs diários e recalibra DHP/SSP-MMC em ETL remoto.

## 3. Limiares e Parâmetros Quantitativos
- **Equações ajustadas nos 220M logs:**
  - *Acerto ($r_i = 1$):* $h_{i+1} = h_i \cdot (\exp(3.81) \cdot d_i^{-0.534} \cdot h_i^{-0.127} \cdot (1 - p_i)^{0.970} + 1)$ (Eq. 12).
  - *Lapso ($r_i = 0$):* $h_{i+1} = \exp(-0.041) \cdot d_i^{-0.041} \cdot h_i^{0.377} \cdot (1 - p_i)^{-0.227}$ (Eq. 13).
- **Agrupamento de dificuldade inicial ($d_0$):** $P(\text{recall}) > 0.85 \Rightarrow d = 1$; $P \le 0.45 \Rightarrow d = 10$; faixa $0.45 < P \le 0.85$ particionada em 8 níveis ($d = 2\dots 9$).
- **Parâmetros de custo e parada:** Meta terminal $h_N = 360$ dias (parar de agendar quando $h > h_N$); orçamento diário $= 600\text{ s}$ (10 min); custo por revisão: $a = 3\text{ s}$ (acerto) vs. $b = 9\text{ s}$ (erro — **3x mais custoso**); salto de dificuldade discreto no Algoritmo 1: $d + 2$ no erro; retenção alvo do baseline SuperMemo $= 90\%$.

## 4. Anti-Padrões (O que destrói o aprendizado segundo o estudo)
1. **Descartar histórico sequencial ($\Delta t_{1:i-1}, r_{1:i-1}$):** Modelos sem série temporal (como HLR) confundem padrões `1,0` e `0,1` e falham grosseiramente pós-esquecimento (MAPE 112.7%).
2. **Tratar múltiplas tentativas no mesmo dia como independentes (erro do dataset Duolingo):** A 1ª recordação altera o estado de memória do dia inteiro; apenas a 1ª interação do dia reflete a retenção real para treino do modelo.
3. **Usar limiar fixo único (ex.: sempre 90%) ou parâmetros rígidos (SM-2/Leitner):** Desperdiça tempo em revisões precoces onde o *spacing effect* seria maior e eleva o custo em +12.6% a +18.1%.
4. **Inserir palavras novas sem respeitar orçamento diário de revisão:** Gera explosão de esquecimentos e dívida impagável de revisões (comportamento do baseline RANDOM).
5. **Zerar estabilidade ($S$) no lapso ou continuar revisando além de $h_N = 360\text{ d}$:** Desperdício computacional e de tempo do aluno.

## 5. Tradução para Regras de Backend
- **FastAPI:** Expor `/api/v1/srs/due` aplicando teto diário de custo (`daily_cost_budget_sec = 600`, priorizando revisões pendentes antes de novos cards) e `/api/v1/srs/review` registrando `delta_t_days`, `response_time_ms` e o 1º desfecho do dia como evento canônico de série temporal (evitando poluir treino com re-tentativas intradia).
- **PostgreSQL / pgvector:** Persistir tabela append-only `review_logs(user_id, item_id, reviewed_at, delta_t, rating, elapsed_ms, prev_stability, prev_difficulty)` e tabela de estado `memory_states(user_id, item_id, stability, difficulty, last_review_at, due_at, target_reached)`. Usar `pgvector` para agrupar itens novos por similaridade semântica/lexical e inicializar $d_0$ de itens sem histórico a partir dos $k$-vizinhos mais próximos (*cold start*).
- **FSRS:** Usar biblioteca `fsrs` (evolução direta DHP/SSP-MMC $\to$ DSR) com retenção alvo parametrizável (~0.90 como teto de consolidação, permitindo políticas com maior espaçamento inicial e parada automática ao atingir `stability >= 360` dias) e reotimização periódica dos pesos $w$ sobre `review_logs` (filtrando sessões iniciadas com conhecimento prévio ou intradia).
- **Gemini API:** Em gerações de prática contextual, consultar `memory_states` no PostgreSQL para injetar prioritariamente itens próximos do intervalo ótimo ($p$ alvo) ou recém-lapidados em $d$ alto, evitando saturar o usuário com itens já consolidados ($h > 360\text{ d}$) ou excesso de vocabulário novo simultâneo.
