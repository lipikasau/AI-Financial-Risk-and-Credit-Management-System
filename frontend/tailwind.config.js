/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "sans-serif"],
      },
      colors: {
        navy: {
          950: "#070D1B",
          900: "#0B132B",
          800: "#1C2541",
          700: "#283558",
        },
      },
    },
  },
  plugins: [],
};
