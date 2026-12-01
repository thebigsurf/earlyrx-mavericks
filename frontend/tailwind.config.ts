import type { Config } from "tailwindcss";

const v = (name: string): string => `var(--${name})`;
// Colours go through color-mix so opacity modifiers (bg-surface/60, ring-alert/30) actually render;
// with plain var() Tailwind silently drops every /NN class.
const c = (name: string): string => `color-mix(in srgb, var(--${name}) calc(<alpha-value> * 100%), transparent)`;

export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        bg: c("bg"),
        surface: c("surface"),
        sunken: c("sunken"),
        text: c("text"),
        muted: c("muted"),
        border: c("border"),
        borderStrong: c("border-strong"),
        accent: c("accent"),
        accentFg: c("accent-fg"),
        accentSoft: c("accent-soft"),
        accentText: c("accent-text"),
        shell: c("shell"),
        shellFg: c("shell-fg"),
        shellMuted: c("shell-muted"),
        shellActive: c("shell-active"),
        normal: c("normal"),
        normalBg: c("normal-bg"),
        watch: c("watch"),
        watchBg: c("watch-bg"),
        alert: c("alert"),
        alertBg: c("alert-bg"),
        onAlert: c("on-alert"),
        stamp: c("stamp-ink"),
        confHigh: c("conf-high"),
        confHighBg: c("conf-high-bg"),
        confUnc: c("conf-unc"),
        confUncBg: c("conf-unc-bg"),
        confUnk: c("conf-unk"),
        confUnkBg: c("conf-unk-bg"),
      },
      fontFamily: {
        display: v("font-display"),
        sans: v("font-body"),
        mono: v("font-mono"),
      },
      borderRadius: { md: "6px", lg: "8px", xl: "14px" },
      boxShadow: { 1: v("shadow-1"), 2: v("shadow-2"), 3: v("shadow-3") },
      fontSize: {
        display: ["3.75rem", { lineHeight: "1", fontWeight: "600" }],
        h1: ["2.375rem", { lineHeight: "1.05", fontWeight: "600" }],
        h2: ["1.75rem", { lineHeight: "1.1", fontWeight: "600" }],
        h3: ["1.3125rem", { lineHeight: "1.2", fontWeight: "600" }],
        "num-lg": ["2.75rem", { lineHeight: "1", fontWeight: "600" }],
        asha: ["1.25rem", { lineHeight: "1.5", fontWeight: "500" }],
        "asha-h": ["1.75rem", { lineHeight: "1.3", fontWeight: "700" }],
      },
      keyframes: {
        pulseSoft: { "0%,100%": { opacity: "1" }, "50%": { opacity: "0.6" } },
        slideIn: { from: { opacity: "0", transform: "translateY(-8px)" }, to: { opacity: "1", transform: "none" } },
        ring: {
          "0%,100%": { boxShadow: "0 0 0 0 rgb(179 38 30 / 0.4)" },
          "50%": { boxShadow: "0 0 0 14px rgb(179 38 30 / 0)" },
        },
        draw: { to: { strokeDashoffset: "0" } },
      },
      animation: {
        skeleton: "pulseSoft 1.2s ease-in-out infinite",
        slideIn: "slideIn 200ms ease-out",
        ring: "ring 1.4s ease-in-out infinite",
        draw: "draw 300ms ease-out forwards",
      },
    },
  },
  plugins: [],
} satisfies Config;
