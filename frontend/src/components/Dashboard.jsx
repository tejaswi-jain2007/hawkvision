import React, { useState } from 'react';
import { Plus, Box, Layers, ArrowRight, Activity, CheckCircle, Clock } from 'lucide-react';

export default function Dashboard({ projects, activeProject, onSelectProject, onOpenCreateModal }) {
  return (
    <div className="space-y-6">
      {/* Hero Banner */}
      <div className="bg-gradient-to-r from-gray-900 via-gray-800 to-gray-900 border border-gray-800 rounded-2xl p-6 shadow-xl flex items-center justify-between">
        <div>
          <div className="inline-flex items-center gap-2 px-2.5 py-1 rounded-full text-xs font-semibold bg-cyan-500/10 text-cyan-400 border border-cyan-500/20 mb-3">
            <span className="w-1.5 h-1.5 rounded-full bg-cyan-400 animate-ping"></span>
            HAWKVISION 3D Engine v1.0
          </div>
          <h1 className="text-2xl font-bold text-white tracking-tight">AI 3D Environment Reconstruction & Navigation</h1>
          <p className="text-sm text-gray-400 mt-1 max-w-2xl">
            Transform multi-view photographs and video capture into photorealistic 3D Gaussian Splatting environments with first-person physical collision navigation.
          </p>
        </div>

        <button
          onClick={onOpenCreateModal}
          className="flex items-center gap-2 px-4 py-2.5 rounded-xl bg-cyan-500 hover:bg-cyan-400 text-black font-semibold text-sm shadow-lg shadow-cyan-500/20 transition transform hover:-translate-y-0.5 cursor-pointer"
        >
          <Plus className="w-4 h-4" />
          <span>New Project</span>
        </button>
      </div>

      {/* Projects List Header */}
      <div className="flex items-center justify-between pt-2">
        <h2 className="text-lg font-semibold text-white flex items-center gap-2">
          <Layers className="w-5 h-5 text-cyan-400" />
          <span>Reconstruction Projects ({projects.length})</span>
        </h2>
      </div>

      {/* Project Cards Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
        {projects.map((proj) => {
          const isSelected = activeProject?.id === proj.id;
          const isDone = proj.status === 'completed';

          return (
            <div
              key={proj.id}
              onClick={() => onSelectProject(proj)}
              className={`p-5 rounded-xl border transition cursor-pointer relative overflow-hidden flex flex-col justify-between ${
                isSelected
                  ? 'bg-gray-800/90 border-cyan-500 shadow-lg shadow-cyan-500/10'
                  : 'bg-gray-900/70 border-gray-800 hover:border-gray-700 hover:bg-gray-800/40'
              }`}
            >
              <div>
                <div className="flex items-center justify-between mb-3">
                  <span className="text-xs font-mono uppercase px-2 py-0.5 rounded bg-gray-800 text-gray-400 border border-gray-700">
                    {proj.environment_type}
                  </span>
                  <div className="flex items-center gap-1.5 text-xs">
                    {isDone ? (
                      <span className="text-emerald-400 flex items-center gap-1 font-medium">
                        <CheckCircle className="w-3.5 h-3.5" /> Ready
                      </span>
                    ) : (
                      <span className="text-amber-400 flex items-center gap-1 font-medium">
                        <Clock className="w-3.5 h-3.5 animate-spin" /> {proj.status}
                      </span>
                    )}
                  </div>
                </div>

                <h3 className="text-base font-bold text-white mb-1 group-hover:text-cyan-400 transition">
                  {proj.name}
                </h3>
                <p className="text-xs text-gray-400 line-clamp-1 mb-4">
                  ID: <span className="font-mono text-gray-300">{proj.id}</span> • Images: {proj.image_count || 0}
                </p>
              </div>

              <div className="pt-3 border-t border-gray-800/80 flex items-center justify-between text-xs text-gray-400">
                <span>{new Date(proj.created_at).toLocaleDateString()}</span>
                <span className="text-cyan-400 font-medium flex items-center gap-1 hover:underline">
                  Launch Viewer <ArrowRight className="w-3.5 h-3.5" />
                </span>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

