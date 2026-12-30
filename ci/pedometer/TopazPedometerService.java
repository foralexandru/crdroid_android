package com.android.server;

import android.app.ActivityManager;
import android.app.AlarmManager;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.database.ContentObserver;
import android.hardware.Sensor;
import android.hardware.SensorEvent;
import android.hardware.SensorEventListener;
import android.hardware.SensorManager;
import android.os.Handler;
import android.os.SystemClock;
import android.os.UserHandle;
import android.provider.Settings;
import android.util.Slog;

import com.android.internal.R;
import com.android.internal.os.BackgroundThread;

import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalTime;
import java.time.ZoneId;

/** Foreground user's opt-in detector. All mutable state belongs to the background handler. */
public final class TopazPedometerService extends SystemService implements SensorEventListener {
    private static final String TAG = "TopazPedometer";
    private static final String CHANNEL = "topaz_steps";
    private static final String ENABLED = "topaz_steps_enabled";
    private static final String NIGHT = "topaz_steps_pause";
    private static final String LENGTH = "topaz_steps_cm";
    private static final String STATE = "topaz_steps_checkpoint";
    private static final int GOAL = 10_000;
    private static final LocalTime RESET = LocalTime.of(6, 0);
    private static final LocalTime PAUSE = LocalTime.of(21, 0);

    private final Handler mHandler = BackgroundThread.getHandler();
    private final AlarmManager.OnAlarmListener mBoundary = () -> {
        mScheduled = false;
        refresh();
    };
    private final Runnable mUpdate = this::showProgress;
    private final Runnable mSave = this::save;
    private AlarmManager mAlarms;
    private SensorManager mSensors;
    private NotificationManager mNotifications;
    private int mUser = UserHandle.USER_NULL;
    private boolean mEnabled;
    private boolean mPaused;
    private boolean mListening;
    private boolean mScheduled;
    private boolean mDirty;
    private int mSteps;
    private int mLengthCm;
    private long mDay;
    private long mStartMillis;
    private long mNextMillis;
    private long mRegisteredNanos;

    public TopazPedometerService(Context context) {
        super(context);
    }

    @Override public void onStart() {}

    @Override
    public void onBootPhase(int phase) {
        if (phase == PHASE_BOOT_COMPLETED) {
            mHandler.post(this::initialize);
        }
    }

    private void initialize() {
        Context context = getContext();
        mAlarms = context.getSystemService(AlarmManager.class);
        mSensors = context.getSystemService(SensorManager.class);
        mNotifications = context.getSystemService(NotificationManager.class);
        ContentObserver observer = new ContentObserver(mHandler) {
            @Override public void onChange(boolean selfChange) {
                refresh();
            }
        };
        for (String key : new String[]{ENABLED, NIGHT, LENGTH}) {
            context.getContentResolver().registerContentObserver(Settings.Secure.getUriFor(key),
                    false, observer, UserHandle.USER_ALL);
        }
        IntentFilter filter = new IntentFilter(Intent.ACTION_TIME_CHANGED);
        filter.addAction(Intent.ACTION_TIMEZONE_CHANGED);
        filter.addAction(Intent.ACTION_SHUTDOWN);
        context.registerReceiver(new BroadcastReceiver() {
            @Override public void onReceive(Context context, Intent intent) {
                if (Intent.ACTION_SHUTDOWN.equals(intent.getAction())) {
                    save();
                } else if (mEnabled) {
                    refresh();
                }
            }
        }, filter, null, mHandler, Context.RECEIVER_NOT_EXPORTED);
        selectUser(ActivityManager.getCurrentUser());
    }

    @Override
    public void onUserSwitching(TargetUser from, TargetUser to) {
        mHandler.post(() -> {
            if (mAlarms != null) selectUser(to.getUserIdentifier());
        });
    }

    private void selectUser(int user) {
        if (mUser == user) return;
        stop();
        mUser = user;
        refresh();
    }

    private int setting(String key, int fallback) {
        return Settings.Secure.getIntForUser(getContext().getContentResolver(), key,
                fallback, mUser);
    }

    private void stopListening() {
        if (mListening) {
            mSensors.unregisterListener(this);
            mListening = false;
        }
    }

    private void stop() {
        if (!mEnabled) return;
        stopListening();
        save();
        mHandler.removeCallbacks(mUpdate);
        if (mScheduled) {
            mAlarms.cancel(mBoundary);
            mScheduled = false;
        }
        mNotifications.cancelAsUser(TAG, 1, UserHandle.of(mUser));
        mEnabled = false;
    }

