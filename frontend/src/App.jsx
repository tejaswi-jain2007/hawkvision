import React, { useState, useEffect } from 'react';
import { Eye, Layers, Compass, Download, Sparkles, CheckCircle2 } from 'lucide-react';
import Dashboard from './components/Dashboard';
import HawkViewer from './components/HawkViewer';
import UploadModal from './components/UploadModal';
import ProgressTracker from './components/ProgressTracker';
import ExportModal from './components/ExportModal';

export default function App() {
  const [projects, setProjects] = useState([]);
  const [activeProject, setActiveProject] = useState(null);
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [isExportOpen, setIsExportOpen] = useState(false);
  const [tab, setTab] = useState('viewer');

  const fetchProjects = async () => {
    try {
      const res = await fetch('http://localhost:8000/api/projects/');
      if (res.ok) {
        const data = await res.json();
        setProjects(data);
        if (data.length > 0 && !activeProject) {
          setActiveProject(data[0]);
        }
      }
    } catch (e) {
      const fallback = [
        {
          id: 'sample-room',
          name: 'Demo Multi-Room Facility (Benchmark)',
          environment_type: 'interior',
          status: 'completed',
          created_at: new Date().toISOString(),
          image_count: 52
        }
      ];
      setProjects(fallback);
      if (!activeProject) setActiveProject(fallback[0]);
    }
  };

  useEffect(() => {
    fetchProjects();
  }, []);

  return (
    <div className="min-h-screen bg-[#0a0c10] text-gray-100 flex flex-col">
      {/* Top Navigation Bar */}
      <header className="border-b border-gray-800 bg-[#0d1017]/90 backdrop-blur sticky top-0 z-40 px-6 py-3 flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 rounded-lg bg-gradient-to-tr from-cyan-500 to-blue-600 flex items-center justify-center font-black text-black text-base shadow-lg shadow-cyan-500/20">
            H
          </div>
          <div>
            <span className="font-extrabold text-base tracking-wider text-white">HAWKVISION</span>
            <span className="text-[10px] ml-2 px-1.5 py-0.5 rounded bg-cyan-950 text-cyan-400 border border-cyan-800 font-mono">
              3D RECONSTRUCTION PLATFORM
            </span>
          </div>
        </div>

        {/* View Switcher Tabs & Actions */}
        <div className="flex items-center gap-2">
          <button
            onClick={() => setTab('viewer')}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition ${
              tab === 'viewer'
                ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40'
                : 'text-gray-400 hover:text-white hover:bg-gray-800'
            }`}
          >
            <Compass className="w-4 h-4" />
            <span>Interactive 3D Viewer</span>
          </button>

          <button
            onClick={() => setTab('projects')}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition ${
              tab === 'projects'
                ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40'
                : 'text-gray-400 hover:text-white hover:bg-gray-800'
            }`}
          >
            <Layers className="w-4 h-4" />
            <span>Project Management</span>
          </button>

          {/* Export Button */}
          <button
            onClick={() => setIsExportOpen(true)}
            className="ml-2 px-3 py-1.5 rounded-lg text-xs font-semibold bg-gray-800 hover:bg-gray-700 text-cyan-400 border border-gray-700 flex items-center gap-1.5 transition"
          >
            <Download className="w-4 h-4" />
            <span>Export Assets</span>
          </button>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 p-6 max-w-7xl mx-auto w-full space-y-6">
        {tab === 'viewer' ? (
          <div className="space-y-5">
            {/* Active Project Banner */}
            <div className="flex items-center justify-between bg-gray-900/60 border border-gray-800 p-4 rounded-xl">
              <div>
                <span className="text-xs text-gray-400 uppercase tracking-wider font-mono">Active Environment:</span>
                <h2 className="text-lg font-bold text-white flex items-center gap-2">
                  <span>{activeProject?.name || 'Demo Multi-Room Facility'}</span>
                  <span className="text-xs px-2 py-0.5 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                    Connected Multi-Room Active
                  </span>
                </h2>
              </div>

              <div className="flex items-center gap-3">
                <select
                  value={activeProject?.id || ''}
                  onChange={(e) => {
                    const found = projects.find((p) => p.id === e.target.value);
                    if (found) setActiveProject(found);
                  }}
                  className="bg-gray-800 border border-gray-700 text-xs text-gray-200 rounded-lg px-3 py-1.5 focus:outline-none focus:border-cyan-400 cursor-pointer"
                >
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} ({p.environment_type})
                    </option>
                  ))}
                </select>

                <button
                  onClick={() => setIsModalOpen(true)}
                  className="text-xs px-3 py-1.5 rounded-lg bg-cyan-500 text-black font-bold hover:bg-cyan-400 transition"
                >
                  + New Scan
                </button>
              </div>
            </div>

            {/* 3D Canvas with Multi-Room & Measurement Mode */}
            <HawkViewer
              projectId={activeProject?.id}
              splatUrl={`http://localhost:8000/data/projects/${activeProject?.id}/hawk_scene.ply`}
            />

            {/* Pipeline Stage Tracker & Console */}
            <ProgressTracker
              projectId={activeProject?.id}
              onComplete={fetchProjects}
            />
          </div>
        ) : (
          <Dashboard
            projects={projects}
            activeProject={activeProject}
            onSelectProject={(proj) => {
              setActiveProject(proj);
              setTab('viewer');
            }}
            onOpenCreateModal={() => setIsModalOpen(true)}
          />
        )}
      </main>

      {/* Upload Modal */}
      <UploadModal
        isOpen={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        onProjectCreated={(newProj) => {
          fetchProjects();
          setActiveProject(newProj);
          setTab('viewer');
        }}
      />

      {/* Export Modal */}
      <ExportModal
        isOpen={isExportOpen}
        onClose={() => setIsExportOpen(false)}
        projectId={activeProject?.id}
        projectName={activeProject?.name}
      />
    </div>
  );
}
