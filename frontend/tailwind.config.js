/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        navy: {
          950: '#090e1a',
          900: '#0f172a',
          850: '#131c2e',
          800: '#1a253b',
        },
      },
    },
  },
  plugins: [],
}
