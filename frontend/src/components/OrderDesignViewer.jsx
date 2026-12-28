import { useEffect, useRef, useState } from 'react';
import api, { orderService } from '../services/api';
import OrderImage from './OrderImage';

async function loadSnapshot(item, signal, urls) {
  const { data } = await orderService.getDesign(item, signal);
  const assets = new Map();
  async function load(path) {
    if (!new RegExp('^/orders/items/' + item + '/media/[0-9]+/$').test(path)) throw new Error('Invalid asset');
    const { data: blob } = await api.get(path, { responseType: 'blob', signal });
    if (signal.aborted) return;
    const extension = { 'model/gltf-binary': 'glb', 'model/gltf+json': 'gltf' }[blob.type];
    if (!extension && !blob.type.startsWith('image/')) throw new Error('Invalid media');
    const url = URL.createObjectURL(blob);
    urls.push(url);
    // The existing charm renderer identifies GLTF models by their file extension.
    return extension ? url + '#.' + extension : url;
  }

  const parts = [...data.selectedBeads, ...data.selectedCharms, data.selectedChain].filter(Boolean);
  for (const part of parts) {
    for (const field of ['texture', 'model_file', 'image', 'thumbnail']) {
      const path = part[field];
      if (path && !assets.has(path)) assets.set(path, load(path));
    }
  }
  await Promise.all(assets.values());
  for (const part of parts) {
    for (const field of ['texture', 'model_file', 'image', 'thumbnail']) {
      if (part[field]) part[field] = await assets.get(part[field]);
    }
  }
  return data;
}

export default function OrderDesignViewer({ item, close }) {
  const panel = useRef(null);
  const [scene, setScene] = useState(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const dialog = panel.current;
    dialog.showModal();
    const controller = new AbortController();
    const urls = [];
    Promise.all([import('./viewer/JewelryViewer'), loadSnapshot(item.id, controller.signal, urls)])
      .then(([module, snapshot]) => {
        if (!controller.signal.aborted) setScene({ Viewer: module.default, snapshot });
      })
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
        controller.abort();
      });
    return () => {
      controller.abort();
      dialog.close();
      urls.forEach(url => URL.revokeObjectURL(url));
    };
  }, [item.id]);

  return (
    <dialog ref={panel} className="order-viewer" onCancel={close} aria-labelledby="viewer-heading">
      <div>
        <h3 id="viewer-heading">{item.product_name}</h3>
        <button type="button" className="order-text-link" onClick={close}>Close</button>
      </div>
      {failed ? (
        <>
          <p role="alert">The 3D view is unavailable. You can still see the saved preview and customization details.</p>
          <OrderImage src={item.product_image} alt={item.product_name} className="order-large-image" />
        </>
      ) : scene ? (
        <>
          <div className="order-scene">
            <scene.Viewer snapshot={scene.snapshot} onFailure={() => setFailed(true)} />
          </div>
          <p>Drag to rotate. Scroll or pinch to zoom.</p>
        </>
      ) : <p role="status">Loading your design...</p>}
    </dialog>
  );
}
