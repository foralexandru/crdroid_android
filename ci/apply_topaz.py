"""Apply the topaz additions to the synced Actions checkout before breakfast."""
from hashlib import sha256
from pathlib import Path
import re
import shutil
import subprocess
from zipfile import ZipFile

CI = Path(__file__).resolve().parent
MODULE = CI.parent / "KernelSU-Tailscaled-v2.0.7"
APKS = CI.parent / "microgapks"
DEVICE = Path("device/xiaomi/topaz")
DEST = Path("vendor/topazaddons")
MICROG = Path("frameworks/base/core/java/com/android/internal/content/MicrogUtils.java")
SIGNER = "25eefa2712cd11b9bb17b7e22fac8e1afb9bb4bf6a91b3bbd219d49f514d806a"


def install(source, name, digest):
    if sha256(source.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected prebuilt: {source}")
    shutil.copyfile(source, DEST / name)


def certificate(apk):
    with ZipFile(apk) as archive:
        block = archive.read("META-INF/ANDROIDD.RSA")
    pem = subprocess.check_output(
        ["openssl", "pkcs7", "-inform", "DER", "-print_certs"], input=block)
    der = subprocess.check_output(["openssl", "x509", "-outform", "DER"], input=pem)
    if sha256(der).hexdigest() != SIGNER:
        raise ValueError(f"Wrong microG signer: {apk}")
    return der.hex()


def patch_microg(cert):
    source = MICROG.read_text()
    anchor = "    private static final Signature[] REVANCED_SIGNATURES"
    check = "Signature.areExactMatch(signingDetails, new Signature[]{REAL_SIGNATURE})"
    updated = "matchesAny(signingDetails, MICROG_SIGNATURES)"
    signatures = ("    private static final Signature[] MICROG_SIGNATURES = {\n"
                  f'            REAL_SIGNATURE, new Signature("{cert}")\n'
                  "    };\n\n")
    if signatures in source and source.count(updated) == 1 and check not in source:
        return
    if (source.count(anchor) != 1 or source.count(check) != 1
            or "MICROG_SIGNATURES" in source):
        raise ValueError("Unexpected MicrogUtils.java, review pinned framework")
    source = source.replace(anchor, signatures + anchor).replace(check, updated)
    MICROG.write_text(source.replace("signed with the real microG key",
                                     "signed with an accepted microG key")
                      .replace("genuine microG (real microG key)", "accepted microG"))


def apply_patch(patch):
    # The synced tree survives wait-for-fix retries. Require either the complete
    # patch or its exact reverse to apply against the pinned framework.
    if subprocess.run(["git", "apply", "--reverse", "--check", patch],
                      stderr=subprocess.DEVNULL).returncode:
        subprocess.run(["git", "apply", patch], check=True)


def configure_display():
    rc = DEVICE / "rootdir/etc/init.target.rc"
    node = "/sys/class/mi_display/disp-DSI-0/disp_param"
    if f"chmod 0664 {node}" not in rc.read_text():
        raise ValueError("Topaz panel interface changed, review DC mode support")
    # Topaz msm_drm.ko enum disp_feature_id: DISP_FEATURE_DC = 8.
    write = f'    write {node} "8 1"'
    if write not in rc.read_text().splitlines():
        with rc.open("a") as out:
            out.write(f"\n# Request DC dimming after panel initialization.\n"
                      f"on property:sys.boot_completed=1\n{write}\n")


def configure_device():
    path = DEVICE / "device.mk"
    source = path.read_text()
    for key, value in (("persist.sys.sf.disable_blurs", "1"),
                       ("ro.surface_flinger.supports_background_blur", "0"),
                       ("ro.launcher.blur.appLaunch", "0")):
        pattern = rf"(?m)^(\s*(?:PRODUCT_\w+_PROPERTIES\s*\+=\s*)?{re.escape(key)}\s*=\s*)\S+"
        source, count = re.subn(pattern, rf"\g<1>{value}", source)
        if not count:
            source += f"\nPRODUCT_PRODUCT_PROPERTIES += {key}={value}\n"
    packages = "PRODUCT_PACKAGES += TopazGmsCore TopazCompanion tailscale tailscaled TopazTailscaleNotice TopazRedFilter"
    if packages not in source.splitlines():
        source += f"\n{packages}\n"
    path.write_text(source)
    board = DEVICE / "BoardConfig.mk"
    policy = f"SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS += {DEST}/sepolicy"
    if policy not in board.read_text().splitlines():
        with board.open("a") as out:
            out.write(f"\n{policy}\n")


def main():
    # The pinned SDK predates actions already used by PhoneWindowManager and
    # crDroid Settings. Patch it even when a saved out/ pins the old revision.
    apply_patch(CI / "topaz-lineage-sdk.patch")
    # This framework exposes toggleRecentApps only to system_server.
    apply_patch(CI / "topaz-columbus.patch")
    # Keep this separate so it also applies over an already patched Launcher3.
    apply_patch(CI / "topaz-locked-tasks.patch")
    # The pinned framework provides OverlayManager but lacks Axion's ThemeEngine.
    apply_patch(CI / "topaz-themestore.patch")
    # Generate the app's Binder client from its own service interfaces.
    apply_patch(CI / "topaz-freeform.patch")
    # Keep this separate for retries that already applied the client patch.
    apply_patch(CI / "topaz-freeform-surface.patch")
    shutil.copytree(CI / "topaz", DEST, dirs_exist_ok=True)
    install(APKS / "com.google.android.gms-252432037.apk.signed.apk", "GmsCore.apk",
            "bed818ed1319125fb388651774a60beca0ae0afddce58c3a72bec8704e5c352e")
    install(APKS / "com.android.vending-84022637.apk.signed.apk", "Companion.apk",
            "82cf5aab0e3a0d523920186469eadf5224670adb991ba764565ac8cfec25bafc")
    install(MODULE / "files/tailscale-arm64", "tailscale-arm64",
            "2801b90e398f0a71b7025acd5beb8dae172a20d1c08e9a456c212d6f6464ecfe")
    install(MODULE / "files/tailscaled-arm64", "tailscaled-arm64",
            "9997bb3b4cd58e3d4bcbc8ea89cf583a39848b39e1f5a708906b6bb6ed7a70e0")

    notice = (MODULE / "NOTICE").read_text().split("This release bundles", 1)[-1]
    (DEST / "tailscale-notice.txt").write_text(
        "This release bundles" + notice + "\n" + (MODULE / "LICENSE").read_text()
        + "\n" + (MODULE / "tailscale/Tailscale-LICENSE.txt").read_text())

    cert = certificate(DEST / "GmsCore.apk")
    if cert != certificate(DEST / "Companion.apk"):
        raise ValueError("microG signers differ")
    with ZipFile(DEST / "GmsCore.apk") as archive:
        libs = [n for n in archive.namelist() if re.fullmatch(r"lib/arm64-v8a/[^/]+\.so", n)]
        if not libs:
            raise ValueError("Missing GmsCore ARM64 libraries")
        (DEST / "jni").mkdir(exist_ok=True)
        for name in libs:
            (DEST / "jni" / Path(name).name).write_bytes(archive.read(name))
    patch_microg(cert)
    apply_patch(CI / "topaz-display.patch")
    apply_patch(CI / "topaz-power.patch")
    configure_display()
    configure_device()
    print(f"Configured topaz display controls, blur disabled, tailscaled and microG ({SIGNER})")


if __name__ == "__main__":
    main()
