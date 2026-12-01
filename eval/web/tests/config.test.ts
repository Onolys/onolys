import { describe, expect, it } from 'vitest';
import { parseConfig } from '@/config';

const env = {
  VITE_EVAL_API_URL: 'https://eval-api.example.test/',
  VITE_FIREBASE_API_KEY: 'public-browser-key',
  VITE_FIREBASE_AUTH_DOMAIN: 'eval-auth.example.test',
  VITE_FIREBASE_PROJECT_ID: 'eval-auth-project',
  VITE_FIREBASE_APP_ID: '1:123:web:abc',
  VITE_EVAL_LOG_PROJECT: 'eval-log-project',
  VITE_EVAL_WORKER_SERVICE: 'eval-test-worker',
};

describe('eval web build settings', () => {
  it('uses the configured API origin, Firebase app, and logging target', () => {
    expect(parseConfig(env)).toEqual({
      evalApiUrl: 'https://eval-api.example.test',
      firebase: {
        apiKey: env.VITE_FIREBASE_API_KEY,
        authDomain: env.VITE_FIREBASE_AUTH_DOMAIN,
        projectId: env.VITE_FIREBASE_PROJECT_ID,
        appId: env.VITE_FIREBASE_APP_ID,
      },
      logging: { project: env.VITE_EVAL_LOG_PROJECT, workerService: env.VITE_EVAL_WORKER_SERVICE },
    });
  });

  it('allows a loopback API origin for local development', () => {
    expect(parseConfig({ ...env, VITE_EVAL_API_URL: 'http://127.0.0.1:8000' }).evalApiUrl).toBe('http://127.0.0.1:8000');
  });

  it('allows explicit same-origin routing only for local dev', () => {
    const local = { ...env, VITE_EVAL_API_URL: '/' };
    expect(parseConfig(local, true).evalApiUrl).toBe('');
    expect(() => parseConfig(local)).toThrow('VITE_EVAL_API_URL');
  });

  it.each(Object.keys(env))('requires %s', key => {
    expect(() => parseConfig({ ...env, [key]: '' })).toThrow(key);
  });

  it.each([
    ['VITE_EVAL_API_URL', '/v1'],
    ['VITE_EVAL_API_URL', 'http://eval-api.example.test'],
    ['VITE_EVAL_API_URL', 'https://eval-api.example.test/v1'],
    ['VITE_EVAL_API_URL', 'https://user:pass@eval-api.example.test'],
    ['VITE_FIREBASE_AUTH_DOMAIN', 'https://eval-auth.example.test'],
    ['VITE_FIREBASE_PROJECT_ID', 'project/id'],
    ['VITE_FIREBASE_APP_ID', 'ios-app'],
    ['VITE_EVAL_LOG_PROJECT', 'eval-log-project&param=other'],
    ['VITE_EVAL_WORKER_SERVICE', 'service/other'],
  ])('rejects a malformed %s (%s)', (key, value) => {
    expect(() => parseConfig({ ...env, [key]: value })).toThrow(key);
  });
});
