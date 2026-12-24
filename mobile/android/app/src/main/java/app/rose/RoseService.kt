package app.rose

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder

/** Keeps the connection open in the background, so approvals and answers reach you without any cloud service. */
class RoseService : Service() {
    private val manager by lazy { getSystemService(NotificationManager::class.java) }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        manager.createNotificationChannel(NotificationChannel("on", "Connection", NotificationManager.IMPORTANCE_MIN))
        manager.createNotificationChannel(NotificationChannel("news", "Approvals and answers", NotificationManager.IMPORTANCE_HIGH))
        val ongoing = build("on", "ROSE", "Connected to your computer")
        if (Build.VERSION.SDK_INT >= 34) startForeground(9, ongoing, ServiceInfo.FOREGROUND_SERVICE_TYPE_REMOTE_MESSAGING)
        else startForeground(9, ongoing)
        Connection.notify = { id, title, text -> manager.notify(id, build("news", title, text)) }
        Connection.settled = { manager.cancel(2) }
        Connection.open(this)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int) = START_STICKY

    override fun onDestroy() {
        Connection.notify = null
        Connection.settled = null
        Connection.close()
        super.onDestroy()
    }

    private fun build(channel: String, title: String, text: String): Notification {
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        return Notification.Builder(this, channel).setSmallIcon(R.drawable.small).setContentTitle(title).setContentText(text)
            .setStyle(Notification.BigTextStyle().bigText(text.take(1000))).setContentIntent(open)
            .setVisibility(Notification.VISIBILITY_PRIVATE)     // the text stays hidden on a locked screen
            .setAutoCancel(channel == "news").setOngoing(channel == "on").build()
    }
}
