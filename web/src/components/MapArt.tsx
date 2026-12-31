import { useEffect, useState } from 'react';

function cleanKey(mapKey: string | null | undefined): string {
  return (mapKey ?? '').trim();
}

function cleanLabel(mapName: string | null | undefined): string {
  const label = (mapName ?? '').trim();
  return label || 'CS2';
}

function firstLetter(label: string): string {
  return Array.from(label.trim())[0]?.toUpperCase() ?? '?';
}

interface MapThumbProps {
  mapKey: string | null | undefined;
  mapName?: string | null;
  className?: string;
}

/**
 * 16:9 map thumbnail with an icon overlaid in the bottom-left corner.
 * If the asset does not exist, shows a gradient + map name and a badge with the initial.
 */
export function MapThumb({ mapKey, mapName, className }: MapThumbProps) {
  const [shotFailed, setShotFailed] = useState(false);
  const [iconFailed, setIconFailed] = useState(false);
  const key = cleanKey(mapKey);
  const label = cleanLabel(mapName);

  useEffect(() => {
    setShotFailed(false);
    setIconFailed(false);
  }, [key]);

  return (
    <div className={`thumb${className ? ` ${className}` : ''}`} aria-hidden="true">
      {key && !shotFailed ? (
        <img
          className="shot"
          src={`/maps/thumb/${encodeURIComponent(key)}.webp`}
          alt=""
          draggable={false}
          onError={() => setShotFailed(true)}
        />
      ) : (
        <span className="thumb-fallback">
          <span>{label}</span>
        </span>
      )}
      {key && !iconFailed ? (
        <img
          className="mic"
          src={`/maps/icon/${encodeURIComponent(key)}.webp`}
          alt=""
          draggable={false}
          onError={() => setIconFailed(true)}
        />
      ) : (
        <span className="mic mic-fallback">{firstLetter(label)}</span>
      )}
    </div>
  );
}

interface MapHeroBgProps {
  mapKey: string | null | undefined;
  mapName?: string | null;
}

/** Hero background image (right side, 62%) with a gradient fallback. */
export function MapHeroBg({ mapKey, mapName }: MapHeroBgProps) {
  const [failed, setFailed] = useState(false);
  const key = cleanKey(mapKey);
  const label = cleanLabel(mapName);

  useEffect(() => {
    setFailed(false);
  }, [key]);

  if (!key || failed) {
    return (
      <div className="bg bg-fallback" aria-hidden="true">
        <span>{label}</span>
      </div>
    );
  }
  return (
    <img
      className="bg"
      src={`/maps/thumb/${encodeURIComponent(key)}.webp`}
      alt=""
      draggable={false}
      onError={() => setFailed(true)}
    />
  );
}

interface MapIconProps {
  mapKey: string | null | undefined;
  mapName?: string | null;
  size?: number;
}

/** 64×64 map icon for the hero header, with a colored badge fallback. */
export function MapIcon({ mapKey, mapName, size = 30 }: MapIconProps) {
  const [failed, setFailed] = useState(false);
  const key = cleanKey(mapKey);
  const label = cleanLabel(mapName);

  useEffect(() => {
    setFailed(false);
  }, [key]);

  if (!key || failed) {
    return (
      <span className="mapic mapic-fallback" style={{ width: size, height: size }} aria-hidden="true">
        {firstLetter(label)}
      </span>
    );
  }
  return (
    <img
      className="mapic"
      src={`/maps/icon/${encodeURIComponent(key)}.webp`}
      alt=""
      width={size}
      height={size}
      draggable={false}
      onError={() => setFailed(true)}
    />
  );
}
