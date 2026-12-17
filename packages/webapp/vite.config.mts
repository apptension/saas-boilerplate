import dns from 'dns';
import { join, dirname } from 'path';
import { fileURLToPath } from 'url';
import { createRequire } from 'module';

import { viteCommonjs } from '@originjs/vite-plugin-commonjs';
import legacy from '@vitejs/plugin-legacy';
import react from '@vitejs/plugin-react';
import tailwind from 'tailwindcss';
import autoprefixer from 'autoprefixer';
import { UserConfig, defineConfig, loadEnv } from 'vite';
import svgr from 'vite-plugin-svgr';
import viteTsConfigPaths from 'vite-tsconfig-paths';

// ESM-compatible __dirname and require
const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);
const require = createRequire(import.meta.url);

dns.setDefaultResultOrder('verbatim');

// Every key webapp-libs/webapp-core/src/config/env.ts reads: add a new key there and here.
const PROCESS_ENV_KEYS = [
  'VITE_BASE_API_URL',
  'VITE_ENVIRONMENT_NAME',
  'VITE_SENTRY_DSN',
  'VITE_WEB_APP_URL',
  'VITE_EMAIL_ASSETS_URL',
  'PUBLIC_URL',
  'VITE_CONTENTFUL_SPACE',
  'VITE_CONTENTFUL_ENV',
  'VITE_CONTENTFUL_TOKEN',
  'VITE_STRIPE_PUBLISHABLE_KEY',
  'VITE_GOOGLE_ANALYTICS_TRACKING_ID',
  'VITE_ENABLE_SSO',
  'VITE_ENABLE_PASSKEYS',
  'VITE_ENABLE_SOCIAL_LOGIN',
  'VITE_ENABLE_PASSWORD_LOGIN',
];

export default defineConfig(({ mode }): UserConfig => {
  const env = loadEnv(mode, process.cwd());

  // A key missing from .env reads as undefined, so env.ts falls back to its defaults instead of throwing
  // "process is not defined" in the dev server.
  const undefinedProcessEnv = PROCESS_ENV_KEYS.reduce((prev, key) => {
    return {
      ...prev,
      ['process.env.' + key]: 'undefined',
    };
  }, {});

  // expose .env as process.env instead of import.meta since jest does not import meta yet
  const envWithProcessPrefix = Object.entries(env).reduce((prev, [key, val]) => {
    return {
      ...prev,
      ['process.env.' + key]: `"${val}"`,
    };
  }, undefinedProcessEnv);

  return {
    cacheDir: '../../node_modules/.vite/webapp',

    server: {
      port: 3000,
      host: 'localhost',
      allowedHosts: ['zechariah-untainting-unvolubly.ngrok-free.dev'],
      open: true,
      headers: {
        // Disable caching in development to prevent stale JavaScript
        'Cache-Control': 'no-store, no-cache, must-revalidate, proxy-revalidate',
        'Pragma': 'no-cache',
        'Expires': '0',
      },
      proxy: {
        '/api': {
          target: 'http://localhost:5001',
          changeOrigin: true,
          ws: true,
          cookieDomainRewrite: 'localhost',
          secure: false,
        },
        '/static/graphene_django': {
          target: 'http://localhost:5001',
          changeOrigin: true,
        },
      },
    },

    preview: {
      port: 4300,
      host: 'localhost',
    },

    define: envWithProcessPrefix,

    css: {
      postcss: {
        plugins: [tailwind({ config: join(__dirname, 'tailwind.config.ts') }), autoprefixer()],
      },
    },

    plugins: [
      legacy(),
      react(),
      viteTsConfigPaths({
        projects: ['../../tsconfig.base.json'],
      }),
      svgr({
        svgrOptions: { icon: true },
        include: ['**/*.svg', '**/*.svg?react'],
        exclude: [],
      }),
      viteCommonjs(),
    ],

    build: {
      outDir: 'build',
    },

    resolve: {
      // Vite 6: Default conditions changed - explicitly set if needed
      // Defaults are now: ['module', 'browser', 'development|production']
      conditions: ['module', 'browser', 'development', 'production'],
      alias: {
        'fs': require.resolve('rollup-plugin-node-builtins'),
        'path': require.resolve('rollup-plugin-node-builtins'),
      },
    },
  };
});
