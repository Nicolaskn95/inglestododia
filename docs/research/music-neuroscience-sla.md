# Neurociência da Música, SLA e Acessibilidade Cognitiva (TAB) no Aprendizado de Inglês

Documento de referência científica para o módulo **Treino com Música** (*Music Immersion*), fundamentado em estudos revisados por pares de neurociência cognitiva, aquisição de segunda língua (SLA) e design adaptativo no Transtorno Afetivo Bipolar (TAB).

---

## 1. Fundamentos Empíricos (Música × Linguagem × Memória)

### 1.1 Dopamina Endógena e Consolidação Hipocampal (Salimpoor et al., 2011, 2013)
- **Evidência:** Estudos com PET e fMRI (*Nature Neuroscience*, 2011; *Science*, 2013) demonstraram liberação de dopamina no estriado (núcleo *accumbens* e caudado) tanto na **antecipação** quanto no **pico emocional** ao ouvir música prazerosa.
- **Mecanismo mnemônico:** A sinalização dopaminérgica estriatal modula a potenciação de longa duração (LTP) entre o hipocampo e o córtex pré-frontal, marcando estímulos linguísticos concomitantes como emocionalmente salientes e elevando a retenção episódica.
- **Aplicação no sistema:** O player executa recortes curtos (`6–15 s`) iniciando `2 s` antes do verso-alvo (gerando antecipação prosódica) e **pausa exatamente após o clímax contextual**, apresentando o desafio enquanto o engajamento dopaminérgico está ativo.

### 1.2 Hipótese OPERA & Plasticidade Auditivo-Linguística (Patel, 2011; Kraus & Chandrasekaran)
- **Evidência:** A hipótese **OPERA** (*Overlap, Precision, Emotion, Repetition, Attention*) propõe que a música impulsiona neuroplasticidade nas redes compartilhadas de processamento da fala (córtex auditivo e giro frontal inferior) quando exige precisão acústica somada a emoção, repetição natural e atenção sustentada.
- **Fala conectada real:** A prosódia musical evidencia reduções naturais do inglês falado (*"gonna"*, *"wanna"*, *"ain't"*, *"'cause"*, vinculações consonantais), que costumam desaparecer em áudios artificiais lentos.
- **Aplicação no sistema:** Cada trecho expõe explicitamente o mapeamento `spokenToStandard` (*Fala Cantada → Forma Padrão*) junto à opção de reouvir o mesmo trecho curto quantas vezes o aprendiz desejar, sem punição temporal.

### 1.3 Alça Fonológica e *Listen-and-Sing* (Baddeley; Ludke, Ferreira & Overy, 2014; Kang & Williamson, 2013)
- **Evidência:** Em ensaio experimental controlado (*Memory & Cognition*, 2014), adultos treinados no paradigma **ouvir-e-cantar (*listen-and-sing*)** alcançaram recordação significativamente superior de frases em idioma estrangeiro em comparação à repetição falada ou rítmica isolada.
- **Mecanismo na memória de trabalho:** Melodia e ritmo funcionam como andaime (*chunking* prosódico) na **alça fonológica** de Baddeley, unificando sílabas em gestalts auditivas estáveis e reduzindo o **Filtro Afetivo / ansiedade linguística** (FLCA).
- **Aplicação no sistema:** Após a revelação do desafio, o sistema oferece uma etapa **opcional** de *shadowing*/canto ou produção de uma frase curta própria com a expressão aprendida, consolidando como `ActiveChunk` atômico (`learning_units` + **FSRS**) sem transformar a escuta em obrigação punitiva.

### 1.4 Efeito Geração & Carga de Envolvimento (Slamecka & Graf, 1978; Hulstijn & Laufer, 2001; Nation)
- **Evidência:** Informações ativamente **geradas ou inferidas** pelo aprendiz criam traços de memória mais duradouros do que traduções lidas passivamente (*Generation Effect*). Pela *Involvement Load Hypothesis* (Hulstijn & Laufer, 2001), a retenção lexical depende da tríade **Necessidade (*Need*) + Busca (*Search*) + Avaliação (*Evaluation*)**.
- **Aplicação no sistema:** O desafio **Detetive de Contexto** apresenta 3 alternativas plausíveis em contexto — incluindo traduções literais armadilha — para estimular *Search & Evaluation* antes de revelar `contextClue` e `formNote` (*Focus on Form* em até 2 frases).

---

## 2. Salvaguardas para Perfil TAB (`cognitive_profile == "tab_support"`)

Cruzando a neurociência musical com as regras extraídas em [tab-bipolar-pedagogy.md](file:///C:/Users/nicol/Desktop/projetos/inglestododia/docs/research/tab-bipolar-pedagogy.md) e [sweller-cognitive-load.md](file:///C:/Users/nicol/Desktop/projetos/inglestododia/docs/research/sweller-cognitive-load.md):

1. **Bloqueio de *Split-Attention* e Limite de Memória de Trabalho (Sweller, 2017; Ha et al., 2012):**
   - Exibir **apenas as `2–4` linhas sincronizadas do recorte** (`6–15 s`), jamais a letra completa de uma só vez.
   - Limitar cada exercício a **1 expressão-alvo única** (`target.phrase`), evitando o custo severo de alternância cognitiva no TAB ($\varepsilon^2 = 0.79$, Sakın et al., 2026).
2. **Calibragem por Proficiência / *Expertise-Reversal* (Sweller, 2017):**
   - Para **A1/A2**, perguntas, pistas (`contextClue`) e explicações (`formNote`) usam português claro com exemplos concretos, evitando metalinguagem técnica obscura; para **B1+**, elevam-se os desafios para expressões idiomáticas e nuances pragmáticas.
3. **Contenção Anti-Hiperestimulação e Regulação do Humor (Ha et al., 2012; Rotenberg et al., 2025; Chau et al., 2026):**
   - Mania correlaciona-se negativamente com evocação verbal tardia ($r = -0.441$), e vídeos em cadeia contínua favorecem aceleração/compulsividade.
   - Em `tab_support`, **proíbe-se *autoplay* infinito** entre faixas, aplica-se pausa de respiração/checagem gentil a cada `2` trechos concluídos e limita-se a injeção de novos `ActiveChunk` no FSRS ao teto diário (`4` unidades ou `0` se trava anti-hipomania ativa).
4. **Reforço Positivo e Zero Penalidade por Latência (Veeh et al., 2017):**
   - Tempo gasto ouvindo o trecho repetidas vezes não penaliza estabilidade nem dificuldade no `py-fsrs` (`ignore_latency_penalties = True`), e erros na inferência mostram imediatamente a pista contextual acolhedora sem quebrar *streak*.

---

## 3. Fluxo Técnico Leve & Anti-Poluição Vetorial

- **Sem tráfego de mídia no servidor:** O backend armazena apenas metadados (`video_id`, `start_seconds`, `end_seconds`, `lines`, `target`, `detective_challenge`); a reprodução ocorre diretamente no navegador via **YouTube IFrame Player API**.
- **Anti-poluição no `$vectorSearch` (`CLAUDE.md` §4):** Letras brutas nunca são embeddadas em `learning_units`. Apenas a expressão consolidada escolhida pelo aprendiz é salva como `UnitType.ACTIVE_CHUNK` atômico (`<= 150` tokens, `origin_mode="music_immersion"`), integrando-se naturalmente às revisões futuras dos modos Diário e Entrevista.
