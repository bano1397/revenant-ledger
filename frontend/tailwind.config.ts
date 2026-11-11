import type { Config } from "tailwindcss";

/**
 * Haunted ledger Theme (Requirement 5.1). Layout uses logical utilities only
 * (`ms-*`, `me-*`, `ps-*`, `pe-*`, `start-*`, `end-*`, `text-start`), so
 * `dir="rtl"` mirrors every screen without extra rules (Requirement 4.3).
 */
const URDU_STACK = ["Noto Nastaliq Urdu", "Noto Naskh Arabic", "Jameel Noori Nastaleeq", "serif"];

const config: Config = {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        // Night background and surfaces. Text on night: parchment (contrast > 12:1).
        night: {
          950: "#0b0a09",
          900: "#14110e",
          800: "#211c17",
          700: "#2f2821",
          600: "#4a4036",
        },
        // Ledger paper and its ink. Ink on paper: contrast > 12:1.
        paper: {
          50: "#f7f0de",
          100: "#efe4c8",
          200: "#e2d3ad",
        },
        ink: {
          900: "#1d1712",
          700: "#3b3026",
        },
        // Lantern amber for glow, focus and primary actions.
        lantern: {
          200: "#fde7a8",
          300: "#fcd34d",
          400: "#f5b941",
          500: "#e09a1f",
          700: "#8a5a0b",
        },
        blood: {
          300: "#fca5a5",
          600: "#b42318",
          700: "#912018",
        },
      },
      fontFamily: {
        urdu: URDU_STACK,
      },
      lineHeight: {
        urdu: "1.9",
      },
      keyframes: {
        // Lantern_Glow pulse: halo only, never the text itself.
        "gk-glow": {
          "0%, 100%": { boxShadow: "0 0 0 2px #f5b941, 0 0 8px 2px rgba(245, 185, 65, 0.35)" },
          "50%": { boxShadow: "0 0 0 2px #f5b941, 0 0 18px 6px rgba(245, 185, 65, 0.6)" },
        },
        // Lantern sweep across the photo while reading.
        "gk-sweep": {
          "0%": { transform: "translateX(-100%)" },
          "100%": { transform: "translateX(100%)" },
        },
      },
      animation: {
        "gk-glow": "gk-glow 1.6s ease-in-out infinite",
        "gk-sweep": "gk-sweep 3s linear infinite",
      },
    },
  },
  plugins: [],
};

export default config;
