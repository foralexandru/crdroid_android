"""Preserve unchanged patch inputs across Actions jobs that restore Ninja outputs."""
import hashlib
import json
import os
from pathlib import Path

from apply_topaz import CI, DEVICE, DEST, MICROG
from ios_media import DEST as MEDIA

# state.sh normalizes checkout times before the patches run. Its out-meta archive
# carries this index together with the Ninja state that used these exact inputs.
INDEX = Path("out/.topaz-inputs.json")


def patched_paths():
    yield MICROG
    yield Path("system/core/rootdir/init.rc")
    yield Path("external/noto-fonts/emoji-compat/TopazEmoji.ttf")
    yield Path("frameworks/base/services/core/java/com/android/server/TopazPedometerService.java")
    yield Path("frameworks/base/core/res/res/drawable/ic_topaz_steps.xml")
    yield Path("frameworks/base/core/res/res/values/topaz_pedometer.xml")
    yield Path("packages/apps/crDroidSettings/res/values/topaz_pedometer.xml")
    for patch in CI.glob("*.patch"):
        for line in patch.read_text().splitlines():
            if line.startswith("+++ b/"):
                yield Path(line[6:])
    for name in ("BoardConfig.mk", "device.mk", "configs/wifi/WCNSS_qcom_cfg.ini",
                 "rootdir/etc/fstab.zram", "rootdir/etc/init.qcom.rc", "rootdir/etc/init.target.rc"):
        yield DEVICE / name
    yield from (DEVICE / "rootdir/bin").glob("*post_boot*.sh")
    yield from (DEVICE / "configs/properties").glob("*.prop")
    for folder in (DEST, MEDIA):
        yield from folder.rglob("*")


def main():
    old = json.loads(INDEX.read_text()) if INDEX.exists() else {}
    current = {}
    reused = 0
    for path in sorted(set(patched_paths())):
        if path.is_symlink() or not path.is_file():
            continue
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        stat = path.stat()
        prior = old.get(str(path))
        if prior and prior[0] == digest and prior[1] == stat.st_mode:
            os.utime(path, ns=(stat.st_atime_ns, prior[2]))
            reused += 1
        else:
            # A changed or newly tracked file may still have the normalized checkout time.
            path.touch()
        current[str(path)] = [digest, stat.st_mode, path.stat().st_mtime_ns]
    # A removed patch can leave the original checkout file older than a cached
    # object compiled from the modified version. Invalidate that object once.
    for name in old.keys() - current.keys():
        path = Path(name)
        if (not path.is_absolute() and ".." not in path.parts
                and path.resolve() == Path.cwd() / path and path.is_file()):
            path.touch()
    INDEX.parent.mkdir(exist_ok=True)
    temporary = INDEX.with_suffix(".tmp")
    temporary.write_text(json.dumps(current, sort_keys=True))
    temporary.replace(INDEX)
    print(f"Restored timestamps for {reused} of {len(current)} topaz inputs")


if __name__ == "__main__":
    main()
