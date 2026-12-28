import { useEffect, useRef, useState } from 'react';
import { Package } from 'lucide-react';
import api from '../services/api';

function publicImage(src) {
  if (!src) return null;
  try {
    const base = new URL(api.defaults.baseURL, window.location.origin);
    const url = new URL(src, base.origin);
    return ['http:', 'https:'].includes(url.protocol) ? url.href : null;
  } catch {
    return null;
  }
}

// Protected previews require the application's normal authenticated transport.
export default function OrderImage({ src, alt, className }) {
  const node = useRef(null);
  const [blob, setBlob] = useState(null);
  const [failed, setFailed] = useState(false);
  const guarded = /^\/(?:orders\/images|customization\/previews|cart\/previews)\/\d+\/$/.test(src);

  useEffect(() => {
    setFailed(false);
    setBlob(null);
    if (!guarded) return;
    const controller = new AbortController();
    let url;
    const load = async () => {
      try {
        const result = await api.get(src, { responseType: 'blob', signal: controller.signal });
        if (controller.signal.aborted) return;
        if (!result.data.type.startsWith('image/')) throw new Error('Missing image');
        url = URL.createObjectURL(result.data);
        setBlob(url);
      } catch {
        if (!controller.signal.aborted) setFailed(true);
      }
    };
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        observer.disconnect();
        load();
      }
    }, { rootMargin: '100px' });
    observer.observe(node.current);
    return () => {
      controller.abort();
      observer.disconnect();
      if (url) URL.revokeObjectURL(url);
    };
  }, [src, guarded]);

  const image = guarded ? blob : publicImage(src);
  return (
    <span ref={node} className={'inline-flex items-center justify-center bg-neutral-100 overflow-hidden ' + className}>
      {image && !failed ? (
        <img src={image} alt={alt} loading="lazy" className="w-full h-full object-contain"
          onError={() => setFailed(true)} />
      ) : <Package className="w-6 h-6 text-rose-800" role="img" aria-label={'Preview unavailable for ' + alt} />}
    </span>
  );
}
