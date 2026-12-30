package org.topaz.redfilter;

import android.os.UserManager;
import android.provider.Settings;
import android.service.quicksettings.Tile;
import android.service.quicksettings.TileService;

/** Controls the daemon, independently of tailnet login and saved credentials. */
public final class TailscaleTile extends TileService {
    private static final String KEY = "topaz_tailscale_enabled";

    private boolean owner() {
        return getSystemService(UserManager.class).isSystemUser();
    }

    private boolean enabled() {
        return Settings.Global.getInt(getContentResolver(), KEY, 0) == 1;
    }

    @Override
    public void onStartListening() {
        refresh();
    }

    @Override
    public void onClick() {
        if (!owner()) return;
        if (isLocked()) {
            unlockAndRun(this::toggle);
        } else {
            toggle();
        }
    }

    private void toggle() {
        if (!owner()) return;
        Settings.Global.putInt(getContentResolver(), KEY, enabled() ? 0 : 1);
        refresh();
    }

    private void refresh() {
        Tile tile = getQsTile();
        if (tile == null) return;
        tile.setState(!owner() ? Tile.STATE_UNAVAILABLE
                : enabled() ? Tile.STATE_ACTIVE : Tile.STATE_INACTIVE);
        tile.setSubtitle(getString(R.string.daemon));
        tile.updateTile();
    }
}
