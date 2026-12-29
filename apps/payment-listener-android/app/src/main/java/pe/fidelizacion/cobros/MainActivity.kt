package pe.fidelizacion.cobros

import android.app.Activity
import android.app.NotificationManager
import android.content.ComponentName
import android.content.Intent
import android.os.Bundle
import android.provider.Settings
import android.text.InputType
import android.view.WindowInsets
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import java.io.IOException
import org.json.JSONException

class MainActivity : Activity() {
    private val app get() = application as CobrosApp
    private lateinit var connection: TextView
    private lateinit var access: TextView
    private lateinit var pending: TextView
    private lateinit var code: EditText
    private lateinit var pair: Button

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        val gap = (20 * resources.displayMetrics.density).toInt()
        val column = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(gap, gap, gap, gap)
        }
        fun text(size: Float) = TextView(this).apply {
            textSize = size
            setPadding(0, 0, 0, gap)
            column.addView(this)
        }
        text(28f).setText(R.string.title)
        text(16f).setText(R.string.explain)
        connection = text(18f)
        code = EditText(this).apply {
            setHint(R.string.code_hint)
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD
            column.addView(this)
        }
        pair = Button(this).apply {
            setText(R.string.pair)
            setOnClickListener { connect() }
            column.addView(this)
        }
        access = text(18f)
        Button(this).apply {
            setText(R.string.allow)
            setOnClickListener { startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)) }
            column.addView(this)
        }
        pending = text(16f)
        val scroll = ScrollView(this).apply { addView(column) }
        scroll.setOnApplyWindowInsetsListener { view, insets ->
            if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.R) {
                val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.ime())
                view.setPadding(bars.left, bars.top, bars.right, bars.bottom)
            }
            insets
        }
        setContentView(scroll)
    }

    override fun onResume() {
        super.onResume()
        refresh()
        SendWorker.start(this)
    }

    private fun refresh() {
        connection.setText(
            when {
                app.revoked -> R.string.revoked
                app.deviceId != null -> R.string.paired
                else -> R.string.not_paired
            },
        )
        val listener = ComponentName(this, PaymentListener::class.java)
        val allowed = getSystemService(NotificationManager::class.java)
            .isNotificationListenerAccessGranted(listener)
        access.setText(
            when {
                app.rules.isEmpty() -> R.string.no_sources
                allowed -> R.string.allowed
                else -> R.string.not_allowed
            },
        )
        app.executor.execute {
            val count = app.queue.count()
            runOnUiThread { pending.text = getString(R.string.pending, count) }
        }
    }

    private fun connect() {
        val value = code.text.toString().trim()
        if (value.isEmpty()) return
        pair.isEnabled = false
        connection.setText(R.string.pairing)
        app.executor.execute {
            val result = try {
                Gateway.pair(value)
            } catch (_: IOException) {
                null
            } catch (_: Refused) {
                null
            } catch (_: JSONException) {
                null
            }
            if (result != null) {
                app.deviceId = result
                app.revoked = false
            }
            runOnUiThread {
                pair.isEnabled = true
                if (result == null) {
                    connection.setText(R.string.pair_failed)
                } else {
                    code.text.clear()
                    SendWorker.signalEveryHour(this)
                    refresh()
                }
            }
        }
    }
}
