# O Papel da Consciência e a Hipótese do Noticing — Schmidt (1990)

## 1. Tese Central e Evidência Empírica
Schmidt (1990) refuta a aprendizagem subliminar de línguas e formula a **Hipótese do Noticing**: o **noticing** (consciência focal) é condição necessária e suficiente para converter *input* em *intake* preliminar (*preliminary intake*).
- **Estudo de Caso (Schmidt & Frota, 1986):** Acompanhamento de 5 meses em português brasileiro (50 h iniciais de aula + diário de noticing + gravações mensais; 21 construções verbais, 14 ensinadas). Ensinar em aula ou expor frequentemente no input não garantiu aquisição: formas longas de interrogativa (*"o que é que"*) compunham **43%** das perguntas da interlocutora já na 1ª fita, mas foram processadas só pelo sentido e ignoradas na forma por 5 meses — emergindo na produção apenas nas semanas 21–22, logo após registro consciente no diário.
- **Limites da Percepção Subliminar:** Tarefas de *shadowing* (Cherry, 1953; Bowers, 1984) mostram perda total do canal desatendido, exceto se interrompidas imediatamente (memória de curto prazo sem passagem à LTM). Experimentos subliminares (Corteen & Wood, 1972; Marcel, 1983; Eich, 1984) apenas ativam estruturas **já existentes** na memória (palavras nativas familiares), sem criar novas representações (Ericsson & Simon, 1984; Underwood, 1976, 1982b). Revisão de ~200 estudos por Brewer (1974): apenas participantes *aware* adquiriram condicionamento.
- **Atenção e Conhecimento Explícito:** Estudos de instrução e consciência de regra (Hulstijn & Hulstijn, 1984; van Baalen, 1983; Chaudron, 1988; Tucker et al., 1977) apontam vantagem para foco explícito e compreensão (*understanding*) na generalização e velocidade de aquisição.

## 2. Mecanismos e Taxonomias
**Três Dimensões de Consciência:**
1. **Consciência como *Awareness* (3 níveis):**
   - *Nível 1 — Perception:* Organização sensorial interna; pode ocorrer sem consciência (percepção subliminar).
   - *Nível 2 — Noticing (Focal Awareness):* Experiência subjetiva de registro no foco atencional / memória de trabalho (*working memory*); verificável por relato verbal concorrente ou imediato. É o portão obrigatório para converter *input* em *intake*.
   - *Nível 3 — Understanding:* Análise, comparação entre instâncias, *insight* e resolução de problemas; acelera formação e ajuste de hipóteses.
2. **Consciência como *Intention*:** Esforço deliberado vs. aprendizagem incidental (dissociável da *awareness*: pode-se notar algo sem intenção se a tarefa exigir).
3. **Consciência como *Knowledge*:** Contínuo implícito–explícito e dicotomia declarativo (não-analisado $\to$ analisado) vs. procedural (controlado $\to$ automático) (Bialystok & Ryan, 1985), além de processamento distribucional/PDP para frequências vs. raciocínio serial consciente para regras.

**Cinco Determinantes do *Noticing* no Input:**
1. **Expectativas / Priming instrucional** (Baars, 1983).
2. **Frequência no input** (Larsen-Freeman, 1976).
3. **Saliência perceptual** (Slobin, 1985; Henrichsen, 1984): morfemas presos, átonos, contraídos ou homófonos (ex.: `who'd` = *who had / did / would*) falham em atrair atenção.
4. **Habilidade/Automaticidade prévia** (Van Patten, 1985, 1987): se o processamento de significado consome toda a atenção, não sobram recursos para a forma.
5. **Demandas da tarefa (*Task Demands*)** (Ericsson & Simon, 1984): memoriza-se exatamente o que é necessário atender para cumprir a tarefa.

## 3. Limiares e Parâmetros Quantitativos
- **43% de frequência no input** foi insuficiente por **5 meses** sem *noticing* (Schmidt & Frota, 1986).
- **~13 anos de idade:** Limiar desenvolvimental em que declina a captação incidental aberta de traços não essenciais à tarefa (Miller, 1985; Ceci & Howe, 1982); adultos exigem atenção seletiva direcionada para adquirir morfologia redundante ou não saliente.
- **>80% de acurácia** em aspecto verbal (Schmidt & Frota, 1986) alcançada via associação lexical (*estativos* $\to$ imperfeito; *pontuais* $\to$ perfeito) e frequência notada — mostrando que desempenho alto pode mascarar ausência de regra abstrata inconsciente.
- **Janela de verificação de *noticing*:** Relatos verbais só têm validade se coletados de forma **concorrente ou imediatamente após** o estímulo (Ericsson & Simon, 1980).
- **Retenção:** *Noticing* passageiro (ex.: repetição imediata sem processamento profundo, Craik & Lockhart, 1972) não garante armazenamento duradouro em LTM.

## 4. Anti-Padrões (O que destrói o aprendizado segundo o estudo)
1. **Exposição passiva / "Aprendizado subliminar" ou multitarefa com áudio de fundo:** Atenção dividida impede entrada na memória de trabalho e descarta o estímulo antes da LTM.
2. **Tarefas onde a forma-alvo é dispensável para o sucesso:** Se o usuário resolve a tarefa só por pistas lexicais/semânticas, não há *noticing* de morfemas redundantes (ex.: `-s`, `-ed`, contrações).
3. **Confiar em mera frequência de formas fonologicamente reduzidas:** Morfemas átonos/homófonos exigem destaque perceptual explícito (*consciousness-raising*).
4. **Tratar *noticing* superficial como aprendizado concluído:** Sem processamento elaborativo (*understanding*) ou reutilização, o item se perde após a memória de curto prazo.

## 5. Tradução para Regras de Backend
- **FastAPI:** Em `/api/v1/input/consume` e `/api/v1/practice/submit`, exigir tarefas com *task demands* acopladas à forma-alvo (ex.: preencher/identificar morfema reduzido antes de liberar avanço) e coletar micro-confirmação imediata ("Qual forma você ouviu/notou?") logo após o estímulo para não perder a janela de relato.
- **PostgreSQL / pgvector:** Criar `noticing_logs` (`user_id`, `target_form_id`, `salience_level` ['bound'/'contracted'/'homophonous'/'salient'], `noticed_at`, `understanding_note`, `depth_score`) e usar `pgvector` para recuperar sentenças com contraste mínimo (*minimal pairs* de formas reduzidas como `who'd` vs. `who would`) quando a taxa de *noticing* for baixa.
- **FSRS:** Não inicializar nem promover estabilidade ($S$) de um item gramatical apenas por `exposure_count` no input. O card só entra em ciclo ativo FSRS após evento validado de `noticed == True`; itens de baixa saliência perceptual recebem `difficulty` ($D_0$) inicial mais alta.
- **Gemini API:** Aplicar *input enhancement* e *consciousness-raising* nos prompts: destacar formas contraídas/átonas no feedback pós-escuta, gerar pares contrastivos focados no erro específico e incluir breve explicação de *Level 3 Understanding* ("por que essa forma muda o sentido") após o usuário notar a forma.
