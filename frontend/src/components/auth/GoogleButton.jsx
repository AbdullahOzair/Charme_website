import { useEffect, useRef, useState } from 'react';
import { authService } from '../../services/api';

const clientId = import.meta.env.VITE_GOOGLE_CLIENT_ID?.trim();
let loader;

function loadGoogle() {
  if (window.google?.accounts?.id) return Promise.resolve(window.google.accounts.id);
  if (!loader) {
    loader = new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = 'https://accounts.google.com/gsi/client';
      script.async = true;
      const timeout = setTimeout(() => {
        script.remove();
        reject(new Error('Timeout'));
      }, 15000);
      script.onload = () => {
        clearTimeout(timeout);
        if (window.google?.accounts?.id) resolve(window.google.accounts.id);
        else reject(new Error("Unavailable"));
      };
      script.onerror = () => { clearTimeout(timeout); reject(new Error('Unavailable')); };
      document.head.appendChild(script);
    }).catch(err => {
      loader = undefined;
      throw err;
    });
  }
  return loader;
}

export default function GoogleButton({ onCredential, disabled, onError }) {
  const node = useRef(null);
  const callback = useRef(onCredential);
  const fail = useRef(onError);
  const [retry, setRetry] = useState(0);
  const [state, setState] = useState('loading');
  const [hint, setHint] = useState(false);
  callback.current = onCredential;
  fail.current = onError;

  useEffect(() => {
    if (!clientId) return;
    const controller = new AbortController();
    const element = node.current;
    let observer;
    let width;
    let hintTimer;
    let expiryTimer;
    setHint(false);
    setState('loading');
    Promise.all([loadGoogle(), authService.googleNonce(controller.signal)]).then(([google, response]) => {
      if (controller.signal.aborted) return;
      google.initialize({
        client_id: clientId, nonce: response.data.nonce, ux_mode: 'popup',
        use_fedcm_for_button: true, auto_select: false,
        callback: async ({ credential }) => {
          if (controller.signal.aborted) return;
          clearTimeout(hintTimer);
          clearTimeout(expiryTimer);
          setHint(false);
          if (credential) await callback.current(credential);
          else fail.current("We couldn't sign you in. Please try again.");
          if (!controller.signal.aborted) setRetry(n => n + 1);
        },
      });
      const render = () => {
        const next = Math.min(400, Math.floor(element.clientWidth));
        if (!next || next === width) return;
        width = next;
        element.replaceChildren();
        google.renderButton(element, {
          type: 'standard', theme: 'outline', size: 'large', text: 'continue_with',
          shape: 'pill', width,
          click_listener: () => {
            clearTimeout(hintTimer);
            setHint(false);
            hintTimer = setTimeout(() => setHint(true), 4000);
          },
        });
      };
      observer = new ResizeObserver(render);
      observer.observe(element);
      render();
      setState('ready');
      expiryTimer = setTimeout(() => setRetry(n => n + 1), 9 * 60 * 1000);
    }).catch(() => {
      if (!controller.signal.aborted) setState('failed');
    });
    return () => {
      controller.abort();
      clearTimeout(hintTimer);
      clearTimeout(expiryTimer);
      observer?.disconnect();
      element.replaceChildren();
    };
  }, [retry]);

  if (!clientId) return null;
  return (
    <>
      <div className="google-slot" inert={disabled ? '' : undefined}>
        <div ref={node} hidden={state !== 'ready'} />
        {state === 'loading' && <p role="status">Preparing Google sign-in...</p>}
        {state === 'failed' && <button type="button" onClick={() => setRetry(n => n + 1)}>
          Google sign-in unavailable. Try again
        </button>}
      </div>
      {hint && <p className="auth-hint" role="status">
        If Google sign-in stopped, you can try again or use your email and password.
      </p>}
      <div className="auth-divider">or</div>
    </>
  );
}
