import { defineConfig } from 'vitest/config'

// Pure logic runs in node; the Vite app config (React, Tailwind) is not needed.
export default defineConfig({
  test: {
    environment: 'node',
    include: ['src/**/*.test.ts'],
  },
})
