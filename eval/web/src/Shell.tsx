import { Link, Outlet, useLocation } from 'react-router';
import { AccountMenu, AppHeader, Footer, NAV_LINK, SkipLink, ThemeToggle } from '@ds';
import { useAuth, useSignOut } from '@ds/auth';
import { ErrorBoundary } from './ErrorBoundary';

/** Eval page chrome: header, nav and account menu around the routed content. */
export function Shell() {
  const { phase, user } = useAuth();
  const { signOut, error } = useSignOut();
  const signedIn = phase === 'verified' || phase === 'unverified';
  const location = useLocation();
  /** Eval has one page, served at "/": links always go there, even from an unknown path (404). */
  const link = (history = false) => {
    const params = new URLSearchParams(location.search);
    params.delete('run'); params.delete('view');
    if (history) params.set('view', 'history');
    return { pathname: '/', search: params.size ? `?${params}` : '' };
  };
  const query = new URLSearchParams(location.search);
  const historySelected = query.get('view') === 'history' || query.has('run');
  return <div className="shell flex min-h-screen flex-col">
    <SkipLink />
    <AppHeader
      // signed in: page tabs sit at the true centre of the bar (brand left, account menu right)
      centerNavigation={phase === 'verified'}
      brand={<Link className="font-bold text-primary no-underline" to={link()}>Onolys<span className="ml-2 text-sm font-normal text-muted-foreground">Evaluation</span></Link>}
      navigation={phase === 'verified' ? <><Link className={NAV_LINK} to={link()} aria-current={!historySelected ? 'page' : undefined}>New Run</Link><Link className={NAV_LINK} to={link(true)} aria-current={historySelected ? 'page' : undefined}>History</Link></> : undefined}
      accountMenu={signedIn ? <AccountMenu email={user?.email ?? null} onSignOut={() => void signOut()} /> : undefined} />
    {error && <p role="alert">{error}</p>}
    {/* signed-out pages (login) use the standard page width; the signed-in app uses the wide-page width */}
    <main id="main" className={`eval-main mx-auto w-full flex-1 px-4 py-6 ${signedIn ? 'max-w-none lg:w-4/5' : 'max-w-5xl'}`}><ErrorBoundary resetKey={location.pathname + location.search}><Outlet /></ErrorBoundary></main>
    <Footer
      compact
      notices={<ul className="m-0 flex w-full list-none flex-wrap justify-center gap-x-2 p-0"><li>Internal evaluation app</li><li className="before:mr-2 before:content-['·']">Not official MITI coding</li></ul>}
      links={<span className="whitespace-nowrap text-footer-muted">© {new Date().getFullYear()} Onolys</span>}
      themeToggle={<ThemeToggle />} />
  </div>;
}
