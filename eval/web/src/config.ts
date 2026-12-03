type BuildEnv = Record<string, unknown>;

const dnsLabel = '[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?';
const hostName = new RegExp(`^${dnsLabel}(?:\\.${dnsLabel})*$`, 'i');
const projectId = /^[a-z][a-z0-9-]{4,28}[a-z0-9]$/;
const cloudRunService = /^[a-z](?:[a-z0-9-]*[a-z0-9])?$/;

/** Trim a build setting and report its variable name and expected format when validation fails. */
function setting(env: BuildEnv, name: string, pattern: RegExp, expected: string): string {
  const raw = env[name];
  const value = typeof raw === 'string' ? raw.trim() : '';
  if (!pattern.test(value)) throw new Error(`${name} must be ${expected}`);
  return value;
}

/** Accept an HTTPS origin, an HTTP loopback origin or the same-origin marker when enabled. */
function apiOrigin(env: BuildEnv, allowSameOrigin: boolean): string {
  const name = 'VITE_EVAL_API_URL';
  if (allowSameOrigin && env[name] === '/') return '';
  const expected = 'an HTTPS origin or an HTTP loopback origin';
  const value = setting(env, name, /^https?:\/\/[^/?#\s]+\/?$/, expected);
  const url = URL.canParse(value) ? new URL(value) : null;
  const loopback = url && ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname);
  if (!url || url.href !== `${url.origin}/` || (url.protocol !== 'https:' && !loopback)) {
    throw new Error(`${name} must be ${expected}`);
  }
  return url.origin;
}

/** Validate the API, Firebase and Cloud Logging settings together before the app starts. */
export function parseConfig(env: BuildEnv, allowSameOrigin = false) {
  return {
    evalApiUrl: apiOrigin(env, allowSameOrigin),
    firebase: {
      apiKey: setting(env, 'VITE_FIREBASE_API_KEY', /^\S+$/, 'the Firebase web API key'),
      authDomain: setting(env, 'VITE_FIREBASE_AUTH_DOMAIN', hostName, 'a hostname'),
      projectId: setting(env, 'VITE_FIREBASE_PROJECT_ID', projectId, 'a Firebase project ID'),
      appId: setting(env, 'VITE_FIREBASE_APP_ID', /^1:[0-9]+:web:[a-z0-9]+$/, 'a Firebase web app ID'),
    },
    logging: {
      project: setting(env, 'VITE_EVAL_LOG_PROJECT', projectId, 'a Google Cloud project ID'),
      workerService: setting(env, 'VITE_EVAL_WORKER_SERVICE', cloudRunService, 'a Cloud Run service name'),
    },
  };
}

/** Read Vite's build settings and allow the same-origin API marker during development. */
export function getConfig() {
  return parseConfig(import.meta.env, import.meta.env.DEV);
}
