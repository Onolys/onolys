import { createRoot } from 'react-dom/client';
import { createFirebaseAuthService } from '@ds/auth/firebase';
import { redirectToCanonicalHost } from './canonicalHost';
import { getConfig } from './config';
import { ConfigError } from './ConfigError';
import { Root } from './Root';

// The shared design-system sign-in (`@ds`), pointed at eval's own Identity Platform project (onolys-eval). No /v1 email
// API and no sign-up here: accounts are created by the operator script eval/infra/scripts/create-test-user.py.
// A trailing-dot host is a different CORS origin: move to the canonical host before booting.
if (!redirectToCanonicalHost(window.location)) {
  const container = document.getElementById('root')!;
  try {
    const service = createFirebaseAuthService(getConfig().firebase, { emailApi: null });
    createRoot(container).render(<Root service={service} />);
  } catch (error) {
    // Invalid build settings: show the cause instead of a blank page.
    createRoot(container).render(<ConfigError error={error} />);
  }
}
