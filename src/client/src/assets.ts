export interface GameAsset {
  path: string;
  size: number;
  sha256: string;
}

interface Manifest {
  defaultMap: string;
  shared: GameAsset[];
  maps: Record<string, GameAsset[]>;
}

export interface LiveRoom {
  map: string;
  instanceId: string | null;
}

const MAP_NAME = /^[a-z0-9_-]{1,64}$/;

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function isPathPart(part: string): boolean {
  return Boolean(part) && part !== '.' && part !== '..' &&
    !Array.from(part).some((char) => char < ' ' || char === '\u007f' || char === '\\' || char === ':');
}

function readAssets(value: unknown): GameAsset[] {
  if (!Array.isArray(value)) throw new Error('Invalid game asset list');
  return value.map((entry: unknown) => {
    if (!isRecord(entry)) throw new Error('Invalid game asset');
    const { path, sha256, size } = entry;
    if (typeof path !== 'string' || !/^(valve|cstrike)\//.test(path) ||
        !path.split('/').every(isPathPart) ||
        typeof sha256 !== 'string' || !/^[a-f0-9]{64}$/.test(sha256) ||
        typeof size !== 'number' || !Number.isSafeInteger(size) || size < 0 || size > 256 * 1024 * 1024) {
      throw new Error('Invalid game asset path, checksum, or size');
    }
    return { path, size, sha256 };
  });
}

export function parseManifest(value: unknown): Manifest {
  if (!isRecord(value) || value.version !== 1 || typeof value.defaultMap !== 'string' ||
      !MAP_NAME.test(value.defaultMap) || !isRecord(value.maps) || !Object.hasOwn(value.maps, value.defaultMap)) {
    throw new Error('Invalid game asset manifest');
  }
  const maps = Object.fromEntries(Object.entries(value.maps).map(([name, paths]) => {
    if (!MAP_NAME.test(name)) throw new Error('Invalid map name in game asset manifest');
    const assets = readAssets(paths);
    if (!assets.some((asset) => asset.path === `cstrike/maps/${name}.bsp`)) {
      throw new Error(`Map ${name} has no BSP in the game asset manifest`);
    }
    return [name, assets];
  }));
  return { defaultMap: value.defaultMap, shared: readAssets(value.shared), maps };
}

export function getAssetPaths(manifest: Manifest, requestedMap: string | null) {
  const map = requestedMap === null ? manifest.defaultMap : requestedMap.toLowerCase();
  if (!MAP_NAME.test(map) || !Object.hasOwn(manifest.maps, map)) {
    throw new Error(`Map ${map.slice(0, 64)} is unavailable in this room`);
  }
  const files = new Map<string, GameAsset>();
  for (const asset of [...manifest.shared, ...manifest.maps[map]]) files.set(asset.path, asset);
  return { map, files: [...files.values()] };
}

export function getRoomUrls(href: string) {
  const location = new URL(href);
  const room = new URL('./', location);
  const websocket = new URL('websocket', room);
  websocket.protocol = room.protocol === 'https:' ? 'wss:' : 'ws:';
  return {
    assets: new URL('game-assets/', room),
    state: new URL('room-state.json', room),
    websocket,
    map: location.searchParams.get('map'),
  };
}

export function readLiveRoom(value: unknown): LiveRoom | null {
  if (!isRecord(value) || value.online !== true || typeof value.map !== 'string') return null;
  const map = value.map.toLowerCase();
  if (!MAP_NAME.test(map)) return null;
  const instanceId = typeof value.instanceId === 'string' && value.instanceId ? value.instanceId : null;
  return { map, instanceId };
}

export function roomChanged(previous: LiveRoom, current: LiveRoom): boolean {
  return previous.map !== current.map || Boolean(previous.instanceId && current.instanceId &&
    previous.instanceId !== current.instanceId);
}
