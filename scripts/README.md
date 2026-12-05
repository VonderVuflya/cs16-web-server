# Game asset build

Generate the client asset store from the original ZIP or an extracted directory containing `valve/` and `cstrike/`.

```sh
python3 scripts/game-assets.py /path/to/gamefiles.zip src/client/public/game-assets
```

The store contains `manifest.json` and immutable `files/<sha256>` objects. Serve it at `game-assets/` relative to the game page. Serve the manifest without a stale cache and allow HTTP byte ranges on the objects. The page uses `?map=...` when there is no live room state. For a routed room, keep the page URL's trailing slash and serve `websocket` and `room-state.json` under the same prefix.

To prepare a room store that includes uploaded GoldSrc maps, use a flat directory of `.bsp` and optional `.res` files. Supply extra resources under `valve/` or `cstrike/` via `--custom-content` if the maps require them.

```sh
python3 scripts/game-assets.py /path/to/stock/game-assets /path/to/room/game-assets \
  --custom-maps /path/to/room/maps --default-map de_custom
```

The default Dockerfile target uses the pinned upstream server binary, archive and game modules. Use `--target source-runtime` to rebuild the native server when its upstream Go and Xash repositories are accessible. To build the browser client locally, extract the image's `/xashds/public/assets` directory, then run `sh scripts/install-client-libs.sh /path/to/extracted/assets src/client/src/client-libs`, `npm ci`, and `npm run build`. `npm test` covers the client and manifest generator.
