import type { GameAsset } from './assets.ts';

const CHECKPOINT_SIZE = 256 * 1024;
const STALL_TIMEOUT = 30_000;

export interface AssetCache {
  read(key: string): Promise<Uint8Array<ArrayBuffer> | undefined>;
  write(key: string, value: Uint8Array<ArrayBuffer>): Promise<void>;
  remove(keys: string[]): Promise<void>;
}

interface TransferOptions {
  cache: AssetCache;
  fetcher?: typeof fetch;
  attempts?: number;
  signal?: AbortSignal;
  onBytes?: (bytes: number) => void;
}

class MissingAssetError extends Error {}

async function matches(asset: GameAsset, bytes: Uint8Array<ArrayBuffer>): Promise<boolean> {
  if (bytes.length !== asset.size) return false;
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  return Array.from(digest, (byte) => byte.toString(16).padStart(2, '0')).join('') === asset.sha256;
}

export async function downloadAsset(asset: GameAsset, url: URL, options: TransferOptions) {
  const { cache, fetcher = fetch, attempts = 3, signal, onBytes = () => {} } = options;
  const key = `cs16-asset:v1:${asset.sha256}`;
  const cached = await cache.read(key);
  if (cached && await matches(asset, cached)) {
    onBytes(asset.size);
    return cached;
  }
  if (cached) await cache.remove([key]);

  const bytes = new Uint8Array(asset.size);
  const checkpoints = Array.from({ length: Math.floor(asset.size / CHECKPOINT_SIZE) },
    (_, index) => `${key}:part:${index}`);
  let saved = 0;
  for (const checkpoint of checkpoints) {
    const part = await cache.read(checkpoint);
    if (part?.length !== CHECKPOINT_SIZE) break;
    bytes.set(part, saved);
    saved += CHECKPOINT_SIZE;
  }

  for (let attempt = 1; attempt <= attempts; attempt++) {
    signal?.throwIfAborted();
    onBytes(saved);
    const controller = new AbortController();
    const cancelRequest = () => controller.abort(signal?.reason);
    signal?.addEventListener('abort', cancelRequest, { once: true });
    let timer: ReturnType<typeof setTimeout> | undefined;
    let responseConsumed = false;
    const restartTimer = () => {
      clearTimeout(timer);
      timer = setTimeout(() => controller.abort(new Error('Asset transfer stalled')), STALL_TIMEOUT);
    };

    try {
      if (saved < asset.size) {
        restartTimer();
        const response = await fetcher(url, {
          cache: 'no-store',
          headers: saved ? { Range: `bytes=${saved}-` } : undefined,
          signal: controller.signal,
        });
        if (response.status === 404 || response.status === 403) {
          throw new MissingAssetError(`File unavailable (HTTP ${response.status})`);
        }
        if (response.status === 416) {
          saved = 0;
          await cache.remove(checkpoints);
          throw new Error('Server rejected the saved transfer range');
        }
        if (response.status === 200) {
          saved = 0;
          onBytes(saved);
        } else if (response.status !== 206 ||
                   response.headers.get('Content-Range') !== `bytes ${saved}-${asset.size - 1}/${asset.size}`) {
          throw new Error(`Unexpected asset response (HTTP ${response.status})`);
        }
        if (!response.body) throw new Error('Missing asset response body');

        let received = saved;
        const reader = response.body.getReader();
        while (true) {
          restartTimer();
          const { done, value } = await reader.read();
          clearTimeout(timer);
          if (done) break;
          if (received + value.length > asset.size) throw new Error('Asset response exceeds expected size');
          bytes.set(value, received);
          received += value.length;
          while (saved + CHECKPOINT_SIZE <= received) {
            const next = saved + CHECKPOINT_SIZE;
            await cache.write(checkpoints[saved / CHECKPOINT_SIZE], bytes.slice(saved, next));
            saved = next;
          }
          onBytes(received);
        }
        responseConsumed = true;
        if (received !== asset.size) throw new Error('Asset transfer was interrupted');
      }

      if (!await matches(asset, bytes)) {
        saved = 0;
        await cache.remove(checkpoints);
        throw new Error('Asset failed SHA-256 verification');
      }
      await cache.write(key, bytes);
      await cache.remove(checkpoints);
      onBytes(asset.size);
      return bytes;
    } catch (error) {
      signal?.throwIfAborted();
      if (attempt === attempts || error instanceof MissingAssetError) {
        throw new Error(`${asset.path}: ${error instanceof Error ? error.message : String(error)}`);
      }
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener('abort', cancelRequest);
      if (!responseConsumed) controller.abort();
    }
    await new Promise((resolve) => setTimeout(resolve, 250 * attempt));
  }
  throw new Error('Asset transfer attempts exhausted');
}
