import { createRoot } from 'react-dom/client';
import JewelryViewer from './JewelryViewer';

export function mount(element, snapshot, failed) {
  const root = createRoot(element);
  const onFailure = () => queueMicrotask(failed);
  element.addEventListener('webglcontextlost', onFailure, true);
  root.render(<JewelryViewer snapshot={snapshot} onFailure={onFailure} />);
  return () => {
    element.removeEventListener('webglcontextlost', onFailure, true);
    root.unmount();
  };
}
