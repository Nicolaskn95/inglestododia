import type { Config } from "tailwindcss";
import tailwindcssAnimate from "tailwindcss-animate";

const config: Config = {
  content: ["./src/**/*.{ts,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        surface: {
          canvas: "#F7F9FC",
          card: "#FFFFFF",
          subtle: "#EEF2F7",
          border: "#E2E8F0",
        },
        brand: {
          emerald: "#58CC02",
          "emerald-dark": "#46A302",
          "emerald-hover": "#61E002",
          "emerald-soft": "#ECFDF0",
          cobalt: "#1CB0F6",
          "cobalt-dark": "#1899D6",
          "cobalt-hover": "#2BB9FC",
          "cobalt-soft": "#EBF8FF",
          amber: "#FF9600",
          "amber-dark": "#D97B00",
          "amber-soft": "#FFF7E6",
          coral: "#FF4B4B",
          "coral-dark": "#D93636",
          "coral-soft": "#FFF0F0",
        },
        ink: {
          primary: "#1E293B",
          secondary: "#475569",
          muted: "#64748B",
        },
      },
      fontFamily: {
        sans: ["var(--font-sans)", "system-ui", "-apple-system", "sans-serif"],
        display: ["var(--font-display)", "var(--font-sans)", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "SFMono-Regular", "monospace"],
      },
      borderRadius: {
        "2xl": "1rem",
        "3xl": "1.25rem",
      },
      boxShadow: {
        card: "0 2px 0 0 #E2E8F0",
        "card-cobalt": "0 3px 0 0 #BAE6FD",
        "card-emerald": "0 3px 0 0 #BBF7D0",
      },
      keyframes: {
        "pop-in": {
          "0%": { opacity: "0", transform: "scale(0.96) translateY(4px)" },
          "100%": { opacity: "1", transform: "scale(1) translateY(0)" },
        },
        "flame-pulse": {
          "0%, 100%": { transform: "scale(1)" },
          "50%": { transform: "scale(1.08)" },
        },
      },
      animation: {
        "pop-in": "pop-in 180ms cubic-bezier(0.16, 1, 0.3, 1) forwards",
        "flame-pulse": "flame-pulse 2.4s ease-in-out infinite",
      },
    },
  },
  plugins: [tailwindcssAnimate],
};

export default config;
