import { ApiErrorCode } from '../../../onolys/web/src/api/errorCodes';
import { Button } from '@ds';
import { useSignOut } from '@ds/auth';

/** Recovery for accounts the eval backend cannot authorize. */
export function NoAccess({ code, expired }: { code?: string; expired?: boolean }) {
  const { signOut, error } = useSignOut();
  return <div className="app-message" role="alert">
    <h2>{expired ? 'Session expired' : 'No access'}</h2>
    <p>{expired ? 'Sign out and sign in again to continue.' : code === ApiErrorCode.EMAIL_UNVERIFIED
      ? 'Verify your email in the Onolys app, then sign out and sign in again.'
      : code === ApiErrorCode.NO_ACCESS
        ? 'This account is not on the access list for this app. Ask the owner to add you.'
        : 'This account is not allowed to use this app, or its email is not verified.'}</p>
    {error && <p>{error}</p>}
    <Button type="button" onClick={() => void signOut()}>Sign out</Button>
  </div>;
}
