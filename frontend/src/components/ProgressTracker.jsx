import React, { useState, useEffect } from 'react';
import { Terminal, CheckCircle2, Clock, Play, AlertCircle } from 'lucide-react';

export default function ProgressTracker({ projectId, onComplete }) {
  const [logs, setLogs] = useState([]);
  const [isRunning, setIsRunning] = useState(false);
  const [stages, setStages] = useState({
    preprocessing: 'completed',
    sfm: 'pending',
    gaussian_splatting: 'pending',
    geometry_mesh: 'pending'
  });

  const startReconstruct = async () => {
    setIsRunning(true);
    setLogs((prev) => [...prev, `[INIT] Triggering reconstruction for project: ${projectId}`]);

    try {
      const res = await fetch(`http://localhost:8000/api/reconstruct/${projectId}/start`, {
        method: 'POST'
      });
      if (!res.ok) throw new Error('Failed to start pipeline');

      // Poll status
      const interval = setInterval(async () => {
        try {
          const statusRes = await fetch(`http://localhost:8000/api/projects/${projectId}`);
          const data = await statusRes.json();
          if (data.stages) setStages(data.stages);

          if (data.status === 'completed') {
            clearInterval(interval);
            setIsRunning(false);
            setLogs((prev) => [...prev, '[SUCCESS] All stages completed! 3D Environment Ready.']);
            if (onComplete) onComplete();
          } else if (data.status === 'failed') {
            clearInterval(interval);
            setIsRunning(false);
            setLogs((prev) => [...prev, '[ERROR] Reconstruction failed.']);
          }
        } catch (e) {
          // ignore transient poll error
        }
      }, 1500);
    } catch (err) {
      setIsRunning(false);
      setLogs((prev) => [...prev, `[ERROR] ${err.message}`]);
    }
  };

  const stageList = [
    { key: 'preprocessing', label: '1. Image Preprocessing & Blur Filtering' },
    { key: 'sfm', label: '2. COLMAP Camera Pose Estimation (SfM)' },
    { key: 'gaussian_splatting', label: '3. 3D Gaussian Splatting Optimization' },
    { key: 'geometry_mesh', label: '4. Walkable Mesh & Collision Boundaries' }
  ];

  return (
    <div className="bg-gray-900 border border-gray-800 rounded-xl p-5 space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-sm font-bold text-white">Reconstruction Pipeline Status</h3>
          <p className="text-xs text-gray-400">Structure-from-Motion, 3DGS, and physical collider extraction</p>
        </div>

        <button
          onClick={startReconstruct}
          disabled={isRunning}
          className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-black font-semibold text-xs transition disabled:opacity-50 cursor-pointer"
        >
          <Play className="w-3.5 h-3.5 fill-black" />
          <span>{isRunning ? 'Processing...' : 'Run Pipeline'}</span>
        </button>
      </div>

      {/* Stage Cards */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-3">
        {stageList.map(({ key, label }) => {
          const status = stages[key] || 'pending';
          const isDone = status === 'completed';
          const isCurrent = status === 'running';

          return (
            <div
              key={key}
              className={`p-3 rounded-lg border text-xs flex flex-col justify-between ${
                isDone
                  ? 'bg-emerald-950/20 border-emerald-500/40 text-emerald-300'
                  : isCurrent
                  ? 'bg-cyan-950/30 border-cyan-500 text-cyan-300 animate-pulse'
                  : 'bg-gray-800/40 border-gray-800 text-gray-400'
              }`}
            >
              <span className="font-semibold">{label}</span>
              <div className="mt-2 flex items-center gap-1">
                {isDone ? (
                  <span className="text-[11px] flex items-center gap-1 text-emerald-400">
                    <CheckCircle2 className="w-3.5 h-3.5" /> Done
                  </span>
                ) : isCurrent ? (
                  <span className="text-[11px] flex items-center gap-1 text-cyan-400">
                    <Clock className="w-3.5 h-3.5 animate-spin" /> In Progress
                  </span>
                ) : (
                  <span className="text-[11px] text-gray-500">Pending</span>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {/* Terminal Console */}
      <div className="bg-black/80 border border-gray-800 rounded-lg p-3 font-mono text-[11px] h-32 overflow-y-auto space-y-1">
        <div className="text-gray-500 flex items-center gap-1 border-b border-gray-800 pb-1 mb-1">
          <Terminal className="w-3 h-3 text-cyan-400" />
          <span>HAWKVISION Pipeline Terminal Output</span>
        </div>
        {logs.length === 0 ? (
          <div className="text-gray-600 italic">No execution logs yet. Click 'Run Pipeline' to execute.</div>
        ) : (
          logs.map((log, i) => (
            <div key={i} className="text-gray-300">
              <span className="text-cyan-400 select-none">&gt; </span>
              {log}
            </div>
          ))
        )}
      </div>
    </div>
  );
}

