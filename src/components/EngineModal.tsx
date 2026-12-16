import React from 'react';
import { Cpu, FileCode, Layers, Network, Sparkles, AlertTriangle } from 'lucide-react';
import { EngineStatus, EngineMode } from '../types';
import { Modal } from './Modal';
import { Button } from './ui';

interface EngineModalProps {
  isOpen: boolean;
  onClose: () => void;
  engineStatus: EngineStatus | null;
  onSetEnginePreference: (engine: EngineMode) => Promise<void>;
}

export const EngineModal: React.FC<EngineModalProps> = ({
  isOpen,
  onClose,
  engineStatus,
  onSetEnginePreference,
}) => {
  const preferred = engineStatus?.preferred_engine || engineStatus?.active_engine || 'auto';
  const cAvailable = !!engineStatus?.c_engine_available;

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="C Allocation Engine & Algorithm Architecture"
      description="Technical specifications, Data Structures & Algorithms (DSA) invariants, and engine execution modes."
      maxWidth="max-w-2xl"
    >
      <div className="space-y-5 text-xs text-slate-600">
        {/* Engine Switcher */}
        <div className="p-3.5 bg-slate-50 rounded-xl border border-slate-200">
          <div className="flex items-center justify-between mb-2">
            <span className="font-bold text-slate-900 text-sm flex items-center gap-2">
              <Cpu className="w-4 h-4 text-blue-600" />
              Active Seating Dispatcher
            </span>
            <span
              className={`font-mono text-[11px] font-bold px-2 py-0.5 rounded border ${
                engineStatus?.ready === false
                  ? 'bg-rose-100 text-rose-800 border-rose-300'
                  : 'bg-emerald-100 text-emerald-800 border-emerald-300'
              }`}
            >
              {engineStatus?.active_engine_label || 'Auto Dispatcher'}
            </span>
          </div>

          <p className="text-slate-600 mb-3 leading-relaxed">
            Choose whether the Flask backend runs Auto mode (compiled C binary first with safe Python fallback), strict C engine execution, or the Python greedy fallback.
          </p>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            <button
              onClick={() => onSetEnginePreference('auto')}
              className={`p-3 rounded-lg border text-left cursor-pointer transition-all ${
                preferred === 'auto'
                  ? 'border-blue-600 bg-blue-50/50 ring-1 ring-blue-600'
                  : 'border-slate-200 bg-white hover:border-slate-300'
              }`}
            >
              <p className="font-bold text-slate-900 flex items-center gap-1.5">
                <Sparkles className="w-4 h-4 text-indigo-600" />
                Auto (Recommended)
              </p>
              <p className="text-[11px] text-slate-500 mt-1">
                Executes compiled C binary when available, with automatic fallback to Python.
              </p>
            </button>

            <button
              onClick={() => onSetEnginePreference('c_engine')}
              className={`p-3 rounded-lg border text-left cursor-pointer transition-all ${
                preferred === 'c_engine'
                  ? 'border-blue-600 bg-blue-50/50 ring-1 ring-blue-600'
                  : 'border-slate-200 bg-white hover:border-slate-300'
              }`}
            >
              <p className="font-bold text-slate-900 flex items-center gap-1.5">
                <FileCode className="w-4 h-4 text-blue-600" />
                C Engine (Strict)
              </p>
              <p className="text-[11px] text-slate-500 mt-1">
                Strictly invokes compiled GCC binary (<code>seat_engine</code>); errors if unavailable.
              </p>
            </button>

            <button
              onClick={() => onSetEnginePreference('python_fallback')}
              className={`p-3 rounded-lg border text-left cursor-pointer transition-all ${
                preferred === 'python_fallback'
                  ? 'border-blue-600 bg-blue-50/50 ring-1 ring-blue-600'
                  : 'border-slate-200 bg-white hover:border-slate-300'
              }`}
            >
              <p className="font-bold text-slate-900 flex items-center gap-1.5">
                <Layers className="w-4 h-4 text-amber-600" />
                Python Fallback
              </p>
              <p className="text-[11px] text-slate-500 mt-1">
                Pure Python dispatcher using SeatGraph & ConflictChecker.
              </p>
            </button>
          </div>

          <div className="mt-3 pt-2.5 border-t border-slate-200 flex flex-wrap items-center justify-between gap-2 text-[11px]">
            <span>
              Binary Status:{' '}
              <strong className={cAvailable ? 'text-emerald-700' : 'text-amber-700'}>
                {cAvailable ? 'Compiled & Executable' : 'Not Compiled / Missing'}
              </strong>
            </span>
            {engineStatus?.status_message && (
              <span className="text-slate-500">{engineStatus.status_message}</span>
            )}
          </div>

          {preferred === 'c_engine' && !cAvailable && (
            <div className="mt-2.5 p-2.5 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 flex items-start gap-2 text-[11px]">
              <AlertTriangle className="w-4 h-4 text-rose-600 shrink-0 mt-0.5" />
              <span>
                Strict C Engine mode is active, but the native binary is missing. Run <code>build_c.bat</code> (Windows) or <code>bash build_c.sh</code> (Linux/macOS), or switch to Auto / Python Fallback.
              </span>
            </div>
          )}
        </div>

        {/* DSA Formal Invariants */}
        <div className="space-y-3">
          <h4 className="font-bold text-slate-900 uppercase tracking-wider text-[11px] flex items-center gap-1.5">
            <Network className="w-4 h-4 text-indigo-600" />
            Data Structures & Algorithmic Complexity
          </h4>

          <div className="grid grid-cols-2 gap-3 font-mono">
            <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
              <span className="text-[10px] text-slate-400 font-sans uppercase font-bold block">
                Time Complexity
              </span>
              <strong className="text-slate-900 text-sm">O(N log N + R × C)</strong>
              <p className="text-[11px] text-slate-500 font-sans mt-1">
                Where N is candidate examinees (sorted via quicksort/merge sort), R is hall rows, and C is columns.
              </p>
            </div>

            <div className="p-3 rounded-lg bg-slate-50 border border-slate-200">
              <span className="text-[10px] text-slate-400 font-sans uppercase font-bold block">
                Space Complexity
              </span>
              <strong className="text-slate-900 text-sm">O(R × C + N)</strong>
              <p className="text-[11px] text-slate-500 font-sans mt-1">
                2D matrix representation of physical examination desks and student allocation buffer.
              </p>
            </div>
          </div>

          <div className="p-3.5 bg-slate-50 rounded-xl border border-slate-200 space-y-2">
            <p className="font-bold text-slate-900 text-xs">
              Algorithmic Invariants Implemented in C & Python:
            </p>
            <ul className="space-y-1.5 text-slate-600 text-xs list-disc list-inside">
              <li>
                <strong>Bipartite Section Separation:</strong> Prevents two examinees from the same section from sitting in orthogonal adjacent seats (left, right, front, back).
              </li>
              <li>
                <strong>Greedy Multi-Queue Disjoint Interleaving:</strong> Alternates candidates across sections to prevent clustering.
              </li>
              <li>
                <strong>Physical Barrier Invariant:</strong> Blocked seats (aisles, pillars, broken desks) are treated as non-allocatable boundary vertices, preventing assignment leaks.
              </li>
              <li>
                <strong>Valid Partial Allocation:</strong> When cohort size exceeds usable capacity, the engine safely terminates, marks the arrangement as <code>partial</code>, and outputs unassigned examinees.
              </li>
            </ul>
          </div>
        </div>

        <div className="flex justify-end pt-2 border-t border-slate-100">
          <Button variant="primary" size="sm" onClick={onClose}>
            Close Specifications
          </Button>
        </div>
      </div>
    </Modal>
  );
};
