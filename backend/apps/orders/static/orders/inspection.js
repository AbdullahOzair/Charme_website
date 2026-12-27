// The page loads only this controller. Three and the shared scene load on demand.
document.addEventListener('click', async event => {
  const button = event.target.closest('[data-view-design]');
  if (!button) return;
  const section = button.closest('.ordered-item');
  const dialog = section.querySelector('dialog');
  const canvas = dialog.querySelector('.design-canvas');
  const status = dialog.querySelector('[role=status]');
  const fallback = dialog.querySelector('.design-fallback');
  let dispose;
  let closed = false;

  function failed() {
    if (closed) return;
    dispose?.();
    dispose = undefined;
    canvas.hidden = true;
    fallback.hidden = false;
    status.textContent = '3D view unavailable. Use the preview and bead sequence below.';
  }

  dialog.addEventListener('close', () => {
    closed = true;
    dispose?.();
    button.focus();
  }, { once: true });
  dialog.querySelector('[data-close]').onclick = () => dialog.close();
  canvas.hidden = false;
  fallback.hidden = true;
  status.textContent = 'Loading 3D design...';
  dialog.showModal();
  try {
    const { mount } = await import(dialog.dataset.viewer);
    if (closed || !dialog.open) return;
    const design = JSON.parse(section.querySelector('script[type="application/json"]').textContent);
    dispose = mount(canvas, design, failed);
    status.textContent = 'Drag to rotate. Scroll or pinch to zoom.';
  } catch {
    failed();
  }
});
