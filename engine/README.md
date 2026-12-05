# Dedicated engine build

Run from the repository root with Docker Buildx. The builder runs on Linux amd64 and cross-links the engine for Linux i386.

```sh
engine_out=$(mktemp -d)
docker buildx build --platform linux/386 -f engine/Dockerfile \
  --output "type=local,dest=$engine_out" .
docker buildx build --load --platform linux/386 -f runtime/Dockerfile \
  --build-context "engine=$engine_out" --build-context "deps=$deps" \
  -t cs16-room:local runtime
```

`deps` points to the prepared [room plugin dependencies](../runtime/README.md). The engine build exports `xash` and its matching `filesystem_stdio.so`. The room image gets its other runtime files from the pinned upstream image. The root `Dockerfile` builds the same native files for the standalone image.

The source build pins the Xash revision and verifies the Go wrapper and libbacktrace archive checksums. The native patch releases the backing buffer and the two descriptor arrays once. Fragment pointers borrow bytes from either the backing buffer or the caller. The Go wrapper passes a view to the synchronous callback, and the pinned Pion SCTP packetizer copies the bytes before it queues them. The build checks ownership in the source, then runs the patched function in an i386 unit test for ordinary sends and partial allocation failures.
