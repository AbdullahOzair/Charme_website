// The page loads only this controller. Three and the shared scene load on demand.
document.addEventListener('click', async event => {
  const button = event.target.closest('[data-view-design]');
  if (!button) return;
  const section = button.closest('.ordered-item');
  const dialog = section.querySelector('dialog');
  const canvas = dialog.querySelector('.design-canvas');
  const status = dialog.querySelector('[role=status]');
  const fallback = dialog.querySelector('.design-fallback');
  const reset = dialog.querySelector('[data-reset]');
  let viewer;
  let stage = 'module-import';
  let closed = false;

  function failed(reason) {
    if (closed || !fallback.hidden) return;
    // Log only a fixed stage, never the snapshot, order ID or private media URL.
    console.error('[Order viewer] Initialization failed:', reason);
    viewer?.dispose();
    viewer = undefined;
    reset.disabled = true;
    canvas.hidden = true;
    fallback.hidden = false;
    status.textContent = '3D view unavailable. Use the preview and bead sequence below.';
  }

  dialog.addEventListener('close', () => {
    closed = true;
    viewer?.dispose();
    reset.onclick = null;
    button.focus();
  }, { once: true });
  dialog.querySelector('[data-close]').onclick = () => dialog.close();
  reset.disabled = true;
  canvas.hidden = false;
  fallback.hidden = true;
  status.textContent = 'Loading 3D design...';
  dialog.showModal();
  try {
    const { mount } = await import(dialog.dataset.viewer);
    if (closed || !dialog.open) return;
    stage = 'snapshot';
    const design = JSON.parse(section.querySelector('script[type="application/json"]').textContent);
    stage = 'mount';
    viewer = mount(canvas, design, failed);
    reset.onclick = () => viewer?.reset();
    reset.disabled = false;
    status.textContent = 'Drag to rotate. Scroll or pinch to zoom.';
  } catch {
    failed(stage);
  }
});
