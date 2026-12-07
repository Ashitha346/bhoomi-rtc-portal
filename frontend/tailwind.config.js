/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        brand: {
          900: "var(--brand-900)",
          700: "var(--brand-700)",
          500: "var(--brand-500)",
          300: "var(--brand-300)",
          surface: "var(--brand-surface)",
          border: "var(--brand-border)",
          muted: "var(--brand-muted)",
        },
        terra: {
          bg: "var(--terra-bg)",
          primary: "var(--terra-primary)",
          "primary-hover": "var(--terra-primary-hover)",
          supporting: "var(--terra-supporting)",
          surface: "var(--terra-surface)",
          border: "var(--terra-border)",
          text: "var(--terra-text)",
          muted: "var(--terra-muted)",
        },
        bhoomi: {
          bg: "#E7F0DC",
          primary: "#597445",
          secondary: "#658147",
          accent: "#729762",
          dark: "#2A3A20",
          border: "#D1DFC3",
          surface: "#FFFFFF",
        }
      },
      fontFamily: {
        sans: ["'Noto Sans'", "'Noto Sans Kannada'", "'Nirmala UI'", "sans-serif"],
        kannada: ["'Noto Sans Kannada'", "'Nirmala UI'", "'Tunga'", "sans-serif"],
      }
    },
  },
  plugins: [],
}
