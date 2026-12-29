package pe.fidelizacion.cobros

import android.app.Notification
import android.content.pm.PackageManager
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import java.time.Instant
import org.json.JSONObject

class PaymentListener : NotificationListenerService() {
    private val app get() = application as CobrosApp

    override fun onListenerConnected() {
        SendWorker.start(this)
        activeNotifications?.forEach(::onNotificationPosted)
    }

    override fun onNotificationPosted(notification: StatusBarNotification) {
        val rule = app.rules[notification.packageName] ?: return
        if (app.deviceId == null) return
        val content = notification.notification
        if (content.flags and Notification.FLAG_GROUP_SUMMARY != 0) return
        val extras = content.extras
        val body = extras.getCharSequence(Notification.EXTRA_BIG_TEXT)
            ?: extras.getCharSequence(Notification.EXTRA_TEXT)
        val text = listOfNotNull(extras.getCharSequence(Notification.EXTRA_TITLE), body).joinToString("\n")
        val moment = notification.postTime
        val key = notification.key
        app.executor.execute {
            if (!isGenuine(rule)) return@execute
            val receipt = rule.read(text) ?: return@execute
            val id = externalId(rule.packageName, key, moment, text)
            val payment = JSONObject()
                .put("external_id", id)
                .put("wallet", receipt.wallet)
                .put("amount_cents", receipt.amountCents)
                .put("occurred_at", Instant.ofEpochMilli(moment).toString())
            receipt.payer?.let { payment.put("payer_name", it) }
            receipt.operation?.let { payment.put("operation_number", it) }
            val sealed = Keys.seal(payment.toString().toByteArray(), id)
            app.queue.add(PendingPayment(id, sealed, moment))
            SendWorker.start(this)
        }
    }

    private fun isGenuine(rule: SourceRule): Boolean {
        val info = try {
            packageManager.getPackageInfo(rule.packageName, PackageManager.GET_SIGNING_CERTIFICATES)
        } catch (_: PackageManager.NameNotFoundException) {
            return false
        }
        val signing = info.signingInfo ?: return false
        if (signing.hasMultipleSigners()) return false
        return signing.apkContentsSigners.any { sha256(it.toByteArray()) in rule.certificates }
    }
}
