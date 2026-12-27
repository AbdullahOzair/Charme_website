import { createRef } from 'react';
import { createRoot } from 'react-dom/client';
import JewelryViewer from './JewelryViewer';

export function mount(element, snapshot, failed) {
  const root = createRoot(element);
  const controls = createRef();
  const onFailure = (reason = 'scene') => queueMicrotask(() => failed(reason));
  const contextLost = () => onFailure('webgl-context-lost');
  element.addEventListener('webglcontextlost', contextLost, true);
  root.render(<JewelryViewer snapshot={snapshot} onFailure={onFailure} inspectionControls={controls} />);
  return {
    reset: () => controls.current?.reset(),
    dispose: () => {
      element.removeEventListener('webglcontextlost', contextLost, true);
      root.unmount();
    },
  };
}
