{
  "type": "object",
  "additionalProperties": false,
  "required": [
    "cefr_level",
    "numeric_score",
    "confidence_score",
    "word_count",
    "criteria_breakdown",
    "gating_caps_triggered",
    "detected_errors",
    "next_focus_pt"
  ],
  "properties": {
    "cefr_level": {
      "type": "string",
      "enum": ["A1", "A2", "B1", "B2", "C1", "C2"],
      "description": "Final calibrated CEFR level after applying gating rules."
    },
    "numeric_score": {
      "type": "integer",
      "minimum": 0,
      "maximum": 100,
      "description": "Granular score: A1(0-19), A2(20-39), B1(40-59), B2(60-79), C1(80-94), C2(95-100)."
    },
    "confidence_score": {
      "type": "number",
      "minimum": 0.0,
      "maximum": 1.0,
      "description": "Statistical confidence based on sample length and syntactic evidence."
    },
    "word_count": {
      "type": "integer",
      "minimum": 0
    },
    "criteria_breakdown": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "lexical_range",
        "grammatical_accuracy",
        "syntactic_complexity",
        "coherence_and_cohesion"
      ],
      "properties": {
        "lexical_range": {
          "type": "object",
          "additionalProperties": false,
          "required": ["level", "score", "evidence"],
          "properties": {
            "level": { "type": "string", "enum": ["A1", "A2", "B1", "B2", "C1", "C2"] },
            "score": { "type": "integer", "minimum": 0, "maximum": 100 },
            "evidence": { "type": "string", "description": "Short justification citing user vocabulary." }
          }
        },
        "grammatical_accuracy": {
          "type": "object",
          "additionalProperties": false,
          "required": ["level", "score", "evidence"],
          "properties": {
            "level": { "type": "string", "enum": ["A1", "A2", "B1", "B2", "C1", "C2"] },
            "score": { "type": "integer", "minimum": 0, "maximum": 100 },
            "evidence": { "type": "string", "description": "Short justification citing tense/agreement control." }
          }
        },
        "syntactic_complexity": {
          "type": "object",
          "additionalProperties": false,
          "required": ["level", "score", "evidence"],
          "properties": {
            "level": { "type": "string", "enum": ["A1", "A2", "B1", "B2", "C1", "C2"] },
            "score": { "type": "integer", "minimum": 0, "maximum": 100 },
            "evidence": { "type": "string", "description": "Evaluation of clause subordination and variety." }
          }
        },
        "coherence_and_cohesion": {
          "type": "object",
          "additionalProperties": false,
          "required": ["level", "score", "evidence"],
          "properties": {
            "level": { "type": "string", "enum": ["A1", "A2", "B1", "B2", "C1", "C2"] },
            "score": { "type": "integer", "minimum": 0, "maximum": 100 },
            "evidence": { "type": "string", "description": "Evaluation of discourse flow and connectors." }
          }
        }
      }
    },
    "gating_caps_triggered": {
      "type": "array",
      "items": { "type": "string" },
      "description": "List of negative gating rules that blocked a higher CEFR classification. Empty if none."
    },
    "detected_errors": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["original_span", "correction", "category", "explanation_pt"],
        "properties": {
          "original_span": { "type": "string" },
          "correction": { "type": "string" },
          "category": {
            "type": "string",
            "enum": [
              "verb_tense",
              "subject_verb_agreement",
              "preposition",
              "article_determiner",
              "word_order",
              "false_friend_l1",
              "collocation_vocabulary",
              "mechanics_spelling"
            ]
          },
          "explanation_pt": {
            "type": "string",
            "description": "Concise rule explanation in Portuguese for the learner."
          }
        }
      }
    },
    "next_focus_pt": {
      "type": "string",
      "description": "Single highest-leverage grammar or vocabulary target to unlock the next CEFR level, in Portuguese."
    }
  }
}
