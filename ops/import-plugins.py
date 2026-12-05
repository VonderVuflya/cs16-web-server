"""Import the release-only plugin snapshot into an isolated build context."""

import hashlib
from pathlib import Path
import re
import shutil
import sys
import tarfile
import tempfile


RELEASE_FILES = re.compile(
    r"addons/(?:metamod/metamod_i386\.so|amxmodx/(?:"
    r"dlls/amxmodx_mm_i386\.so|modules/[a-z0-9_]+_i386\.so|"
    r"plugins/[a-z0-9_]+\.amxx|data/csstats\.amxx|"
    r"data/(?:lang|gamedata)/(?:[a-zA-Z0-9_.-]+/)*[a-zA-Z0-9_.-]+\.txt|"
    r"scripting/(?:amxxpc|amxxpc32\.so|include/[a-zA-Z0-9_]+\.inc)))"
)


def load(archive, target):
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        staging = Path(temp) / "plugins"
        binary_hashes = []
        seen = set()
        with tarfile.open(archive, "r:") as snapshot:
            for entry in snapshot:
                path = Path(entry.name)
                if (not entry.isfile() or not RELEASE_FILES.fullmatch(entry.name)
                        or ".." in path.parts or path in seen):
                    raise ValueError(f"Unexpected plugin artifact: {entry.name}")
                seen.add(path)
                destination = staging / path
                destination.parent.mkdir(parents=True, exist_ok=True)
                with snapshot.extractfile(entry) as source, destination.open("wb") as output:
                    shutil.copyfileobj(source, output)
                destination.chmod(0o755 if entry.mode & 0o111 else 0o644)
                if path.suffix == ".so":
                    checksum = hashlib.sha256(destination.read_bytes()).hexdigest()
                    binary_hashes.append(f"{checksum}  {path.as_posix()}")

        required = ("addons/metamod/metamod_i386.so", "addons/amxmodx/dlls/amxmodx_mm_i386.so")
        if any(Path(name) not in seen for name in required):
            raise ValueError("The snapshot is missing a required i386 plugin")
        if target.exists():
            backup = Path(temp) / "previous"
            target.rename(backup)
            try:
                staging.rename(target)
            except OSError:
                backup.rename(target)
                raise
        else:
            staging.rename(target)

    print(f"Imported {len(seen)} allowlisted files into {target}")
    print("\n".join(sorted(binary_hashes)))


if __name__ == "__main__":
    load(Path(sys.argv[1]), Path(sys.argv[2]))
