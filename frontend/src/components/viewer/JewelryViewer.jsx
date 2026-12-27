// frontend/src/components/viewer/JewelryViewer.jsx
// Required packages (already installed):
//   @react-three/fiber  @react-three/drei  three
import { useRef, Suspense, Component, useEffect } from 'react';
import { Canvas } from '@react-three/fiber';
import { useThree } from '@react-three/fiber';
import {
  useGLTF,
  PerspectiveCamera,
  OrbitControls,
  Environment,
  AdaptiveDpr,
  AdaptiveEvents,
  Html,
} from '@react-three/drei';
import { ACESFilmicToneMapping } from 'three';
import useConfiguratorStore from '../../stores/configuratorStore';
import useGLTFPreload from '../../hooks/useGLTFPreload';
import BraceletScene from './BraceletScene';
import HandTryOnScene from './HandTryOnScene';
import ViewerControls from './ViewerControls';
import TryOnToggle from './TryOnToggle';

// ── TryOnToggle inside the Html layer (same DOM stack as ViewerControls) ──
// Placing it in <Html fullscreen> guarantees it's in the same overlay layer
// as the other controls and isn't blocked by the canvas or drei's portal.
// Positioned bottom-LEFT so it doesn't collide with ViewerControls (bottom-right).
const TryOnHtml = () => (
  <Html fullscreen>
    <TryOnToggle />
  </Html>
);

// ── Force a WebGL frame when the view mode switches ────────────────────────
// frameloop="demand" skips rendering unless explicitly invalidated.
// Mounting new scene content doesn't always auto-trigger a frame, so we do it here.
const ViewInvalidator = ({ isHandView, viewerBackground }) => {
  const { invalidate } = useThree();
  useEffect(() => { invalidate(); }, [isHandView, viewerBackground, invalidate]);
  return null;
};

// ── Bracelet scene content ──────────────────────────────────────────────────
const BraceletSceneContent = ({ controlsRef, snapshot, onFailure }) => {
  // Freeze the camera while a charm is being dragged around the bracelet.
  const draggingCharmId = useConfiguratorStore((s) => snapshot ? null : s.draggingCharmId);
  return (
  <>
    <PerspectiveCamera key="bracelet-cam" makeDefault fov={42} position={[0, 2.5, 8]} />

    <OrbitControls
      ref={controlsRef}
      enablePan={false}
      enabled={!draggingCharmId}
      enableDamping={!snapshot}
      minDistance={3}
      maxDistance={15}
      autoRotate={false}
      makeDefault
    />

    <ambientLight intensity={0.25} />
    <directionalLight
      position={[8, 10, 6]}
      intensity={1.6}
      color="#fff5e8"
      castShadow
      shadow-mapSize-width={2048}
      shadow-mapSize-height={2048}
      shadow-camera-near={0.1}
      shadow-camera-far={50}
      shadow-bias={-0.0005}
    />
    <directionalLight position={[-6, 4, -5]} intensity={0.5} color="#c8d8ff" castShadow={false} />
    <pointLight position={[0, 7, 0]}   intensity={1.2} color="#ffffff" decay={2} />
    <pointLight position={[0, -3, 5]}  intensity={0.35} color="#ffe8d0" decay={2} />

    <BraceletScene snapshot={snapshot} onFailure={onFailure} />

    {/* Environment loads an HDR from a CDN. If that fetch fails it must NOT
        blank the whole canvas — the boundary drops the env map and the scene
        keeps rendering with the lights above. */}
    <EnvBoundary>
      <Suspense fallback={null}>
        <Environment preset="studio" background={false} />
      </Suspense>
    </EnvBoundary>

    {!snapshot && <ViewerControls controlsRef={controlsRef} />}
  </>
  );
};

// ── Hand try-on scene content ───────────────────────────────────────────────
const HandSceneContent = ({ controlsRef }) => (
  <>
    {/* key forces PerspectiveCamera to reset to new position on mode switch */}
    <PerspectiveCamera key="hand-cam" makeDefault fov={50} position={[0, 0.2, 0.6]} />

    <OrbitControls
      ref={controlsRef}
      enablePan={false}
      minDistance={0.3}
      maxDistance={1.2}
      minPolarAngle={Math.PI / 4}
      maxPolarAngle={Math.PI * 0.75}
      autoRotate={false}
      makeDefault
    />

    <HandTryOnScene />
  </>
);

