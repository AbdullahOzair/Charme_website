import { useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import toast from 'react-hot-toast';
import useAuthStore from '../../stores/authStore';
import PasswordInput from '../common/PasswordInput';
import GoogleButton from './GoogleButton';
import './auth.css';

function destination(from) {
  const path = from?.pathname;
  if (typeof path !== 'string' || !/^\/(?!\/)[a-zA-Z0-9/_-]*$/.test(path) ||
      ['/login', '/register', '/forgot-password'].includes(path)) return '/';
  return { pathname: path, search: typeof from.search === 'string' && from.search.startsWith('?') ? from.search : '' };
}

export default function AuthPage({ registering = false }) {
  const { login, register, google, isLoading } = useAuthStore();
  const navigate = useNavigate();
  const { state } = useLocation();
  const [error, setError] = useState('');
  const [linking, setLinking] = useState(false);
  const [password, setPassword] = useState('');

  async function complete(result) {
    if (!result.success) {
      setError(result.error);
      if (result.linkRequired) setLinking(true);
      return;
    }
    toast.success("You're in, lovely! ♡");
    navigate(destination(state?.from), {
      replace: true, state: { resumeDesign: state?.from?.resumeDesign === true },
    });
  }

  async function submit(event) {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget));
    if (registering && data.password !== data.password_confirm) {
      setError('Passwords do not match.');
      return;
    }
    setError('');
    await complete(await (registering ? register(data) : login(data)));
  }

  async function signInWithGoogle(credential) {
    if (isLoading || (linking && !password)) return;
    setError('');
    const data = linking ? { credential, password } : { credential };
    setPassword('');
    await complete(await google(data));
  }

  const heading = registering ? "Let's make something lovely." : 'Hello, lovely! ♡';
  return (
    <div className="auth-page">
      <section className="auth-card" aria-labelledby="auth-title">
        <div className="auth-art" aria-hidden="true">
          <img src="/charm-bracelet.svg" alt="" width="420" height="420" />
          <span>Made with love, just like your jewelry.</span>
        </div>
        <div className="auth-panel">
          <h2 id="auth-title">{heading}</h2>
          <p className="auth-intro">{registering ? 'Create an account to begin your charm journey.' :
            'Your little world of charms awaits.'}</p>
          {error && <p role="alert" className="auth-error">{error}</p>}
          {linking && (
            <div className="auth-linking">
              <label htmlFor="link-password">Current FlairCharmz password</label>
              <PasswordInput id="link-password" autoComplete="current-password" value={password}
                onChange={event => setPassword(event.target.value)} disabled={isLoading} />
              <p>Enter your password, then choose the same Google account to connect it.</p>
              <button type="button" onClick={() => { setLinking(false); setPassword(''); setError(''); }}>
                Cancel linking
              </button>
            </div>
          )}
          <GoogleButton disabled={isLoading || (linking && !password)} onCredential={signInWithGoogle}
            onError={setError} />
          {isLoading && <p className="auth-hint" role="status">Just a little moment...</p>}
          <form onSubmit={submit} aria-busy={isLoading}>
            <fieldset disabled={isLoading}>
              {registering && (
                <div className="auth-names">
                  <label>First name<input className="input" name="first_name" autoComplete="given-name" required maxLength={150} /></label>
                  <label>Last name<input className="input" name="last_name" autoComplete="family-name" required maxLength={150} /></label>
                </div>
              )}
              <label>Email address<input className="input" type="email" name="email" autoComplete="email" maxLength={254} required /></label>
              {registering && <label>Phone (optional)<input className="input" type="tel" name="phone" autoComplete="tel" maxLength={20} /></label>}
              <div>
                <label htmlFor="password">Password</label>
                <PasswordInput id="password" name="password" required minLength={registering ? 8 : undefined}
                  autoComplete={registering ? 'new-password' : 'current-password'} />
              </div>
              {registering ? (
                <div>
                  <label htmlFor="confirmation">Confirm password</label>
                  <PasswordInput id="confirmation" name="password_confirm" required minLength={8} autoComplete="new-password" />
                </div>
              ) : <Link className="auth-forgot" to="/forgot-password" state={state}>Forgot password?</Link>}
              <button type="submit" className="btn-primary w-full">
                {registering ? 'Create account' : 'Sign in'}
              </button>
            </fieldset>
          </form>
          <p className="auth-switch">
            {registering ? 'Already have an account? ' : 'New to FlairCharmz? '}
            <Link to={registering ? '/login' : '/register'} state={state}>
              {registering ? 'Sign in' : 'Create account'}
            </Link>
          </p>
        </div>
      </section>
    </div>
  );
}
