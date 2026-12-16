/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "rgb(var(--c-canvas) / <alpha-value>)",
        surface: "rgb(var(--c-surface) / <alpha-value>)",
        sunken: "rgb(var(--c-sunken) / <alpha-value>)",
        paper: "rgb(var(--c-paper) / <alpha-value>)",
        ink: "rgb(var(--c-ink) / <alpha-value>)",
        muted: "rgb(var(--c-muted) / <alpha-value>)",
        line: { DEFAULT: "rgb(var(--c-line) / <alpha-value>)", strong: "rgb(var(--c-line-strong) / <alpha-value>)" },
        accent: { DEFAULT: "rgb(var(--c-accent) / <alpha-value>)", soft: "rgb(var(--c-accent-soft) / <alpha-value>)", ink: "rgb(var(--c-accent-ink) / <alpha-value>)" },
        ok: "rgb(var(--c-ok) / <alpha-value>)",
        warn: "rgb(var(--c-warn) / <alpha-value>)",
        bad: "rgb(var(--c-bad) / <alpha-value>)",
        unverified: "rgb(var(--c-unverified) / <alpha-value>)",
        studio: "rgb(var(--c-studio) / <alpha-value>)",
      },
      fontFamily: {
        sans: ["Inter", "Segoe UI", "system-ui", "sans-serif"],
        display: ["Fraunces", "Georgia", "serif"],
      },
      // Type scale: 11 meta, 12 hint, 13 label, 14 body, 15 lead body, 17 hero subhead.
      fontSize: {
        "2xs": ["0.6875rem", { lineHeight: "1rem" }],
        label: ["0.8125rem", { lineHeight: "1.25rem" }],
        md: ["0.9375rem", { lineHeight: "1.5rem" }],
        lead: ["1.0625rem", { lineHeight: "1.75rem" }],
      },
      boxShadow: {
        card: "0 1px 2px rgb(16 24 40 / 0.05)",
        pop: "0 8px 24px rgb(16 24 40 / 0.08), 0 1px 2px rgb(16 24 40 / 0.05)",
        // controls floating over the 3D scene
        float: "0 2px 8px rgb(16 24 40 / 0.12), 0 0 0 1px rgb(16 24 40 / 0.04)",
      },
      borderRadius: { xl: "0.75rem" },
      transitionTimingFunction: { DEFAULT: "cubic-bezier(0.22, 1, 0.36, 1)" },
      transitionDuration: { DEFAULT: "150ms" },
      keyframes: {
        "slide-in-right": { from: { transform: "translateX(100%)" }, to: { transform: "translateX(0)" } },
        "fade-in": { from: { opacity: "0" }, to: { opacity: "1" } },
        "sheet-up": { from: { transform: "translateY(24px)", opacity: "0" }, to: { transform: "translateY(0)", opacity: "1" } },
      },
      animation: {
        "slide-in-right": "slide-in-right 300ms cubic-bezier(0.22, 1, 0.36, 1)",
        "fade-in": "fade-in 180ms cubic-bezier(0.22, 1, 0.36, 1)",
        "sheet-up": "sheet-up 220ms cubic-bezier(0.22, 1, 0.36, 1)",
      },
    },
  },
  plugins: [],
};
