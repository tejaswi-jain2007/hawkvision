import React, { useState, useEffect } from 'react';
import { Download, FileBox, Layers, Camera, ShieldCheck, X, CheckCircle2 } from 'lucide-react';

export default function ExportModal({ isOpen, onClose, projectId, projectName }) {
  const [manifest, setManifest] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!isOpen || !projectId) return;
    setLoading(true);
    fetch(`http://localhost:8000/api/export/${projectId}/manifest`)
      .then(res => res.json())
      .then(data => setManifest(data))
      .catch(err => console.error(err))
      .finally(() => setLoading(false));
  }, [isOpen, projectId]);

  if (!isOpen) return null;

  const download = (type) => {
    window.open(`http://localhost:8000/api/export/${projectId}/download/${type}`, '_blank');
  };

  const formatBytes = (bytes) => {
    if (!bytes) return '0 B';
    const k = 1024;
    const sizes = ['B', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i];
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-gray-900 border border-gray-800 rounded-2xl w-full max-w-xl p-6 shadow-2xl relative">
        <button
          onClick={onClose}
          className="absolute top-4 right-4 text-gray-400 hover:text-white p-1 rounded-lg"
        >
          <X className="w-5 h-5" />
        </button>

        <div className="flex items-center gap-2.5 mb-2">
          <Download className="w-5 h-5 text-cyan-400" />
          <h2 className="text-xl font-bold text-white">Export 3D Reconstructed Assets</h2>
        </div>
        <p className="text-xs text-gray-400 mb-6">
          Download trained 3D Gaussian Splats, camera trajectories, and geometric collision data for: <span className="text-white font-semibold">{projectName}</span>
        </p>

        {loading ? (
          <div className="py-8 text-center text-xs text-gray-400">Loading asset manifest...</div>
        ) : (
          <div className="space-y-3">
            {/* Gaussian Splat PLY */}
            <div className="flex items-center justify-between p-3.5 bg-gray-800/60 border border-gray-800 rounded-xl hover:border-gray-700 transition">
              <div className="flex items-center gap-3">
                <FileBox className="w-5 h-5 text-cyan-400" />
                <div>
                  <h4 className="text-sm font-semibold text-white">3D Gaussian Splat Scene (.PLY)</h4>
                  <p className="text-[11px] text-gray-400">Standard PLY format for web viewers and Nerfstudio</p>
                </div>
              </div>
              <button
                onClick={() => download('splat')}
                className="px-3 py-1.5 bg-cyan-500 hover:bg-cyan-400 text-black font-bold text-xs rounded-lg transition"
              >
                Download
              </button>
            </div>

            {/* Sparse Point Cloud PLY */}
            <div className="flex items-center justify-between p-3.5 bg-gray-800/60 border border-gray-800 rounded-xl hover:border-gray-700 transition">
              <div className="flex items-center gap-3">
                <Layers className="w-5 h-5 text-blue-400" />
                <div>
                  <h4 className="text-sm font-semibold text-white">Sparse Keypoint Cloud (.PLY)</h4>
                  <p className="text-[11px] text-gray-400">COLMAP SfM triangulated feature points</p>
                </div>
              </div>
              <button
                onClick={() => download('sparse')}
                className="px-3 py-1.5 bg-gray-800 hover:bg-gray-700 text-gray-200 border border-gray-700 font-semibold text-xs rounded-lg transition"
              >
                Download
              </button>
            </div>

            {/* Collision Mesh JSON */}
            <div className="flex items-center justify-between p-3.5 bg-gray-800/60 border border-gray-800 rounded-xl hover:border-gray-700 transition">
              <div className="flex items-center gap-3">
                <ShieldCheck className="w-5 h-5 text-emerald-400" />
                <div>
                  <h4 className="text-sm font-semibold text-white">Collision Boundaries (.JSON)</h4>
                  <p className="text-[11px] text-gray-400">Walkable ground surface & physical obstacle colliders</p>
                </div>
              </div>
              <button
                onClick={() => download('collision')}
                className="px-3 py-1.5 bg-gray-800 hover:bg-gray-700 text-gray-200 border border-gray-700 font-semibold text-xs rounded-lg transition"
              >
                Download
              </button>
            </div>

            {/* Camera Poses JSON */}
            <div className="flex items-center justify-between p-3.5 bg-gray-800/60 border border-gray-800 rounded-xl hover:border-gray-700 transition">
              <div className="flex items-center gap-3">
                <Camera className="w-5 h-5 text-amber-400" />
                <div>
                  <h4 className="text-sm font-semibold text-white">Camera Poses & Trajectory (.JSON)</h4>
                  <p className="text-[11px] text-gray-400">Extrinsic matrices and viewpoint vectors</p>
                </div>
              </div>
              <button
                onClick={() => download('poses')}
                className="px-3 py-1.5 bg-gray-800 hover:bg-gray-700 text-gray-200 border border-gray-700 font-semibold text-xs rounded-lg transition"
              >
                Download
              </button>
            </div>

            {/* Complete Archive */}
            <div className="pt-2">
              <button
                onClick={() => download('bundle')}
                className="w-full py-3 bg-gradient-to-r from-cyan-500 to-blue-600 hover:from-cyan-400 hover:to-blue-500 text-black font-extrabold text-xs rounded-xl shadow-lg shadow-cyan-500/20 transition flex items-center justify-center gap-2"
              >
                <Download className="w-4 h-4" />
                <span>Download Complete Project Bundle (.ZIP)</span>
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

