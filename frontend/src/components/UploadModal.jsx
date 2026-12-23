import React, { useState } from 'react';
import { UploadCloud, Image, Video, CheckCircle, AlertCircle, X } from 'lucide-react';

export default function UploadModal({ isOpen, onClose, onProjectCreated }) {
  const [name, setName] = useState('');
  const [environmentType, setEnvironmentType] = useState('interior');
  const [mode, setMode] = useState('images'); // 'images' or 'video'
  const [files, setFiles] = useState([]);
  const [videoFile, setVideoFile] = useState(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState(null);

  if (!isOpen) return null;

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!name.trim()) {
      setError('Please provide a project name.');
      return;
    }

    setIsSubmitting(true);
    setError(null);

    try {
      // 1. Create project
      const createRes = await fetch('http://localhost:8000/api/projects/', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, environment_type: environmentType })
      });
      if (!createRes.ok) throw new Error('Failed to create project');
      const project = await createRes.json();

      // 2. Upload files if provided
      if (mode === 'images' && files.length > 0) {
        const formData = new FormData();
        for (let i = 0; i < files.length; i++) {
          formData.append('files', files[i]);
        }
        await fetch(`http://localhost:8000/api/upload/${project.id}/images`, {
          method: 'POST',
          body: formData
        });
      } else if (mode === 'video' && videoFile) {
        const formData = new FormData();
        formData.append('file', videoFile);
        formData.append('fps', '1.0');
        await fetch(`http://localhost:8000/api/upload/${project.id}/video`, {
          method: 'POST',
          body: formData
        });
      }

      onProjectCreated(project);
      onClose();
    } catch (err) {
      setError(err.message);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-gray-900 border border-gray-800 rounded-2xl w-full max-w-lg p-6 shadow-2xl relative">
        <button
          onClick={onClose}
          className="absolute top-4 right-4 text-gray-400 hover:text-white p-1 rounded-lg"
        >
          <X className="w-5 h-5" />
        </button>

        <h2 className="text-xl font-bold text-white mb-1">New Reconstruction Project</h2>
        <p className="text-xs text-gray-400 mb-5">
          Configure capture source and environment parameters for HAWKVISION pipeline.
        </p>

        {error && (
          <div className="mb-4 p-3 bg-red-950/60 border border-red-500/50 rounded-lg text-xs text-red-300 flex items-center gap-2">
            <AlertCircle className="w-4 h-4 text-red-400" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-gray-300 mb-1.5">Project Name</label>
            <input
              type="text"
              required
              placeholder="e.g. Living Room Scan, Campus Courtyard"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full bg-gray-800 border border-gray-700 rounded-xl px-3.5 py-2 text-sm text-white focus:outline-none focus:border-cyan-400"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-gray-300 mb-1.5">Environment Type</label>
            <div className="grid grid-cols-3 gap-2">
              {['interior', 'exterior', 'combined'].map((type) => (
                <button
                  key={type}
                  type="button"
                  onClick={() => setEnvironmentType(type)}
                  className={`py-2 px-3 text-xs font-medium rounded-lg border capitalize transition ${
                    environmentType === type
                      ? 'bg-cyan-500/20 text-cyan-300 border-cyan-500'
                      : 'bg-gray-800 text-gray-400 border-gray-700 hover:bg-gray-700'
                  }`}
                >
                  {type}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="block text-xs font-semibold text-gray-300 mb-1.5">Input Media</label>
            <div className="flex gap-2 mb-3">
              <button
                type="button"
                onClick={() => setMode('images')}
                className={`flex-1 py-2 text-xs font-semibold rounded-lg border flex items-center justify-center gap-1.5 ${
                  mode === 'images' ? 'bg-gray-800 text-white border-cyan-500' : 'bg-gray-900 text-gray-400 border-gray-800'
                }`}
              >
                <Image className="w-4 h-4 text-cyan-400" />
                <span>Photographs ({files.length})</span>
              </button>

              <button
                type="button"
                onClick={() => setMode('video')}
                className={`flex-1 py-2 text-xs font-semibold rounded-lg border flex items-center justify-center gap-1.5 ${
                  mode === 'video' ? 'bg-gray-800 text-white border-cyan-500' : 'bg-gray-900 text-gray-400 border-gray-800'
                }`}
              >
                <Video className="w-4 h-4 text-cyan-400" />
                <span>Video Recording</span>
              </button>
            </div>

            {mode === 'images' ? (
              <div className="border-2 border-dashed border-gray-700 rounded-xl p-5 text-center hover:border-cyan-500/50 transition">
                <UploadCloud className="w-8 h-8 text-cyan-400 mx-auto mb-2" />
                <label className="cursor-pointer text-xs text-cyan-400 font-semibold hover:underline">
                  Browse files
                  <input
                    type="file"
                    multiple
                    accept="image/jpeg,image/png,image/jpg"
                    onChange={(e) => setFiles(Array.from(e.target.files))}
                    className="hidden"
                  />
                </label>
                <p className="text-[11px] text-gray-500 mt-1">Accepts 20-100 overlapping JPG or PNG photos</p>
              </div>
            ) : (
              <div className="border-2 border-dashed border-gray-700 rounded-xl p-5 text-center hover:border-cyan-500/50 transition">
                <Video className="w-8 h-8 text-cyan-400 mx-auto mb-2" />
                <label className="cursor-pointer text-xs text-cyan-400 font-semibold hover:underline">
                  {videoFile ? videoFile.name : 'Select MP4 video'}
                  <input
                    type="file"
                    accept="video/mp4,video/quicktime"
                    onChange={(e) => setVideoFile(e.target.files[0])}
                    className="hidden"
                  />
                </label>
                <p className="text-[11px] text-gray-500 mt-1">Frames will be automatically extracted & blur-filtered</p>
              </div>
            )}
          </div>

          <div className="pt-2 flex justify-end gap-3">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-xl bg-gray-800 text-gray-300 text-xs font-semibold hover:bg-gray-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={isSubmitting}
              className="px-5 py-2 rounded-xl bg-cyan-500 text-black text-xs font-bold hover:bg-cyan-400 transition disabled:opacity-50"
            >
              {isSubmitting ? 'Creating...' : 'Initialize Project'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