// ── Shared Canvas content wrapper ───────────────────────────────────────────
const SceneContent = ({ controlsRef, isHandView }) => {
  const viewerBackground = useConfiguratorStore((s) => s.viewerBackground);
  return (
  <>
    <color attach="background" args={[isHandView ? '#f0ede8' : viewerBackground]} />

    <ViewInvalidator isHandView={isHandView} viewerBackground={viewerBackground} />

    {isHandView
      ? <HandSceneContent  controlsRef={controlsRef} />
      : <BraceletSceneContent controlsRef={controlsRef} />
    }

    {/* Always-visible toggle — inside Html so it's in the same DOM layer as controls */}
    <TryOnHtml />

    <AdaptiveDpr pixelated />
    <AdaptiveEvents />
  </>
  );
};

// ── Environment error boundary ──────────────────────────────────────────────
// Renders nothing if the HDR fails to load, so a CDN hiccup never blanks the
// canvas (the scene still has ambient/directional/point lights).
class EnvBoundary extends Component {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch(err) { console.warn('Environment map failed to load:', err?.message ?? err); }
  render() { return this.state.failed ? null : this.props.children; }
}

// ── Canvas error boundary ───────────────────────────────────────────────────
class CanvasErrorBoundary extends Component {
  state = { hasError: false };
  static getDerivedStateFromError() { return { hasError: true }; }
  componentDidCatch(err, info) {
    if (this.props.onFailure) {
      this.props.onFailure(err?.message?.includes('WebGL') ? 'webgl-unavailable' : 'scene');
    } else console.error('3D viewer crashed:', err, info?.componentStack ?? '');
  }
  render() {
    if (this.state.hasError) {
      if (this.props.onFailure) return null;
      return (
        <div className="w-full h-full flex items-center justify-center bg-[#0d0d1a]">
          <div className="text-center text-gray-400 text-sm space-y-3">
            <p>3D viewer unavailable</p>
            <button
              onClick={() => this.setState({ hasError: false })}
              className="text-xs underline hover:text-white transition-colors"
            >
              Retry
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

// ── JewelryViewer ───────────────────────────────────────────────────────────
// Private order model URLs are exclusive to the admin viewer. Keep the shared
// storefront cache intact and release each distinct order model once on unmount.
function OrderModelLease({ url }) {
  const model = useGLTF(url);
  useEffect(() => () => {
    const resources = new Set();
    model.scene.traverse(node => {
      if (node.geometry) resources.add(node.geometry);
      for (const material of [node.material].flat().filter(Boolean)) {
        resources.add(material);
        for (const value of Object.values(material)) {
          if (value?.isTexture) resources.add(value);
        }
      }
    });
    useGLTF.clear(url);
    resources.forEach(resource => resource.dispose());
  }, [model, url]);
  return null;
}

const JewelryViewer = ({ snapshot, onFailure, inspectionControls }) => {
  const customerControls = useRef();
  const controlsRef = inspectionControls ?? customerControls;

  const isHandViewActive = useConfiguratorStore((s) => !snapshot && s.isHandViewActive);
  const selectedBeads    = useConfiguratorStore((s) => snapshot ? snapshot.selectedBeads : s.selectedBeads);
  const selectedChain    = useConfiguratorStore((s) => snapshot ? snapshot.selectedChain : s.selectedChain);
  const selectedCharms   = useConfiguratorStore((s) => snapshot ? snapshot.selectedCharms : s.selectedCharms);

  const modelUrls = [
    ...selectedBeads.map((b) => b.model_file).filter(Boolean),
    selectedChain?.model_file ?? null,
    ...selectedCharms.map((c) => c.model_file).filter(Boolean),
  ].filter(Boolean);

  useGLTFPreload(snapshot ? [] : modelUrls);

  return (
    <CanvasErrorBoundary onFailure={onFailure}>
      <Canvas
        shadows
        className="w-full h-full"
        frameloop="demand"
        gl={{
          antialias: true,
          alpha: false,
          preserveDrawingBuffer: !snapshot,
          powerPreference: 'high-performance',
          toneMapping: ACESFilmicToneMapping,
          toneMappingExposure: 1.0,
        }}
        dpr={snapshot ? [1, 1.5] : [1, 2]}
        performance={{ min: 0.5 }}
      >
        {snapshot ? (
          <>
            <color attach="background" args={['#f0ede8']} />
            <BraceletSceneContent controlsRef={controlsRef} snapshot={snapshot} onFailure={onFailure} />
            {[...new Set(modelUrls)].map(url => (
              <Suspense key={url} fallback={null}><OrderModelLease url={url} /></Suspense>
            ))}
          </>
        ) : <SceneContent controlsRef={controlsRef} isHandView={isHandViewActive} />}
      </Canvas>
    </CanvasErrorBoundary>
  );
};

export default JewelryViewer;
