# Topaz 4 GB profile

The workflow applies `optimize_topaz.py` after the ROM additions and before
`breakfast`. Use a fresh Actions run when changing these patches. The
workflow checks installed files before publishing. The changes target the
4 GB model and the pinned Android 17 sources.

## Pedometer

Open **Settings → crDroid Settings → Miscellaneous → Pedometer** and turn on
**Count steps**. The silent notification shows progress toward 10,000 steps
and estimated distance. The total keeps increasing after the bar fills.
The default 55 cm step length gives 5.50 km for 10,000 steps. Changing it
recalculates the distance for the entire current day.

The day starts at 6 AM local time. **Pause overnight** defaults on and
unregisters the hardware detector from 9 PM until 6 AM. Turn it off to
continue counting across midnight. Turning off counting removes the
notification and cancels the alarm. Re-enabling resumes the same day's count.
The service stores a per-user checkpoint, without a location or step history.
An abrupt power loss can discard steps since the last checkpoint.

After flashing, check the notification against a counted walk with the
screen on and again with it off. A non-wakeup detector can deliver buffered
events when the phone wakes. If no detector registers, the notification
reports it. No accelerometer or cumulative step counter fallback is used.
Verify pause, reset, reboot and user switching on the phone.

## Background services

- Tailscale, Columbus and the freeform sidebar are opt-in. The sidebar
  monitors foreground apps only in per-app mode with the master switch off.
  GameSpace skips focus, task and keyguard events with no configured games.
  Package and game-list observers remain available to detect changes.
- Weather scheduling checks the feature switch. When lock-screen weather
  is off, SystemUI watches only its enable switch. The crDroid gesture
  service rechecks for unused sensors on restart and display transitions.
- Updater defaults to weekly checks. PIF refresh and keybox monitoring
  default off, including keybox expiry and revocation alerts.
- New user profiles skip print spooler maintenance at unlock until their
  first print request. Upgrades keep previous-job cleanup. Printer settings
  and print service changes can still initialize the spooler.
- CI checks that the legacy I/O prefetcher, battery monitor, WiGig
  supplicant and optional diagnostic services are marked disabled in init.
  This does not block explicit diagnostic triggers.

## Defaults

- The 4 GB Dalvik profile replaces the 6 GB profile. The ZRAM capacity is
  60% of kernel-visible RAM, allocated on demand. Init selects LZ4 and
  activates swap once. Global swappiness is 110. Background cgroups retain
  their separate policy.
- Platform init enables multi-generation LRU when the prebuilt kernel's
  embedded configuration shows support with the feature off by default.
  LMKD uses a single 50 ms kill timeout. Pressure thresholds stay at their
  original values pending measurements of stalls and app reloads.
- Fresh installs default to no background Wi-Fi or Bluetooth location
  scanning while the respective radio is off. Nearby skips proactive BLE
  registration at boot. Mobile data always active, wake gestures and pickup
  pulses default off. Double-tap wake remains available. Switching from Wi-Fi
  to cellular may take longer. Existing saved settings can override defaults.
- The donation reminder uses a non-waking 30-minute alarm window.
  Weather and update checks keep their existing job scheduling.
- Device properties drop obsolete IOrap entries. Wi-Fi firmware and packet
  logging, sensor QMI debugging and subsystem RAM dumps default off.
  Subsystem crashes will provide less diagnostic data.
- ART uses profile-guided background optimization with four background
  compiler threads. First boot uses verification. Existing critical-app
  preoptimization and interactive and boot thread settings remain intact.
- The device no longer overrides graphics acceleration avoidance, composition
  prediction or frame-rate overrides. Android chooses its own defaults.
- SystemUI skips redundant scrim work and unsupported blur and zoom effects.
  Clock seconds and charging animation pause when hidden. The network meter
  drops connectivity callbacks when disabled or the screen is off. Native
  tiles have a longer idle refresh interval and refresh on listening.
- Recents uses 0.8 and 0.4 snapshot scales. Each size has 36% fewer pixels
  than before. Expect softer previews. Quickstep skips repeated wallpaper
  and gesture hints and drops its task caches under background memory
  pressure. The existing icon cache limit stays at 12.
- In Launcher3 home screen settings, suggestions, wallpaper scrolling,
  wallpaper zoom and dock search default off. Local app drawer search stays
  available. Saved preferences can override the defaults.
- The owner can stop and restart tailscaled with the **Tailscale** Quick
  Settings tile. It starts disabled and remembers the selection after reboot.
  Add the tile via Edit on existing layouts. The tile indicates the requested
  service state. Stopping it disconnects the tailnet and preserves login.
- The microG defaults turn off cell and Wi-Fi learning, online lookups,
  contributions and timeline reporting. Check microG Settings after an
  upgrade since existing choices win. Network positioning may be less
  accurate. Android GPS and push registration are unchanged.

## Check a GitHub Actions build on the phone

With USB debugging authorized, read the effective values after boot.

```sh
adb shell cat /proc/swaps
adb shell cat /proc/sys/vm/swappiness
adb shell cat /sys/kernel/mm/lru_gen/enabled
adb shell getprop ro.lmk.kill_timeout_ms
adb shell settings get global mobile_data_always_on
adb shell settings get global ble_scan_always_enabled
adb shell cat /sys/block/zram0/comp_algorithm
adb shell getprop dalvik.vm.heapgrowthlimit
adb shell getprop pm.dexopt.bg-dexopt
adb shell getprop dalvik.vm.background-dex2oat-threads
adb shell getprop init.svc.tailscaled
```

Look for one ZRAM device, 110, selected `[lz4]`, 192m, `speed-profile` and 4.
Some sysfs reads may be restricted on a user build. Toggle Tailscale and
check the last command for `stopped` and `running`. Verify the setting
survives reboot. Check push delivery, notifications, navigation, charging,
and any apps that rely on location.

Compare repeated app switches, visible Recents quality, frame times and
overnight battery loss at matching brightness, radio conditions and
Tailscale state. Check Wi-Fi to cellular handoff, Bluetooth pairing and
pickup behavior. Keep CPU placement, Doze timing and cached-process limits
unchanged until device measurements justify changes.
