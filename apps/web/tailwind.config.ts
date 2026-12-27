import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        desk: "#E4E8EB",
        line: "#BFC8CF",
        edge: "#6B7884", // borders of controls: 3:1 on white and on the desk
        ink: { DEFAULT: "#17212B", soft: "#4A5661" },
        stamp: { DEFAULT: "#3D2F8F", dark: "#2B2069" },
        marker: "#FFE14D", // one meaning only: look here
        good: "#17633C",
        bad: "#A3182B",
      },
      fontFamily: { sans: ["Archivo Variable", "Segoe UI", "system-ui", "sans-serif"] },
    },
  },
  plugins: [],
};
export default config;
