import React, { useState, useRef, useEffect } from 'react';
import { Sparkles, Sliders, ArrowRight, X } from 'lucide-react';
import { PsychisLogo } from './PsychisLogo';
import { useSparkTelemetry } from '../../hooks/useSparkTelemetry';

export const SparkTerminal = ({
  onExecuteQuery,
  isGenerating = false,
  onCancelQuery,
  onOpenSettings,
  isInitialCenter = false,
}) => {
  const [query, setQuery] = useState('');
  const [isCentered, setIsCentered] = useState(isInitialCenter);
  const inputRef = useRef(null);
  const { telemetry, refreshTelemetry } = useSparkTelemetry();

  useEffect(() => {
    setIsCentered(isInitialCenter);
  }, [isInitialCenter]);

  const handleSubmit = (e) => {
    e?.preventDefault?.();
    const q = query.trim();
    if (onExecuteQuery && q && !isGenerating) {
      if (isCentered) {
        setIsCentered(false);
      }
      onExecuteQuery(q);
      setQuery('');
    }
  };

  return (
    <div
      className={`fixed z-[65] left-1/2 -translate-x-1/2 transition-all duration-700 ease-[cubic-bezier(0.16,1,0.3,1)] flex flex-col items-center pointer-events-none ${
        isCentered
          ? 'top-[40%] -translate-y-1/2 w-[720px] max-w-[92vw]'
          : 'top-[calc(100%-3.75rem)] translate-y-0 w-[740px] max-w-[calc(100vw-80px)] sm:max-w-[calc(100vw-120px)]'
      }`}
    >
      {/* Hero Welcome Header (Centered on Start) */}
      <div
        className={`flex flex-col items-center text-center select-none transition-all duration-500 overflow-hidden ${
          isCentered
            ? 'opacity-100 scale-100 mb-6 max-h-[220px]'
            : 'opacity-0 scale-95 pointer-events-none mb-0 max-h-0'
        }`}
      >
        <div className="flex items-center gap-2.5 mb-2.5">
          <PsychisLogo size={32} />
          <span className="font-display text-2xl font-bold tracking-tight text-[#221E1B]">
            PSYCHIS
          </span>
        </div>
        <p className="font-sans text-[13.5px] text-[#7A746E] max-w-[460px] leading-relaxed">
          Explore a question on an infinite canvas.
        </p>
      </div>

      {/* The Interactive Command & Search Bar */}
      <footer
        id="spark-terminal"
        onPointerDown={(e) => e.stopPropagation()}
        onMouseDown={(e) => e.stopPropagation()}
        onClick={() => inputRef.current?.focus()}
        className={`relative flex items-center w-full px-2.5 rounded-xl bg-[#0F121A] text-white border border-white/15 shadow-[0_6px_18px_rgba(0,0,0,0.16)] select-none pointer-events-auto cursor-text transition-all duration-500 ${
          isCentered
            ? 'h-14'
            : 'h-11'
        }`}
        role="search"
        aria-label="Spark search"
      >
        {/* Interactive Telemetry Indicator */}
        <button
          type="button"
          onPointerDown={(e) => e.stopPropagation()}
          onMouseDown={(e) => e.stopPropagation()}
          onClick={(e) => {
            e.stopPropagation();
            refreshTelemetry();
            if (onOpenSettings) onOpenSettings();
          }}
          className="flex items-center gap-2 font-mono text-[11px] text-white/70 border-r border-white/20 pr-2.5 mr-2.5 shrink-0 hover:text-white transition-colors cursor-pointer group"
          title="Click to configure AI Engine & API Keys"
          aria-label="AI telemetry status and settings"
        >
          <span
            className={`w-2 h-2 rounded-full transition-all duration-300 ${
              isGenerating ? 'animate-ping' : ''
            }`}
            style={{
              backgroundColor: isGenerating ? '#F59E0B' : telemetry.color,
              boxShadow: `0 0 8px ${isGenerating ? 'rgba(245, 158, 11, 0.9)' : telemetry.color}`,
            }}
            aria-hidden="true"
          />
          <span className="hidden sm:inline truncate max-w-[180px]">
            {isGenerating ? (
              <span className="text-amber-400 font-semibold animate-pulse">spark: synthesizing…</span>
            ) : (
              <>
                spark:{' '}
                <b
                  className="font-semibold group-hover:underline"
                  style={{ color: telemetry.color }}
                >
                  {telemetry.status === 'backend'
                    ? (telemetry.hasTavily ? 'online (Tavily + Server)' : 'online (server)')
                    : telemetry.status === 'groq'
                    ? (telemetry.hasTavily ? 'online (Tavily + Groq)' : 'online (Groq)')
                    : telemetry.status === 'direct'
                    ? 'online (Groq)'
                    : 'offline (synthesizer)'}
                </b>
              </>
            )}
          </span>
          <Sliders className="w-3 h-3 text-white/40 group-hover:text-white/80 transition-colors ml-0.5" />
        </button>

        {/* Terminal Input Form */}
        <form
          onSubmit={handleSubmit}
          onPointerDown={(e) => e.stopPropagation()}
          onMouseDown={(e) => e.stopPropagation()}
          onClick={(e) => {
            e.stopPropagation();
            inputRef.current?.focus();
          }}
          className="flex-1 min-w-0 flex items-center gap-2"
        >
          <label htmlFor="spark-input" className="sr-only">
            Research question
          </label>

          <input
            ref={inputRef}
            id="spark-input"
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onPointerDown={(e) => e.stopPropagation()}
            onMouseDown={(e) => e.stopPropagation()}
            placeholder={
              isCentered
                ? 'What would you like to explore?'
                : 'Ask a question or connect ideas…'
            }
            className={`flex-1 min-w-0 bg-transparent border-none outline-none text-white font-sans placeholder:text-white/60 select-text transition-all ${
              isCentered ? 'text-sm' : 'text-[13px]'
            }`}
            spellCheck={false}
            autoComplete="off"
            disabled={isGenerating}
          />

          {isGenerating && onCancelQuery ? (
            <div className="flex items-center gap-1.5 shrink-0">
              <div
                className={`bg-white/10 text-white/90 border border-white/15 rounded-xl font-mono flex items-center gap-1.5 shrink-0 ${
                  isCentered ? 'px-3 py-2 text-xs' : 'px-3 py-1.5 text-[11px]'
                }`}
              >
                <Sparkles className="w-3.5 h-3.5 text-amber-400 animate-spin" />
                <span>Thinking…</span>
              </div>
              <button
                type="button"
                onClick={onCancelQuery}
                title="Cancel generation (Esc)"
                className={`bg-red-500/20 hover:bg-red-500/30 text-red-300 border border-red-500/30 rounded-xl font-mono flex items-center gap-1 transition-all cursor-pointer ${
                  isCentered ? 'px-3 py-2 text-xs' : 'px-2.5 py-1.5 text-[11px]'
                }`}
              >
                <X className="w-3.5 h-3.5" />
                <span>Cancel [Esc]</span>
              </button>
            </div>
          ) : (
            <button
              id="spark-generate-btn"
              type="submit"
              disabled={isGenerating || !query.trim()}
              className={`bg-white-pure hover:bg-[#EAE8E4] disabled:opacity-50 disabled:hover:bg-white-pure text-[#1A1816] rounded-lg font-sans font-semibold flex items-center gap-1.5 transition-all duration-150 shrink-0 cursor-pointer disabled:cursor-default ${
                isCentered ? 'px-4 py-2 text-xs' : 'px-4 py-1.5 text-[11px]'
              }`}
              aria-label="Generate knowledge synthesis"
            >
              {isGenerating ? (
                <>
                  <Sparkles className="w-3.5 h-3.5 text-[#1A1816] animate-spin" />
                  <span>Thinking…</span>
                </>
              ) : (
                <>
                  <span>{isCentered ? 'Explore' : 'Generate'}</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </>
              )}
            </button>
          )}
        </form>
      </footer>
    </div>
  );
};
