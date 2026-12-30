package org.topaz.redfilter;

import android.provider.Settings;
import android.service.quicksettings.Tile;
import android.service.quicksettings.TileService;

public final class RedFilterTile extends TileService {
    private static final String KEY = "topaz_red_filter";

    private boolean enabled() {
        return Settings.Secure.getInt(getContentResolver(), KEY, 0) != 0;
    }

    @Override
    public void onClick() {
        Settings.Secure.putInt(getContentResolver(), KEY, enabled() ? 0 : 1);
        refresh();
    }

    @Override
    public void onStartListening() {
        refresh();
    }

    private void refresh() {
        Tile tile = getQsTile();
        if (tile == null) return;
        boolean on = enabled();
        tile.setState(on ? Tile.STATE_ACTIVE : Tile.STATE_INACTIVE);
        tile.setSubtitle(on ? getString(R.string.subtitle) : null);
        tile.updateTile();
    }
}
