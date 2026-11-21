/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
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
        kannada: ["'Nirmala UI'", "'Tunga'", "'Noto Sans Kannada'", "sans-serif"],
      }
    },
  },
  plugins: [],
}