    private void refresh() {
        if (setting(ENABLED, 0) != 1) {
            stop();
            return;
        }
        // Derive boundaries from local calendar dates, including on 23/25-hour days.
        ZoneId zone = ZoneId.systemDefault();
        Instant now = Instant.now();
        LocalDate date = now.atZone(zone).toLocalDate();
        if (now.atZone(zone).toLocalTime().isBefore(RESET)) date = date.minusDays(1);
        mStartMillis = date.atTime(RESET).atZone(zone).toInstant().toEpochMilli();
        long pauseAt = date.atTime(PAUSE).atZone(zone).toInstant().toEpochMilli();
        long resetAt = date.plusDays(1).atTime(RESET).atZone(zone).toInstant().toEpochMilli();
        boolean night = setting(NIGHT, 1) == 1;
        mPaused = night && now.toEpochMilli() >= pauseAt;
        mNextMillis = night && !mPaused ? pauseAt : resetAt;
        int length = setting(LENGTH, 55);
        mLengthCm = length >= 35 && length <= 100 ? length : 55;

        if (!mEnabled || mDay != date.toEpochDay()) {
            save();
            mDay = date.toEpochDay();
            // The high word identifies the 6 AM day. Never restore yesterday's count.
            long state = Settings.Secure.getLongForUser(getContext().getContentResolver(),
                    STATE, 0L, mUser);
            mSteps = (state >> 32) == mDay ? Math.max(0, (int) state) : 0;
        }
        if (!mEnabled) {
            NotificationChannel channel = new NotificationChannel(CHANNEL,
                    getContext().getString(R.string.topaz_steps_channel),
                    NotificationManager.IMPORTANCE_LOW);
            channel.setShowBadge(false);
            channel.setSound(null, null);
            mNotifications.createNotificationChannel(channel);
            mEnabled = true;
        }

        if (mPaused) {
            stopListening();
            save();
        } else if (!mListening) {
            try {
                Sensor detector = mSensors.getDefaultSensor(Sensor.TYPE_STEP_DETECTOR);
                if (detector == null) {
                    detector = mSensors.getDefaultSensor(Sensor.TYPE_STEP_DETECTOR, true);
                }
                mRegisteredNanos = SystemClock.elapsedRealtimeNanos();
                mListening = detector != null && mSensors.registerListener(this, detector,
                        SensorManager.SENSOR_DELAY_NORMAL, 0, mHandler);
            } catch (RuntimeException e) {
                Slog.w(TAG, "Cannot register hardware step detector", e);
            }
        }
        if (mScheduled) mAlarms.cancel(mBoundary);
        mAlarms.setExactAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, mNextMillis,
                TAG, mHandler::post, null, mBoundary);
        mScheduled = true;
        mHandler.removeCallbacks(mUpdate);
        showProgress();
    }

    @Override
    public void onSensorChanged(SensorEvent event) {
        if (!mListening || event.sensor.getType() != Sensor.TYPE_STEP_DETECTOR
                || event.values[0] != 1f || event.timestamp < mRegisteredNanos) return;
        long now = System.currentTimeMillis();
        if (now >= mNextMillis || now < mStartMillis) refresh();
        if (!mListening) return;
        // A non-wakeup detector can deliver events buffered during suspend.
        long eventMillis = now - (SystemClock.elapsedRealtimeNanos() - event.timestamp) / 1_000_000L;
        if (eventMillis < mStartMillis || eventMillis >= mNextMillis) return;
        if (mSteps < Integer.MAX_VALUE) mSteps++;
        if (!mDirty) {
            mDirty = true;
            mHandler.postDelayed(mSave, 30_000);
        }
        if (!mHandler.hasCallbacks(mUpdate)) mHandler.postDelayed(mUpdate, 2_000);
    }

    @Override public void onAccuracyChanged(Sensor sensor, int accuracy) {}

    private void save() {
        mHandler.removeCallbacks(mSave);
        if (!mDirty) return;
        Settings.Secure.putLongForUser(getContext().getContentResolver(), STATE,
                (mDay << 32) | mSteps, mUser);
        mDirty = false;
    }

    private void showProgress() {
        if (!mEnabled) return;
        Context context = getContext();
        String text = !mPaused && !mListening
                ? context.getString(R.string.topaz_steps_unavailable)
                : context.getString(mPaused ? R.string.topaz_steps_paused
                        : R.string.topaz_steps_active, mSteps * (double) mLengthCm / 100_000);
        Notification notification = new Notification.Builder(context, CHANNEL)
                .setSmallIcon(R.drawable.ic_topaz_steps)
                .setContentTitle(context.getString(R.string.topaz_steps_progress, mSteps, GOAL))
                .setContentText(text)
                .setProgress(GOAL, Math.min(mSteps, GOAL), false)
                .setShowWhen(false)
                .setOngoing(true)
                .setOnlyAlertOnce(true)
                .setLocalOnly(true)
                .setVisibility(Notification.VISIBILITY_SECRET)
                .build();
        mNotifications.notifyAsUser(TAG, 1, notification, UserHandle.of(mUser));
    }
}
