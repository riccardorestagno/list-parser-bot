import { devvit } from '@devvit/start/vite'
import { defineConfig } from 'vite'

// Builds src/server/index.ts into dist/server/index.cjs, the one file Reddit runs
export default defineConfig({
  plugins: [devvit()],
})
