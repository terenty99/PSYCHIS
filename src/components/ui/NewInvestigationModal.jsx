import React, { useState } from 'react';
import { X, ArrowRight } from 'lucide-react';

export const NewInvestigationModal = ({
  isOpen = false,
  onClose,
  onCreateInvestigation,
}) => {
  const [theme, setTheme] = useState('');

  if (!isOpen) return null;

  const handleSubmit = (e) => {
    e.preventDefault();
    const cleanTheme = theme.trim() || 'Untitled Investigation';
    onCreateInvestigation({
      name: cleanTheme
    });
    setTheme('');
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-[100] flex items-center justify-center p-4 bg-black/40 backdrop-blur-sm animate-in fade-in duration-200"
      onClick={onClose}
    >
      <div
        className="w-[440px] max-w-[94vw] bg-[#FFFFFF] border border-[#D8D6D2] rounded-2xl shadow-[0_12px_36px_rgba(0,0,0,0.18)] p-6 select-none animate-in zoom-in-95 duration-200"
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-labelledby="investigation-modal-title"
      >
        {/* Header */}
        <div className="flex items-center justify-between mb-5">
          <h2 id="investigation-modal-title" className="font-display text-lg font-semibold text-[#1A1816] leading-tight">
            New investigation
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="w-8 h-8 rounded-lg hover:bg-[#F4F2ED] flex items-center justify-center text-[#6B655A] hover:text-[#1A1816] transition-colors cursor-pointer"
            aria-label="Close dialog"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Form */}
        <form onSubmit={handleSubmit} className="space-y-5">
          <div>
            <label
              htmlFor="investigation-theme"
              className="block font-sans text-sm font-medium text-[#2E2A27] mb-2"
            >
              Workspace name
            </label>
            <div className="bg-[#F8F7F4] border border-[#D5D2CC] focus-within:border-[#1A1816] focus-within:bg-[#FFFFFF] rounded-lg px-3 py-2.5 transition-colors flex items-center">
              <input
                id="investigation-theme"
                type="text"
                value={theme}
                onChange={(e) => setTheme(e.target.value)}
                placeholder="e.g. Four-bar linkage"
                className="flex-1 min-w-0 bg-transparent border-none outline-none font-sans text-sm text-[#1A1816] placeholder:text-[#8A8782] select-text"
                autoFocus
                required
              />
            </div>
          </div>

          {/* Action Buttons */}
          <div className="flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-lg text-[#4A4540] hover:bg-[#F4F2ED] font-sans text-sm font-medium transition-colors cursor-pointer"
            >
              Cancel
            </button>

            <button
              type="submit"
              className="px-4 py-2 rounded-lg bg-[#2E2A27] hover:bg-[#151311] text-[#FFFFFF] font-sans text-sm font-medium flex items-center gap-2 transition-colors cursor-pointer"
            >
              <span>Create workspace</span>
              <ArrowRight className="w-4 h-4" />
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
