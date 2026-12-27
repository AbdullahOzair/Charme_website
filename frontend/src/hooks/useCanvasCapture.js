import { useCallback } from 'react';

// One capture per design per canvas. The WeakMap releases the last Blob with the viewer.
const previews = new WeakMap();

export default function useCanvasCapture(canvasRef) {
  const capturePreview = useCallback(async (key) => {
    const node = canvasRef.current;
    const source = node?.tagName === 'CANVAS' ? node : node?.querySelector('canvas');
    if (!source?.width || !source.height) return null;
    const saved = previews.get(source);
    if (saved?.key === key) return saved.blob;

    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 512;
    const context = canvas.getContext('2d');
    const scale = 512 / Math.max(source.width, source.height);
    const width = source.width * scale;
    const height = source.height * scale;
    context.fillStyle = '#fffef9';
    context.fillRect(0, 0, 512, 512);
    context.drawImage(source, (512 - width) / 2, (512 - height) / 2, width, height);
    const encode = (type, quality) => new Promise(resolve => canvas.toBlob(resolve, type, quality));
    let blob = await encode('image/webp', 0.86);
    if (blob?.size > 150 * 1024) blob = await encode('image/webp', 0.74);
    if (!blob) blob = await encode('image/png');
    if (blob) previews.set(source, { key, blob });
    return blob;
  }, [canvasRef]);

  return { capturePreview };
}
