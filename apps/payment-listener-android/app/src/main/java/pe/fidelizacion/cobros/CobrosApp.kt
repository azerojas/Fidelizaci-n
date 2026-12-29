package pe.fidelizacion.cobros

import android.app.Application
import android.content.Context
import androidx.room.Room
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

class CobrosApp : Application() {
    val executor: ExecutorService = Executors.newSingleThreadExecutor()
    val queue: PendingPayments by lazy {
        Room.databaseBuilder(this, QueueDatabase::class.java, "queue.db").build().payments()
    }
    val rules: Map<String, SourceRule> by lazy {
        val json = assets.open("sources.json").bufferedReader().use { it.readText() }
        readRules(json).associateBy { it.packageName }
    }
    private val settings by lazy { getSharedPreferences("device", Context.MODE_PRIVATE) }

    var deviceId: String?
        get() = settings.getString("device_id", null)
        set(value) = settings.edit().putString("device_id", value).apply()

    var revoked: Boolean
        get() = settings.getBoolean("revoked", false)
        set(value) = settings.edit().putBoolean("revoked", value).apply()
}
