export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        ink: { DEFAULT: '#13201f', deep: '#2a2b2b', surface: '#f5faf8', border: '#afcbc5', paper: '#e4f0ed', white: '#ffffff', muted: '#44605d' },
        brand: { DEFAULT: '#1d5c58', accent: '#c4271d' },
        status: { info: '#1d5c58', normal: '#3b7a57', caution: '#7a5600', warning: '#c4271d', danger: '#a81e17' },
      },
      borderRadius: { control: '10px', card: '14px', panel: '16px' },
      spacing: { 18: '4.5rem' },
      fontFamily: { sans: ['Figtree', 'system-ui', 'sans-serif'], display: ['Fraunces', 'Georgia', 'serif'] },
    },
  },
  plugins: [],
};
