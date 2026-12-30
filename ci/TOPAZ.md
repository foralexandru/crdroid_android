# Topaz on GitHub Actions

Push the staged changes to the existing private repository with
`git push origin topaz-17.0` after committing. Use `topaz-17.0` as the
default branch for manual dispatch. The workflow requests permission to
write contents and start other workflows. The existing sync uses upstream crDroid and the projects
in `local_manifests.xml`. The private repository supplies the patches and prebuilts.

In **Actions → Build crDroid 13.1 (17.0, topaz) → Run workflow**, select
`topaz-17.0`, `user` and `bacon`. For one attempt, set `chain_left` to 0 and
disable `wait_for_fix`. The default allows up to 12 follow-up runs after
time-budget stops. The workflow saves partial output in the `ci-out-state`
release. Successful builds publish the ROM under Releases.

The APKs share an Android Debug certificate. Keep the matching keystore
private and retain it for updates. The workflow pins both APK hashes and
the signing certificate in `ci/apply_topaz.py`. Changing keys requires
reviewing the framework allowlist and the upgrade path. Avoid installing
a separate GApps package over these apps. Check microG Settings → Self-Check
after boot and grant the permissions you need.

## Non-root Tailscale

The supplied modified ARM64 engine runs as the shell UID in a separate
SELinux domain. Only the CLI and daemon are included from the module.
Enable the Tailscale Quick Settings tile before login. The daemon
remembers this choice across reboots and keeps state under `/data/misc/tailscale`.
Use an authorized ADB connection to sign in and open the link it prints.

```sh
adb shell getprop ro.build.type
adb shell getprop persist.sys.sf.disable_blurs
adb shell getprop init.svc.tailscaled
adb shell /system_ext/bin/tailscale --socket=/data/misc/tailscale/tailscaled.sock up --accept-dns=false --accept-routes=false
adb shell /system_ext/bin/tailscale --socket=/data/misc/tailscale/tailscaled.sock status
```

Expect `user`, `1` and `running` for the first three commands. Replace
`status` with `ping PEER`, `nc PEER PORT` or `logout` as needed.
Userspace mode does not create a system VPN or expose a local SOCKS
proxy to other apps. No KernelSU, root shell, or embedded login key is needed.

## Display controls

**Red filter** is in both default Quick Settings layouts. On an existing
installation use Edit to add it. The tile starts off and remembers the choice
per user. It maps all three input channels into red through Android's display
color matrix. This is a red-only approximation of the requested 500 K look.
SurfaceFlinger chooses hardware or GPU composition. The transform is global
and can also affect mirrored or external output.

At the bottom of the brightness slider, the internal display requests a
minimum 6% linear color gain in addition to the panel's normal dimming.
This also affects adaptive brightness. The gain returns to normal above
0.015 normalized brightness and is cleared during doze. The percentage is
a software multiplier, not a measured luminance. For testing, raise the
slider before toggling the filter. To clear the filter from authorized ADB
for the current user, run:

```sh
adb shell settings --user current put secure topaz_red_filter 0
```

On boot the device requests Xiaomi `DISP_FEATURE_DC` (8) with value 1 via
`disp_param`. This ID is specific to the topaz kernel. Check the reported DC
mode if the device allows reading the node. Physical flicker reduction needs
panel testing. A successful build only verifies that the request is installed.

## Power-button testing

The standard Emergency power-menu item and its crDroid toggle are hidden,
including on previously customized layouts. The repeated power-button SOS
gesture is disabled. Regional emergency actions, the lock-screen emergency
dialer, emergency calling and public alerts remain available. Treat this
device as capable of placing real calls during tests.
