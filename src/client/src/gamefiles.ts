import { createStore, delMany, get, set } from 'idb-keyval';
import { getAssetPaths, parseManifest, type GameAsset } from './assets';
import { downloadAsset, type AssetCache } from './asset-transfer';

const CONCURRENT_TRANSFERS = 8;
const networkCache = createStore('cs16-assets', 'files');

interface LoadProgress {
  map: string;
  bytes: number;
  totalBytes: number;
  files: number;
  totalFiles: number;
}

export async function getGameFiles(
  base: URL,
  requestedMap: string | null,
  mount: (asset: GameAsset, bytes: Uint8Array<ArrayBuffer>) => void,
  onProgress: (progress: LoadProgress) => void,
  onCacheUnavailable: () => void,
): Promise<string> {
  if (!globalThis.crypto?.subtle) throw new Error('Game assets require HTTPS or localhost for verification');
  const response = await fetch(new URL('manifest.json', base), {
    cache: 'no-store',
    signal: AbortSignal.timeout(30_000),
  });
  if (!response.ok) throw new Error(`Could not load the game asset manifest (HTTP ${response.status})`);
  const { map, files } = getAssetPaths(parseManifest(await response.json()), requestedMap);

  const byContent = new Map<string, GameAsset[]>();
  for (const asset of files) {
    const aliases = byContent.get(asset.sha256);
    if (aliases) {
      if (aliases[0].size !== asset.size) throw new Error('Conflicting sizes for the same asset checksum');
      aliases.push(asset);
    } else {
      byContent.set(asset.sha256, [asset]);
    }
  }
  const transfers = Array.from(byContent.values()).sort(([a], [b]) => b.size - a.size);
  const progress = {
    map,
    bytes: 0,
    totalBytes: transfers.reduce((size, [asset]) => size + asset.size, 0),
    files: 0,
    totalFiles: files.length,
  };
  const cancel = new AbortController();
  let warned = false;
  const cacheError = (): undefined => {
    if (!warned) onCacheUnavailable();
    warned = true;
    return undefined;
  };
  const cache: AssetCache = {
    read: (key) => get<Uint8Array<ArrayBuffer>>(key, networkCache).catch(cacheError),
    write: (key, value) => set(key, value, networkCache).catch(cacheError),
    remove: (keys) => keys.length ? delMany(keys, networkCache).catch(cacheError) : Promise.resolve(),
  };
  let next = 0;
  let failure: unknown;
  onProgress(progress);

  await Promise.all(Array.from({ length: Math.min(CONCURRENT_TRANSFERS, transfers.length) }, async () => {
    try {
      while (!cancel.signal.aborted && next < transfers.length) {
        const aliases = transfers[next++];
        const asset = aliases[0];
        let accounted = 0;
        const bytes = await downloadAsset(asset, new URL(`files/${asset.sha256}`, base), {
          cache,
          signal: cancel.signal,
          onBytes: (value) => {
            progress.bytes += value - accounted;
            accounted = value;
            onProgress(progress);
          },
        });
        for (const alias of aliases) mount(alias, bytes);
        progress.files += aliases.length;
        onProgress(progress);
      }
    } catch (error) {
      if (!cancel.signal.aborted) {
        failure = error;
        cancel.abort();
      }
    }
  }));
  if (failure) throw failure;
  return map;
}
