import React, { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { PLYLoader } from 'three/examples/jsm/loaders/PLYLoader.js';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import * as GaussianSplats3D from '@mkkellogg/gaussian-splats-3d';
import {
  Eye,
  ShieldAlert,
  Ruler,
  Bug,
  Globe,
  Compass,
  Trash2,
  AlertTriangle,
  FileBarChart2
} from 'lucide-react';

export default function HawkViewer({ projectId }) {
  const mountRef = useRef(null);
  const [isLocked, setIsLocked] = useState(false);
  const [coords, setCoords] = useState({ x: 0, y: 2.0, z: 10.0 });
  const [collisionAlert, setCollisionAlert] = useState(false);
  const [viewMode, setViewMode] = useState('orbit'); // 'orbit' or 'fps'
  // MODE A = 'point_cloud', MODE B = 'textured_mesh', MODE C = 'gaussian_splatting'
  const [visualMode, setVisualMode] = useState('textured_mesh');
  const [debugMode, setDebugMode] = useState(false);
  const [showReport, setShowReport] = useState(false);
  const [measureMode, setMeasureMode] = useState(false);
  const [measurements, setMeasurements] = useState([]);
  const [assetsInfo, setAssetsInfo] = useState(null);
  const [loadError, setLoadError] = useState(null);

  const sceneRef = useRef(null);
  const cameraRef = useRef(null);
  const rendererRef = useRef(null);
  const orbitControlsRef = useRef(null);
  const keysRef = useRef({ w: false, a: false, s: false, d: false, shift: false });
  const yawPitchRef = useRef({ yaw: 0, pitch: 0 });

  const meshGroupRef = useRef(null);
  const pointCloudGroupRef = useRef(null);
  const splatGroupRef = useRef(null);
  const collidersRef = useRef([]);
  const camerasGroupRef = useRef(null);
  const measurementGroupRef = useRef(null);
  const measurePointsRef = useRef([]);

  const activeId = projectId || 'real-monument-scan';

  useEffect(() => {
    if (!mountRef.current) return;
    const container = mountRef.current;
    const width = container.clientWidth;
    const height = container.clientHeight;

    setLoadError(null);

    // 1. Scene & Camera Setup
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0x101520);
    sceneRef.current = scene;

    const camera = new THREE.PerspectiveCamera(55, width / height, 0.05, 500);
    camera.position.set(0, 3, 12);
    cameraRef.current = camera;

    const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
    renderer.setSize(width, height);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.15;
    container.innerHTML = '';
    container.appendChild(renderer.domElement);
    rendererRef.current = renderer;

    // 2. OrbitControls
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.06;
    controls.minDistance = 0.5;
    controls.maxDistance = 120;
    orbitControlsRef.current = controls;

    // 3. Realistic Lighting
    const hemiLight = new THREE.HemisphereLight(0xffffff, 0x3a4559, 1.15);
    scene.add(hemiLight);

    const keyLight = new THREE.DirectionalLight(0xfff8ed, 1.5);
    keyLight.position.set(15, 25, 20);
    keyLight.castShadow = true;
    scene.add(keyLight);

    const fillLight = new THREE.DirectionalLight(0xb8d0ff, 0.8);
    fillLight.position.set(-15, 10, -15);
    scene.add(fillLight);

    // Reference Grid (shown in Debug Mode or when no mesh loaded)
    const grid = new THREE.GridHelper(40, 40, 0x00f0ff, 0x1f2937);
    grid.position.y = 0;
    scene.add(grid);

    // Groups for MODE A, MODE B, MODE C + Debug Cameras
    const meshGroup = new THREE.Group();
    const pointCloudGroup = new THREE.Group();
    const splatGroup = new THREE.Group();
    const camerasGroup = new THREE.Group();
    const measurementGroup = new THREE.Group();

    meshGroupRef.current = meshGroup;
    pointCloudGroupRef.current = pointCloudGroup;
    splatGroupRef.current = splatGroup;
    camerasGroupRef.current = camerasGroup;
    measurementGroupRef.current = measurementGroup;

    camerasGroup.visible = debugMode;
    scene.add(meshGroup);
    scene.add(pointCloudGroup);
    scene.add(splatGroup);
    scene.add(camerasGroup);
    scene.add(measurementGroup);

    const frameCameraToBox = (box) => {
      if (box.isEmpty()) return;
      const center = box.getCenter(new THREE.Vector3());
      const size = box.getSize(new THREE.Vector3());
      const maxDim = Math.max(size.x, size.y, size.z, 1.0);
      const dist = maxDim * 1.35;
      camera.position.set(center.x + dist * 0.25, center.y + dist * 0.2, center.z + dist);
      controls.target.copy(center);
      controls.update();
    };

    // 4. Fetch actual reconstruction assets & diagnostics from backend
    fetch(`http://localhost:8000/api/reconstruct/${activeId}/assets`)
      .then((res) => {
        if (!res.ok) throw new Error(`Failed to fetch assets for ${activeId}`);
        return res.json();
      })
      .then((data) => {
        setAssetsInfo(data);

        if (data.report && data.report.reconstruction_status === 'Failed') {
          setLoadError(data.report.error || 'Reconstruction failed. No valid 3D model was generated.');
          return;
        }

        if (!data.has_glb && !data.has_dense_ply && !data.has_sparse_ply) {
          setLoadError('No reconstruction artifacts found yet. Run the reconstruction pipeline first.');
          return;
        }

        // MODE B: Load Textured GLB Mesh preserving its multi-view PBR textures!
        let glbCenterOffset = new THREE.Vector3(0, 0, 0);
        if (data.glb_url) {
          const gltfLoader = new GLTFLoader();
          gltfLoader.load(
            `http://localhost:8000${data.glb_url}`,
            (gltf) => {
              const model = gltf.scene;
              model.traverse((child) => {
                if (child.isMesh) {
                  if (child.material) {
                    child.material.side = THREE.DoubleSide;
                  }
                  child.castShadow = true;
                  child.receiveShadow = true;
                }
              });
              meshGroup.add(model);
              const box = new THREE.Box3().setFromObject(model);
              frameCameraToBox(box);
              collidersRef.current = [box];
            },
            undefined,
            (err) => console.error('GLB load error:', err)
          );
        }

        // MODE A: Load Dense (or Sparse) Point Cloud aligned to the same Y-up frame
        const plyUrl = data.dense_ply_url || data.sparse_ply_url;
        if (plyUrl) {
          const plyLoader = new PLYLoader();
          plyLoader.load(
            `http://localhost:8000${plyUrl}`,
            (geometry) => {
              // Convert COLMAP (+Y down, +Z forward) to Three.js (+Y up, -Z forward)
              geometry.rotateX(Math.PI);
              geometry.computeBoundingBox();
              const b = geometry.boundingBox;
              if (b) {
                const center = b.getCenter(new THREE.Vector3());
                geometry.translate(-center.x, -b.min.y, -center.z);
              }
              const mat = new THREE.PointsMaterial({
                size: data.dense_ply_url ? 0.03 : 0.06,
                vertexColors: geometry.hasAttribute('color'),
                color: geometry.hasAttribute('color') ? 0xffffff : 0x00f0ff,
                sizeAttenuation: true
              });
              const points = new THREE.Points(geometry, mat);
              pointCloudGroup.add(points);
              if (!data.glb_url) {
                frameCameraToBox(new THREE.Box3().setFromObject(points));
              }
            },
            undefined,
            (err) => console.error('PLY load error:', err)
          );
        }

        // MODE C: Load real Nerfstudio/GSplat Gaussian Splatting scene via GaussianSplats3D DropInViewer
        if (data.has_splat && data.splat_url) {
          try {
            const splatViewer = new GaussianSplats3D.DropInViewer({
              gpuAcceleratedSort: false,
              sharedMemoryForWorkers: false
            });
            splatViewer.addSplatScene(`http://localhost:8000${data.splat_url}`, {
              splatAlphaRemovalThreshold: 5,
              showLoadingUI: false,
              rotation: [1, 0, 0, 0] // 180 deg around X: COLMAP Y-down -> Three.js Y-up
            });
            splatGroup.add(splatViewer);
          } catch (splatErr) {
            console.error('GaussianSplats3D load error:', splatErr);
          }
        }

        if (data.has_glb) setVisualMode('textured_mesh');
        else setVisualMode('point_cloud');
      })
      .catch((err) => {
        setLoadError(err.message);
      });

    // 5. Load registered COLMAP camera poses (only visible in Debug Mode)
    fetch(`http://localhost:8000/api/export/${activeId}/download/poses`)
      .then((res) => (res.ok ? res.json() : []))
      .then((poses) => {
        poses.forEach((p) => {
          const cone = new THREE.Mesh(
            new THREE.ConeGeometry(0.15, 0.3, 4),
            new THREE.MeshBasicMaterial({ color: 0x00f0ff, wireframe: true })
          );
          cone.position.set(p.position[0], -p.position[1], -p.position[2]);
          cone.lookAt(p.look_at[0], -p.look_at[1], -p.look_at[2]);
          camerasGroup.add(cone);
        });
      })
      .catch(() => {});

    // 6. FPS Input handlers
    const onMouseMove = (e) => {
      if (viewMode === 'fps' && isLocked) {
        const sensitivity = 0.0022;
        yawPitchRef.current.yaw -= e.movementX * sensitivity;
        yawPitchRef.current.pitch -= e.movementY * sensitivity;
        yawPitchRef.current.pitch = Math.max(-Math.PI / 2.2, Math.min(Math.PI / 2.2, yawPitchRef.current.pitch));
      }
    };

    const onKeyDown = (e) => {
      const k = e.key.toLowerCase();
      if (k === 'w') keysRef.current.w = true;
      if (k === 's') keysRef.current.s = true;
      if (k === 'a') keysRef.current.a = true;
      if (k === 'd') keysRef.current.d = true;
      if (k === 'shift') keysRef.current.shift = true;
    };

    const onKeyUp = (e) => {
      const k = e.key.toLowerCase();
      if (k === 'w') keysRef.current.w = false;
      if (k === 's') keysRef.current.s = false;
      if (k === 'a') keysRef.current.a = false;
      if (k === 'd') keysRef.current.d = false;
      if (k === 'shift') keysRef.current.shift = false;
    };

    window.addEventListener('mousemove', onMouseMove);
    window.addEventListener('keydown', onKeyDown);
    window.addEventListener('keyup', onKeyUp);

    let animationFrameId;
    let lastTime = performance.now();

    const animate = () => {
      animationFrameId = requestAnimationFrame(animate);
      const now = performance.now();
      const delta = Math.min((now - lastTime) / 1000, 0.1);
      lastTime = now;

      if (viewMode === 'orbit') {
        controls.enabled = true;
        controls.update();
      } else {
        controls.enabled = false;
        const euler = new THREE.Euler(0, 0, 0, 'YXZ');
        euler.x = yawPitchRef.current.pitch;
        euler.y = yawPitchRef.current.yaw;
        camera.quaternion.setFromEuler(euler);

        const speed = keysRef.current.shift ? 5.0 : 2.5;
        const moveDist = speed * delta;
        const forward = new THREE.Vector3(0, 0, -1).applyAxisAngle(new THREE.Vector3(0, 1, 0), yawPitchRef.current.yaw);
        const right = new THREE.Vector3(1, 0, 0).applyAxisAngle(new THREE.Vector3(0, 1, 0), yawPitchRef.current.yaw);

        const intentDelta = new THREE.Vector3();
        if (keysRef.current.w) intentDelta.add(forward.clone().multiplyScalar(moveDist));
        if (keysRef.current.s) intentDelta.add(forward.clone().multiplyScalar(-moveDist));
        if (keysRef.current.d) intentDelta.add(right.clone().multiplyScalar(moveDist));
        if (keysRef.current.a) intentDelta.add(right.clone().multiplyScalar(-moveDist));

        if (intentDelta.lengthSq() > 0) {
          const nextPos = camera.position.clone().add(intentDelta);
          const playerRadius = 0.35;
          let blocked = false;

          for (const box of collidersRef.current) {
            const expanded = box.clone().expandByScalar(playerRadius);
            if (nextPos.y >= box.min.y && nextPos.y <= box.max.y && expanded.containsPoint(nextPos)) {
              blocked = true;
              break;
            }
          }

          if (!blocked) {
            camera.position.copy(nextPos);
            setCollisionAlert(false);
          } else {
            setCollisionAlert(true);
          }
        } else {
          setCollisionAlert(false);
        }
      }

      setCoords({
        x: camera.position.x.toFixed(2),
        y: camera.position.y.toFixed(2),
        z: camera.position.z.toFixed(2)
      });

      renderer.render(scene, camera);
    };

    animate();

    const onResize = () => {
      const w = container.clientWidth;
      const h = container.clientHeight;
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    };
    window.addEventListener('resize', onResize);

    return () => {
      cancelAnimationFrame(animationFrameId);
      window.removeEventListener('resize', onResize);
      window.removeEventListener('mousemove', onMouseMove);
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('keyup', onKeyUp);
      controls.dispose();
      renderer.dispose();
    };
  }, [activeId, viewMode]);

  // Switch between MODE A (Point Cloud), MODE B (Textured Mesh), MODE C (Gaussian Splatting) + Debug wireframe
  useEffect(() => {
    if (pointCloudGroupRef.current) {
      pointCloudGroupRef.current.visible = visualMode === 'point_cloud';
    }
    if (meshGroupRef.current) {
      meshGroupRef.current.visible = visualMode === 'textured_mesh';
      meshGroupRef.current.traverse((child) => {
        if (child.isMesh && child.material) {
          child.material.wireframe = debugMode;
        }
      });
    }
    if (splatGroupRef.current) {
      splatGroupRef.current.visible = visualMode === 'gaussian_splatting';
    }
  }, [visualMode, debugMode]);

  useEffect(() => {
    if (camerasGroupRef.current) {
      camerasGroupRef.current.visible = debugMode;
    }
  }, [debugMode]);

  const handleCanvasClick = (e) => {
    if (measureMode) {
      const rect = mountRef.current.getBoundingClientRect();
      const mouse = new THREE.Vector2(
        ((e.clientX - rect.left) / rect.width) * 2 - 1,
        -((e.clientY - rect.top) / rect.height) * 2 + 1
      );
      const raycaster = new THREE.Raycaster();
      raycaster.setFromCamera(mouse, cameraRef.current);

      let hitPoint = null;
      if (meshGroupRef.current && meshGroupRef.current.visible) {
        const hits = raycaster.intersectObjects(meshGroupRef.current.children, true);
        if (hits.length > 0) hitPoint = hits[0].point.clone();
      }
      if (!hitPoint) {
        const plane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
        const intersection = new THREE.Vector3();
        if (raycaster.ray.intersectPlane(plane, intersection)) hitPoint = intersection;
      }

      if (hitPoint) {
        const newPoints = [...measurePointsRef.current, hitPoint];
        measurePointsRef.current = newPoints;

        const sphere = new THREE.Mesh(
          new THREE.SphereGeometry(0.08, 16, 16),
          new THREE.MeshBasicMaterial({ color: newPoints.length === 1 ? 0x10b981 : 0xf59e0b })
        );
        sphere.position.copy(hitPoint);
        measurementGroupRef.current.add(sphere);

        if (newPoints.length === 2) {
          const lineGeom = new THREE.BufferGeometry().setFromPoints(newPoints);
          const lineMat = new THREE.LineDashedMaterial({ color: 0x00f0ff, dashSize: 0.15, gapSize: 0.08 });
          const line = new THREE.Line(lineGeom, lineMat);
          line.computeLineDistances();
          measurementGroupRef.current.add(line);

          const dist = newPoints[0].distanceTo(newPoints[1]);
          setMeasurements((prev) => [...prev, { id: Date.now(), dist: dist.toFixed(2) }]);
          measurePointsRef.current = [];
        }
      }
      return;
    }

    if (viewMode === 'fps' && mountRef.current) {
      mountRef.current.requestPointerLock();
      setIsLocked(true);
    }
  };

  const clearMeasurements = () => {
    if (measurementGroupRef.current) {
      while (measurementGroupRef.current.children.length > 0) {
        measurementGroupRef.current.remove(measurementGroupRef.current.children[0]);
      }
    }
    measurePointsRef.current = [];
    setMeasurements([]);
  };

  useEffect(() => {
    const handleLockChange = () => {
      setIsLocked(document.pointerLockElement === mountRef.current);
    };
    document.addEventListener('pointerlockchange', handleLockChange);
    return () => document.removeEventListener('pointerlockchange', handleLockChange);
  }, []);

  const hasWalkableFloor = Boolean(assetsInfo?.collision_data?.has_walkable_floor);
  const report = assetsInfo?.report;

  return (
    <div className="relative w-full h-[680px] bg-black rounded-xl overflow-hidden border border-gray-800 shadow-2xl">
      <div
        ref={mountRef}
        onClick={handleCanvasClick}
        className={`w-full h-full ${viewMode === 'orbit' ? 'cursor-grab active:cursor-grabbing' : 'cursor-crosshair'}`}
      />

      {isLocked && viewMode === 'fps' && !measureMode && <div className="hud-crosshair" />}

      {/* Failed / Missing Reconstruction Banner */}
      {loadError && (
        <div className="absolute inset-0 bg-gray-950/90 flex items-center justify-center p-6 z-20">
          <div className="max-w-md bg-gray-900 border border-red-500/50 rounded-2xl p-6 text-center shadow-2xl">
            <AlertTriangle className="w-10 h-10 text-red-400 mx-auto mb-3" />
            <h3 className="text-base font-bold text-white mb-2">Reconstruction Unavailable</h3>
            <p className="text-xs text-red-300 font-mono whitespace-pre-wrap">{loadError}</p>
          </div>
        </div>
      )}

      {/* Mode C Unavailable Notice */}
      {visualMode === 'gaussian_splatting' && !assetsInfo?.has_splat && !loadError && (
        <div className="absolute inset-0 bg-gray-950/80 flex items-center justify-center p-6 z-10 pointer-events-none">
          <div className="max-w-md bg-gray-900 border border-amber-500/40 rounded-2xl p-5 text-center shadow-2xl pointer-events-auto">
            <AlertTriangle className="w-8 h-8 text-amber-400 mx-auto mb-2" />
            <h4 className="text-sm font-bold text-white mb-1">Gaussian Splatting Unavailable</h4>
            <p className="text-xs text-gray-300">
              {report?.gaussian_splatting_note || 'Nerfstudio (ns-train) / GSplat is not installed in this environment. Switch to Textured Mesh or Point Cloud.'}
            </p>
          </div>
        </div>
      )}

      {/* Top HUD Bar */}
      <div className="absolute top-4 left-4 right-4 flex items-center justify-between pointer-events-none">
        <div className="flex items-center gap-2.5">
          <div className="bg-gray-900/85 backdrop-blur border border-cyan-500/30 px-3 py-1.5 rounded-lg text-xs font-mono text-cyan-400 flex items-center gap-2">
            <Eye className="w-4 h-4 text-cyan-400" />
            <span>POS: X={coords.x} Y={coords.y} Z={coords.z}</span>
          </div>

          {report && (
            <button
              onClick={() => setShowReport(!showReport)}
              className="pointer-events-auto bg-gray-900/85 backdrop-blur border border-emerald-500/40 px-3 py-1.5 rounded-lg text-xs font-semibold text-emerald-300 flex items-center gap-1.5 hover:bg-gray-800"
            >
              <FileBarChart2 className="w-4 h-4" />
              <span>
                Quality Report ({report.mesh_faces?.toLocaleString() || 0} Faces • {report.texture_coverage ?? 0}% Textured)
              </span>
            </button>
          )}

          {collisionAlert && (
            <div className="bg-red-950/80 border border-red-500/60 px-3 py-1.5 rounded-lg text-xs font-mono text-red-300 flex items-center gap-1.5 animate-pulse">
              <ShieldAlert className="w-4 h-4 text-red-400" />
              <span>COLLISION BLOCKED</span>
            </div>
          )}
        </div>

        {/* Action Toggles */}
        <div className="flex items-center gap-2 pointer-events-auto">
          {/* 3 Visualization Modes: MODE A, MODE B, MODE C */}
          <div className="flex items-center bg-gray-900/90 border border-cyan-500/30 rounded-lg p-0.5 text-xs">
            <button
              onClick={() => setVisualMode('point_cloud')}
              disabled={!assetsInfo?.has_dense_ply && !assetsInfo?.has_sparse_ply}
              className={`px-2.5 py-1 rounded-md font-semibold transition disabled:opacity-40 ${
                visualMode === 'point_cloud' ? 'bg-cyan-500 text-black' : 'text-gray-300 hover:text-white'
              }`}
            >
              Point Cloud
            </button>
            <button
              onClick={() => setVisualMode('textured_mesh')}
              disabled={!assetsInfo?.has_glb}
              className={`px-2.5 py-1 rounded-md font-semibold transition disabled:opacity-40 ${
                visualMode === 'textured_mesh' ? 'bg-cyan-500 text-black' : 'text-gray-300 hover:text-white'
              }`}
            >
              Textured Mesh
            </button>
            <button
              onClick={() => setVisualMode('gaussian_splatting')}
              disabled={!assetsInfo?.has_splat}
              title={assetsInfo?.has_splat ? 'View trained 3D Gaussian Splatting scene' : 'Gaussian Splatting not yet generated or unavailable'}
              className={`px-2.5 py-1 rounded-md font-semibold transition disabled:opacity-40 ${
                visualMode === 'gaussian_splatting' ? 'bg-cyan-500 text-black' : 'text-gray-300 hover:text-white'
              }`}
            >
              Gaussian Splatting
            </button>
          </div>

          {/* Orbit vs Ground Walk */}
          <div className="flex items-center bg-gray-900/90 border border-gray-700 rounded-lg p-0.5 text-xs">
            <button
              onClick={() => {
                setViewMode('orbit');
                if (document.pointerLockElement) document.exitPointerLock();
              }}
              className={`px-2.5 py-1 rounded-md font-semibold flex items-center gap-1 transition ${
                viewMode === 'orbit' ? 'bg-cyan-500 text-black' : 'text-gray-300 hover:text-white'
              }`}
            >
              <Globe className="w-3.5 h-3.5" /> Orbit
            </button>
            <button
              onClick={() => setViewMode('fps')}
              disabled={!hasWalkableFloor}
              title={hasWalkableFloor ? 'Enter First-Person Walk' : 'Disabled: no usable walkable floor plane detected'}
              className={`px-2.5 py-1 rounded-md font-semibold flex items-center gap-1 transition disabled:opacity-40 disabled:cursor-not-allowed ${
                viewMode === 'fps' ? 'bg-cyan-500 text-black' : 'text-gray-300 hover:text-white'
              }`}
            >
              <Compass className="w-3.5 h-3.5" /> Walk
            </button>
          </div>

          {/* Debug Mode Toggle (hides camera frustums & wireframe in normal viewing mode) */}
          <button
            onClick={() => setDebugMode(!debugMode)}
            className={`px-2.5 py-1.5 rounded-lg border text-xs font-semibold flex items-center gap-1 transition ${
              debugMode ? 'bg-amber-500/20 text-amber-300 border-amber-500/40' : 'bg-gray-800 text-gray-400 border-gray-700'
            }`}
            title="Debug Mode: Show camera frustums & mesh wireframe"
          >
            <Bug className="w-3.5 h-3.5" />
            <span>Debug</span>
          </button>

          <button
            onClick={() => {
              setMeasureMode(!measureMode);
              if (document.pointerLockElement) document.exitPointerLock();
            }}
            className={`p-1.5 rounded-lg border text-xs transition ${
              measureMode ? 'bg-amber-500/20 text-amber-300 border-amber-500/40' : 'bg-gray-800 text-gray-400 border-gray-700'
            }`}
            title="Toggle 3D Tape Measure"
          >
            <Ruler className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Reconstruction Quality Validation Drawer */}
      {showReport && report && (
        <div className="absolute top-16 left-4 bg-gray-900/95 backdrop-blur border border-gray-700 rounded-xl p-4 text-xs w-84 shadow-2xl pointer-events-auto z-10">
          <h4 className="font-bold text-white mb-2 flex items-center gap-1.5 border-b border-gray-800 pb-1.5">
            <FileBarChart2 className="w-4 h-4 text-cyan-400" /> Reconstruction Quality Validation
          </h4>
          <div className="space-y-1 font-mono text-[11px]">
            <div className="flex justify-between"><span className="text-gray-400">Registered Images:</span><span className="text-white">{report.registered_images}/{report.uploaded_images} ({report.registration_percentage}%)</span></div>
            <div className="flex justify-between"><span className="text-gray-400">Dense Point Count:</span><span className="text-white">{report.dense_3d_points?.toLocaleString()}</span></div>
            <div className="flex justify-between"><span className="text-gray-400">Mesh Vertex Count:</span><span className="text-white">{report.mesh_vertices?.toLocaleString()}</span></div>
            <div className="flex justify-between"><span className="text-gray-400">Mesh Face Count:</span><span className="text-white">{report.mesh_faces?.toLocaleString()}</span></div>
            <div className="flex justify-between"><span className="text-gray-400">Mesh Connectivity:</span><span className="text-cyan-300">{report.mesh_connectivity}</span></div>
            <div className="flex justify-between"><span className="text-gray-400">Surface Completeness:</span><span className="text-cyan-300">{report.surface_completeness}%</span></div>
            <div className="flex justify-between"><span className="text-gray-400">Texture Coverage:</span><span className="text-cyan-300">{report.texture_coverage}%</span></div>
            <div className="flex justify-between"><span className="text-gray-400">Processing Status:</span><span className="text-emerald-400 font-bold">{report.reconstruction_status}</span></div>
          </div>
        </div>
      )}

      {/* Measurement Readouts */}
      {measurements.length > 0 && (
        <div className="absolute top-16 right-4 bg-gray-900/90 backdrop-blur border border-gray-800 rounded-xl p-3 text-xs w-56 shadow-xl pointer-events-auto">
          <div className="flex items-center justify-between border-b border-gray-800 pb-1.5 mb-2">
            <span className="font-bold text-white flex items-center gap-1.5">
              <Ruler className="w-3.5 h-3.5 text-cyan-400" /> Measurements
            </span>
            <button onClick={clearMeasurements} className="text-gray-400 hover:text-red-400 p-0.5">
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          </div>
          <div className="space-y-1 font-mono text-[11px]">
            {measurements.map((m, idx) => (
              <div key={m.id} className="flex justify-between bg-gray-800/60 px-2 py-1 rounded">
                <span className="text-gray-400">#{idx + 1}</span>
                <span className="text-cyan-300 font-bold">{m.dist} m</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Bottom Controls */}
      <div className="absolute bottom-4 left-4 right-4 flex items-center justify-between pointer-events-none">
        <div className="bg-gray-900/85 backdrop-blur border border-gray-800 px-4 py-2 rounded-lg text-xs text-gray-300 flex items-center gap-3">
          {viewMode === 'orbit' ? (
            <>
              <span className="font-semibold text-cyan-400">Orbit Controls:</span>
              <span>Left Drag: Rotate • Right Drag: Pan • Scroll: Zoom</span>
            </>
          ) : (
            <>
              <span className="font-semibold text-cyan-400">Walk Controls:</span>
              <span>WASD: Move • Mouse: Look • ESC: Release</span>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
