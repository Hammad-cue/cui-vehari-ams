module.exports = {
  content: ["./app/**/*.{js,jsx}", "./components/**/*.{js,jsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["var(--font-sans)", "system-ui", "sans-serif"],
        serif: ["var(--font-serif)", "Georgia", "serif"],
        mono: ["var(--font-mono)", "ui-monospace", "monospace"],
      },
      colors: {
        // COMSATS navy, taken from the university seal
        brand: {
          50: "#f0f4fa", 100: "#dce5f3", 200: "#b9cbe6", 300: "#8aa7d3", 400: "#5a80bb", 500: "#2f5fa3",
          600: "#1d4f91", 700: "#153f7a", 800: "#0f3166", 900: "#0a2a5e", 950: "#061a3d",
        },
        // A restrained academic gold, used only for small markers (active nav, today)
        gold: { 400: "#d4b062", 500: "#b8933f", 600: "#96752c" },
        paper: "#f6f7f9",
      },
      boxShadow: {
        card: "0 1px 2px rgba(15, 23, 42, 0.04), 0 0 0 1px rgba(15, 23, 42, 0.02)",
        pop: "0 12px 32px -8px rgba(6, 26, 61, 0.18), 0 2px 6px rgba(6, 26, 61, 0.06)",
      },
      keyframes: {
        rise: { from: { opacity: 0, transform: "translateY(6px)" }, to: { opacity: 1, transform: "none" } },
        grow: { from: { transform: "scaleY(0)" }, to: { transform: "scaleY(1)" } },
        growx: { from: { transform: "scaleX(0)" }, to: { transform: "scaleX(1)" } },
        fade: { from: { opacity: 0 }, to: { opacity: 1 } },
      },
      animation: {
        rise: "rise .45s cubic-bezier(.2,.7,.2,1) both",
        grow: "grow .6s cubic-bezier(.2,.7,.2,1) both",
        growx: "growx .7s cubic-bezier(.2,.7,.2,1) both",
        fade: "fade .3s ease-out both",
      },
    },
  },
};
