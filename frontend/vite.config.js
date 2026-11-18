import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// The backend only accepts browser calls from http://localhost:3000 and
// http://localhost:5173, so the dev server must stay on 5173 (strictPort).
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, strictPort: true },
});
