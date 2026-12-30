"""Install the supplied emoji and sound assets into the topaz product at sync time."""
from pathlib import Path
import shutil
import subprocess
import sys

CI = Path(__file__).resolve().parent
PACK = CI.parent / "Sound_And_Emoji_IOS-V2.0.62"
FONT = PACK / "system/fonts/NotoColorEmoji.ttf"
AUDIO = PACK / "system/media/audio"
DEST = Path("vendor/topazmedia")
DEFAULTS = {
    "ro.config.ringtone": "ringtones/IOSDefaultRingtone.ogg",
    "ro.config.notification_sound": "notifications/IOSDefaultMessageNotification.ogg",
    "ro.config.alarm_alert": "alarms/IOSDefaultAlarm.ogg",
}


def sounds():
    # Android's SettingsProvider uses uppercase Dock and Undock on case-sensitive /product.
    aliases = {"dock.ogg": "Dock.ogg", "undock.ogg": "Undock.ogg"}
    files = {}
    for folder, count in (("ui", 27), ("alarms", 3), ("notifications", 7), ("ringtones", 3)):
        for path in sorted((AUDIO / folder).glob("*.ogg")):
            name = aliases.get(path.name, path.name)
            files[f"{folder}/{name}"] = path
        if sum(key.startswith(folder + "/") for key in files) != count:
            raise ValueError(f"Incomplete sound pack: {folder}")
    if not set(DEFAULTS.values()).issubset(files):
        raise ValueError("Missing default sound")
    return files


def prepare():
    files = sounds()
    patch = CI / "ios-media.patch"
    if subprocess.run(["git", "apply", "--reverse", "--check", patch],
                      stderr=subprocess.DEVNULL).returncode:
        subprocess.run(["git", "apply", patch], check=True)

    # Keep Android's primary font module name, font chain and flag fallback.
    shutil.copyfile(FONT, "external/noto-fonts/emoji-compat/TopazEmoji.ttf")
    DEST.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PACK / "LICENSE", DEST / "LICENSE")
    sources = {}
    for name, path in files.items():
        dest = DEST / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
        sources[name] = dest

    # No equivalents in the pack. Keep the platform's timer and NFC cues.
    stock = Path("frameworks/base/data/sounds")
    sources["alarms/Timer.ogg"] = stock / "alarms/material/ogg/Timer.ogg"
    for cue in ("Failure", "Initiated", "Success", "TransferComplete", "TransferInitiated"):
        sources[f"ui/NFC{cue}.ogg"] = stock / f"effects/ogg/NFC{cue}.ogg"

    with (DEST / "media.mk").open("w") as out:
        for name, source in sources.items():
            out.write(f"PRODUCT_COPY_FILES += {source}:$(TARGET_COPY_OUT_PRODUCT)/media/audio/{name}\n")
        out.write(f"PRODUCT_COPY_FILES += {DEST}/LICENSE:$(TARGET_COPY_OUT_PRODUCT)/etc/topaz-media-license.txt\n")
    print(f"Configured topaz emoji font and {len(files)} supplied sounds")


def verify(output):
    product = output / "product"
    subprocess.run(["cmp", FONT, output / "system/fonts/NotoColorEmoji.ttf"], check=True)
    for name, source in sounds().items():
        subprocess.run(["cmp", source, product / "media/audio" / name], check=True)
    props = product / "etc/build.prop"
    if not props.is_file():
        props = product / "build.prop"
    lines = props.read_text().splitlines()
    for key, name in DEFAULTS.items():
        if f"{key}={Path(name).name}" not in lines:
            raise ValueError(f"Incorrect {key} in {props}")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        prepare()
    elif len(sys.argv) == 3 and sys.argv[1] == "--verify":
        verify(Path(sys.argv[2]))
    else:
        raise SystemExit("usage: ios_media.py [--verify PRODUCT_OUT]")
