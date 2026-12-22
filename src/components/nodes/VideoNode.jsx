import React, { useState, useEffect, useRef, useCallback } from 'react';
import { SmartGlassPanel } from '../ui/SmartGlassPanel';
import { CardMetadata } from './CardMetadata';
import {
  Play,
  Maximize2,
  Minimize2,
  RotateCcw,
} from 'lucide-react';
import { searchWebVideos } from '../../utils/visualSearchEngine';

export const VideoNode = ({
  node,
  isSelected,
  isAnticipating = false,
  isDragging,
  isLinkSelected = false,
  isLinkShaking = false,
  onPointerDown,
  onPointerUp,
  onPointerEnter,
  onPointerLeave,
  onClick,
  onInspect,
  onSpecificProbe,
}) => {
  const data = node.data || {};
  const videoData = data.videoData || {};
  const videoId = videoData.videoId || (videoData.url?.match(/(?:youtube\.com\/(?:watch\?v=|shorts\/)|youtu\.be\/)([^&?/#\s]{11})/i)?.[1]) || null;
  const platform = videoData.platform || (videoId ? 'youtube' : 'web');
  const platformLabel = platform.toLowerCase() === 'youtube' ? 'YouTube' : platform === 'web' ? 'Video' : platform;
  const thumbnail = videoData.thumbnail || (videoId ? `https://i.ytimg.com/vi/${videoId}/hqdefault.jpg` : (data.primaryPhoto?.url || data.photos?.[0]?.url || ''));

  // Auto-resolve video if videoId missing
  const [resolvedVideoId, setResolvedVideoId] = useState(videoId);
  const [resolvedThumbnail, setResolvedThumbnail] = useState(thumbnail);

  useEffect(() => {
    if (!resolvedVideoId) {
      const q = videoData.videoQuery || data.videoQuery || data.title || '';
      if (q) {
        searchWebVideos(q).then((vids) => {
          if (Array.isArray(vids) && vids.length > 0) {
            const first = vids[0];
            if (first.videoId) {
              setResolvedVideoId(first.videoId);
              node.data.videoData = { ...(node.data.videoData || {}), ...first };
            }
            if (first.thumbnail) {
              setResolvedThumbnail(first.thumbnail);
            }
          }
        }).catch(() => {});
      }
    }
  }, [resolvedVideoId, videoData.videoQuery, data.videoQuery, data.title, node.data]);

  const effectiveVideoId = resolvedVideoId || videoId;
  const effectiveThumbnail = resolvedThumbnail || thumbnail || (effectiveVideoId ? `https://i.ytimg.com/vi/${effectiveVideoId}/hqdefault.jpg` : '');

  // Playback & Interaction States
  const [isPlaying, setIsPlaying] = useState(false);
  const [showPreviewCover, setShowPreviewCover] = useState(true);
  const [showControls, setShowControls] = useState(true);
  const [currentTime, setCurrentTime] = useState(data.savedTimestamp || 0);
  const [duration, setDuration] = useState(0);
  const [isTheater, setIsTheater] = useState(false);

  // References for timers & iframe
  const idleTimerRef = useRef(null);
  const playbackIntervalRef = useRef(null);
  const iframeRef = useRef(null);
  const videoElementRef = useRef(null);
  const savedTimeRef = useRef(data.savedTimestamp || 0);

  // Sync saved time ref
  useEffect(() => {
    savedTimeRef.current = currentTime;
    node.data.savedTimestamp = currentTime;
  }, [currentTime, node.data]);

  // Format seconds -> M:SS
  const formatTime = (secs) => {
    if (!secs || isNaN(secs)) return '0:00';
    const m = Math.floor(secs / 60);
    const s = Math.floor(secs % 60);
    return `${m}:${s < 10 ? '0' : ''}${s}`;
  };

  // Reset 30-Second Inactivity / Unwatched Preview Timer
  const resetIdleTimer = useCallback(() => {
    if (idleTimerRef.current) {
      clearTimeout(idleTimerRef.current);
    }
    // Only arm idle timer if video is paused or idle
    if (!isPlaying && !showPreviewCover) {
      idleTimerRef.current = setTimeout(() => {
        // Revert to preview thumbnail as if unwatched, preserving timestamp
        setShowPreviewCover(true);
      }, 30000);
    }
  }, [isPlaying, showPreviewCover]);

  // Reset timer on user interaction
  const handleUserActivity = useCallback(() => {
    setShowControls(true);
    resetIdleTimer();
  }, [resetIdleTimer]);

  useEffect(() => {
    resetIdleTimer();
    return () => {
      if (idleTimerRef.current) clearTimeout(idleTimerRef.current);
    };
  }, [resetIdleTimer, isPlaying]);

  // Handle Play / Resume from saved timestamp
  const handleStartPlay = (e) => {
    e?.stopPropagation?.();
    setShowPreviewCover(false);
    setIsPlaying(true);
    resetIdleTimer();
  };



  // Toggle Theater Mode
  const handleToggleTheater = (e) => {
    e.stopPropagation();
    setIsTheater((prev) => !prev);
  };

  // Density & layout classes
  const density = data.layout?.density || 'comfortable';
  const descClampClass =
    density === 'compact' ? 'line-clamp-3' : 'break-words';

  const nodeWidth = isTheater ? 780 : (data.layout?.width || 420);

  return (
    <SmartGlassPanel
      nodeId={node.id}
      isSelected={isSelected}
      isAnticipating={isAnticipating}
      isDragging={isDragging}
      isLinkSelected={isLinkSelected}
      isLinkShaking={isLinkShaking}
      onPointerDown={onPointerDown}
      onPointerUp={onPointerUp}
      onPointerEnter={onPointerEnter}
      onPointerLeave={onPointerLeave}
      onClick={onClick}
      style={{
        left: `${node.position?.x ?? 0}px`,
        top: `${node.position?.y ?? 0}px`,
        width: `${nodeWidth}px`,
        zIndex: isTheater ? 50 : undefined,
        transition: 'width 0.3s cubic-bezier(0.16, 1, 0.3, 1), box-shadow 0.25s ease',
      }}
      className={`border border-grey-medium/80 ${node.data?.justMaterialized ? 'animate-materialize' : ''} ${isTheater ? 'shadow-[0_20px_50px_rgba(0,0,0,0.25)] ring-1 ring-amber-500/30' : ''}`}
    >
      {/* 1. TOP VIDEO VIEWPORT (Strictly on Top) */}
      <div
        className="-mx-4 -mt-4 mb-3.5 relative bg-[#0C0D10] border-b border-[#22242B] overflow-hidden select-none group/player"
        onMouseMove={handleUserActivity}
        onMouseEnter={() => setShowControls(true)}
        onMouseLeave={() => isPlaying && setShowControls(false)}
      >
        <div className="w-full aspect-video min-h-[190px] relative bg-black overflow-hidden">
          {/* A. Cover Thumbnail Mode (Default or when paused/idle 30s) */}
          {showPreviewCover ? (
            <button
              type="button"
              data-interactive="true"
              onPointerDown={(e) => e.stopPropagation()}
              onClick={handleStartPlay}
              className="absolute inset-0 w-full h-full cursor-pointer relative group/cover p-0 border-0 bg-transparent block text-left focus:outline-none"
              title={currentTime > 0 ? `Resume from ${formatTime(currentTime)}` : 'Click to play video'}
            >
              <img
                src={effectiveThumbnail}
                alt={videoData.title || data.title}
                className="w-full h-full object-cover group-hover/cover:scale-102 transition-transform duration-500 pointer-events-none"
                onError={(e) => {
                  e.target.src = 'https://images.unsplash.com/photo-1547592180-85f173990554?q=80&w=800&auto=format&fit=crop';
                }}
              />
              <div className="absolute inset-0 bg-gradient-to-t from-black/80 via-black/30 to-black/20 group-hover/cover:from-black/70 transition-colors pointer-events-none" />

              {/* Center Play Beacon */}
              <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
                <div className="w-13 h-13 rounded-full bg-white/90 group-hover/cover:bg-white text-black flex items-center justify-center shadow-[0_8px_25px_rgba(0,0,0,0.4)] transition-all group-hover/cover:scale-110 active:scale-95">
                  <Play className="w-6 h-6 fill-current ml-0.5 text-black" />
                </div>
              </div>

              {/* Top Source Badge */}
              <div className="absolute top-2.5 left-2.5 flex items-center gap-1.5 pointer-events-none">
                <span className="font-sans text-[10px] font-medium bg-black/65 text-white px-2 py-0.5 rounded">
                  {platformLabel}
                </span>
                {videoData.duration && (
                  <span className="font-sans text-[10px] bg-black/65 text-white/85 px-1.5 py-0.5 rounded tabular-nums">
                    {videoData.duration}
                  </span>
                )}
              </div>

              {/* Bottom Resume Timestamp Indicator */}
              {currentTime > 0 && (
                <div className="absolute bottom-2.5 left-2.5 flex items-center gap-1 bg-amber-500/90 text-black px-2 py-0.5 rounded text-[9px] font-mono font-bold shadow-xs pointer-events-none">
                  <RotateCcw className="w-3 h-3" />
                  Resume from {formatTime(currentTime)}
                </div>
              )}
            </button>
          ) : (
            /* B. Active Fast In-Built Video Wrapper */
            <div
              data-interactive="true"
              onPointerDown={(e) => e.stopPropagation()}
              className="absolute inset-0 w-full h-full overflow-hidden"
            >
              {effectiveVideoId ? (
                <iframe
                  ref={iframeRef}
                  src={`https://www.youtube.com/embed/${effectiveVideoId}?autoplay=1&enablejsapi=1&rel=0&playsinline=1`}
                  title={data.title || 'Video'}
                  className="w-full h-full border-0 pointer-events-auto block"
                  referrerPolicy="strict-origin-when-cross-origin"
                  allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                  allowFullScreen
                />
              ) : videoData.url && videoData.url.endsWith('.mp4') ? (
                <video
                  ref={videoElementRef}
                  src={videoData.url}
                  autoPlay
                  controls
                  className="w-full h-full object-contain"
                  onTimeUpdate={(e) => {
                    setCurrentTime(e.target.currentTime);
                    if (e.target.duration) setDuration(e.target.duration);
                  }}
                />
              ) : (
                <div className="w-full h-full flex flex-col items-center justify-center p-4 text-center bg-black">
                  <span className="text-white text-xs mb-2">{videoData.title || data.title || 'Video Stream'}</span>
                </div>
              )}
            </div>
          )}

          {/* Top-Right Theater Mode Toggle (Available in both cover and playing mode) */}
          <div className="absolute top-2.5 right-2.5 z-20 pointer-events-auto">
            <button
              type="button"
              data-interactive="true"
              onPointerDown={(e) => e.stopPropagation()}
              onClick={handleToggleTheater}
              className="w-7 h-7 rounded-md bg-black/65 hover:bg-black/85 text-white flex items-center justify-center transition-colors cursor-pointer"
              title={isTheater ? 'Restore video size' : 'Expand video'}
              aria-label={isTheater ? 'Restore video size' : 'Expand video'}
              aria-pressed={isTheater}
            >
              {isTheater ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
            </button>
          </div>
        </div>
      </div>

      {/* 2. HEADER & METADATA */}
      <CardMetadata category={data.category} status={data.status} fallbackCategory="Video" />

      {/* 3. TITLE */}
      <h3 className="font-display text-[13.5px] font-semibold text-text-primary mb-1.5 leading-snug line-clamp-2">
        {data.title || 'Practical Video Demonstration'}
      </h3>

      {/* 4. SYNTHESIS DOSSIER */}
      <p className={`text-[10px] text-text-secondary leading-[1.5] mb-3 ${descClampClass}`}>
        {data.description || data.detailedSynthesis || 'Step-by-step practical procedural demonstration and audiovisual analysis.'}
      </p>

      {/* 6. FOOTER */}
      <div className="pt-2 border-t border-grey-medium/60 flex items-center justify-between gap-3 text-text-secondary font-sans text-[10px]">
        <span className="min-w-0 truncate" title={data.source || platformLabel}>{data.source || platformLabel}</span>
        <button
          type="button"
          data-interactive="true"
          onPointerDown={(e) => e.stopPropagation()}
          onClick={(e) => {
            e.stopPropagation();
            onInspect?.(node.id);
          }}
          className="shrink-0 text-text-primary font-medium hover:underline cursor-pointer transition-colors"
        >
          Details
        </button>
      </div>
    </SmartGlassPanel>
  );
};
