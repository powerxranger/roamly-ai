/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        paper: '#FBF6EC',
        cream: '#FFFDF8',
        ink: '#2A211A',
        terracotta: '#C2542C',
        marigold: '#E9A23B',
        inkblue: '#23395B',
        forest: '#3F6B4F',
        line: '#E4D5C0',
        muted: '#8A7A68',
        brand: {
          50: '#eff6ff',
          100: '#dbeafe',
          200: '#bfdbfe',
          300: '#93c5fd',
          400: '#60a5fa',
          500: '#3b82f6',
          600: '#2563eb',
          700: '#1d4ed8',
          800: '#1e40af',
          900: '#1e3a8a',
        },
      },
      fontFamily: {
        sans: ['Manrope', 'Inter', 'system-ui', '-apple-system', 'sans-serif'],
        display: ['Fraunces', 'Georgia', 'serif'],
        mono: ['IBM Plex Mono', 'monospace'],
      },
      boxShadow: {
        paper: '0 1px 2px rgba(42, 33, 26, 0.04), 0 12px 40px rgba(42, 33, 26, 0.07)',
      },
    },
  },
  plugins: [],
}
