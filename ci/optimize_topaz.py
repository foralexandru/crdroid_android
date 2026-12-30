"""Apply the 4 GB topaz profile to the synced tree, including on CI retries."""
from pathlib import Path
import re
import shutil
import subprocess
import zlib

from apply_topaz import CI, DEVICE


def edit(relative, changes):
    path = DEVICE / relative
    source = path.read_text()
    for old, new in changes:
        if old in source:
            source = source.replace(old, new)
        elif not new or new not in source:
            raise ValueError(f"{path}: review changed device configuration: {old}")
    if source != path.read_text():
        path.write_text(source)


def configure_mglru():
    # Inspect the actual boot kernel. Only platform init can write this sysfs node.
    kernel = DEVICE.with_name("topaz-kernel") / "kernel"
    _, marker, data = kernel.read_bytes().partition(b"IKCFG_ST")
    config = zlib.decompress(data, 31).splitlines() if marker else []
    path = Path("system/core/rootdir/init.rc")
    source = path.read_text()
    command = ("    # Topaz kernel supports MGLRU but defaults it off.\n"
               "    write /sys/kernel/mm/lru_gen/enabled y\n")
    source = source.replace(command, "")
    if b"CONFIG_LRU_GEN=y" in config and b"CONFIG_LRU_GEN_ENABLED=y" not in config:
        anchor = "on init\n    sysclktz 0\n"
        if source.count(anchor) != 1:
            raise ValueError(f"{path}: review platform init before enabling MGLRU")
        source = source.replace(anchor, anchor + command)
    if source != path.read_text():
        path.write_text(source)


def memory():
    configure_mglru()
    edit("device.mk", [("phone-xhdpi-6144-dalvik-heap.mk", "phone-xhdpi-4096-dalvik-heap.mk")])
    edit("rootdir/etc/fstab.zram", [("zramsize=50%", "zramsize=60%")])
    edit("rootdir/etc/init.qcom.rc", [
        ("# ZRAM\non property:sys.boot_completed=1", "# ZRAM\non boot"),
        ("lzo-rle", "lz4"),
    ])
    edit("rootdir/etc/init.target.rc", [("vm/swappiness 60", "vm/swappiness 110")])

    # The Qualcomm scripts can otherwise format zram0 a second time or race
    # swapon_all. Leave memory cgroup policy and unrelated tuning intact.
    for name in ("init.qcom.post_boot.sh", "init.kernel.post_boot-bengal.sh",
                 "init.kernel.post_boot-bengal-iot.sh"):
        path = DEVICE / "rootdir/bin" / name
        source = path.read_text()
        source, count = re.subn(
            r"(?ms)^function configure_zram_parameters\(\) \{\n.*?^\}$",
            "function configure_zram_parameters() {\n"
            "    # init.qcom.rc owns zram0 via fstab.zram.\n    return 0\n}",
            source)
        if count != 1 or "/sys/block/zram0/disksize" in source:
            raise ValueError(f"{path}: unexpected ZRAM setup")
        source = re.sub(r"echo (50|100) > /proc/sys/vm/swappiness",
                        "echo 110 > /proc/sys/vm/swappiness", source)
        source = source.replace("Set swappiness to 100", "Set swappiness to 110")
        if source != path.read_text():
            path.write_text(source)


def properties():
    for partition in ("system", "product"):
        path = DEVICE / f"configs/properties/{partition}.prop"
        source = path.read_text()
        cleaned = "".join(line for line in source.splitlines(keepends=True)
                          if "iorap" not in line.lower()
                          and not line.startswith("ro.lmk.kill_timeout_ms="))
        if cleaned != source:
            path.write_text(cleaned)
    edit("configs/properties/system.prop", [
        ("persist.vendor.ssr.enable_ramdumps=1", "persist.vendor.ssr.enable_ramdumps=0"),
    ])
    edit("configs/wifi/WCNSS_qcom_cfg.ini", [
        ("gEnablefwlog=1", "gEnablefwlog=0"),
        ("gEnablePacketLog=1", "gEnablePacketLog=0"),
    ])
    path = DEVICE / "configs/properties/vendor.prop"
    source = path.read_text()
    # Use platform graphics defaults. Do not force any composition strategy.
    remove = ("ro.config.avoid_gfx_accel", "debug.sf.predict_hwc_composition_strategy",
              "ro.surface_flinger.enable_frame_rate_override", "dalvik.vm.dex2oat-filter")
    lines = [line for line in source.splitlines(keepends=True)
             if line.partition("=")[0].strip() not in remove]
    source = "".join(lines)
    for name, value in (("ro.lmk.kill_timeout_ms", "50"),
                        ("persist.vendor.sensors.debug.ssc_qmi_debug", "false"),
                        ("pm.dexopt.bg-dexopt", "speed-profile"),
                        ("pm.dexopt.first-boot", "verify"),
                        ("dalvik.vm.background-dex2oat-threads", "4")):
        source, count = re.subn(rf"(?m)^{re.escape(name)}=.*$", f"{name}={value}", source)
        if not count:
            source += f"\n{name}={value}\n"
    if source != path.read_text():
        path.write_text(source)


def install_pedometer():
    framework = Path("frameworks/base")
    resources = framework / "core/res/res"
    server = framework / "services/core/java/com/android/server"
    for source, target in (
        ("TopazPedometerService.java", server / "TopazPedometerService.java"),
        ("ic_topaz_steps.xml", resources / "drawable/ic_topaz_steps.xml"),
        ("notification.xml", resources / "values/topaz_pedometer.xml"),
        ("settings.xml", Path("packages/apps/crDroidSettings/res/values/topaz_pedometer.xml")),
    ):
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(CI / "pedometer" / source, target)


def verify_idle_services():
    # A disabled init service can still be started by its explicit trigger.
    for rc, services in (
        ("init.qcom.rc", ("iop", "battery_monitor", "vendor.ssr_diag", "diag_mdlog_start",
                          "diag_mdlog_stop", "qlogd", "vendor.wigig_supplicant")),
        ("init.target.rc", ("vendor.tcpdump", "sniffer")),
    ):
        source = (DEVICE / "rootdir/etc" / rc).read_text()
        for name in services:
            block = re.search(rf"(?m)^service {re.escape(name)} .*\n(?:[ \t]+.*\n)*", source)
            if not block or not re.search(r"(?m)^[ \t]+disabled[ \t]*$", block.group()):
                raise ValueError(f"{rc}: review startup policy for {name}")


if __name__ == "__main__":
    memory()
    properties()
    verify_idle_services()
    install_pedometer()
    for part in ("framework", "systemui", "launcher", "tailscale", "defaults", "services",
                 "pedometer"):
        patch = CI / f"opt-{part}.patch"
        if subprocess.run(["git", "apply", "--reverse", "--check", patch],
                          stderr=subprocess.DEVNULL).returncode:
            subprocess.run(["git", "apply", patch], check=True)
    print("Applied 4 GB topaz memory, ART, graphics, Launcher3 and SystemUI profile")
