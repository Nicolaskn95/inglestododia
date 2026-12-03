export const DESIGN_TOKENS = {
  colors: {
    emerald: {
      base: "#58CC02",
      depth: "#46A302",
      hover: "#61E002",
      soft: "#ECFDF0",
      text: "#2B6B00",
    },
    cobalt: {
      base: "#1CB0F6",
      depth: "#1899D6",
      hover: "#2BB9FC",
      soft: "#EBF8FF",
      text: "#0369A1",
    },
    amber: {
      base: "#FF9600",
      depth: "#D97B00",
      soft: "#FFF7E6",
      text: "#9A5200",
    },
    coral: {
      base: "#FF4B4B",
      depth: "#D93636",
      soft: "#FFF0F0",
      text: "#B91C1C",
    },
    surface: {
      canvas: "#F7F9FC",
      card: "#FFFFFF",
      subtle: "#EEF2F7",
      border: "#E2E8F0",
    },
    ink: {
      primary: "#1E293B",
      secondary: "#475569",
      muted: "#64748B",
    },
  },
  sessionProportions: {
    warmupPct: 20,
    productionPct: 60,
    feedbackPct: 20,
  },
  tactile: {
    pressable:
      "border-b-4 active:border-b-0 active:translate-y-1 transition-all duration-100 select-none",
    focusRing:
      "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt focus-visible:ring-offset-2",
  },
} as const;

export type DesignTokens = typeof DESIGN_TOKENS;
