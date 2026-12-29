package pe.fidelizacion.cobros

import android.content.Context
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.Data
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import java.io.IOException
import java.util.concurrent.TimeUnit
import org.json.JSONObject

class SendWorker(context: Context, parameters: WorkerParameters) : Worker(context, parameters) {
    override fun doWork(): Result {
        val app = applicationContext as CobrosApp
        val device = app.deviceId ?: return Result.success()
        var limit = BATCH
        var signalled = false
        while (true) {
            val batch = app.queue.next(limit)
            if (batch.isEmpty() && (signalled || !inputData.getBoolean(SIGNAL, false))) return Result.success()
            val payments = batch.map { JSONObject(String(Keys.open(it.sealed, it.externalId))) }
            try {
                Gateway.send(device, payments)
            } catch (problem: Refused) {
                when {
                    problem.status == HTTP_UNAUTHORIZED -> {
                        app.revoked = true
                        return Result.failure()
                    }
                    problem.status != HTTP_INVALID || batch.isEmpty() -> return Result.retry()
                    limit == 1 -> app.queue.remove(batch.map { it.externalId })
                    else -> limit = 1
                }
                continue
            } catch (_: IOException) {
                return Result.retry()
            }
            signalled = true
            app.revoked = false
            app.queue.remove(batch.map { it.externalId })
        }
    }

    companion object {
        private const val BATCH = 20
        private const val HTTP_UNAUTHORIZED = 401
        private const val HTTP_INVALID = 422
        private const val SIGNAL = "signal"

        private fun online() = Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()

        fun signalEveryHour(context: Context) {
            val request = PeriodicWorkRequestBuilder<SendWorker>(1, TimeUnit.HOURS)
                .setConstraints(online())
                .setInputData(Data.Builder().putBoolean(SIGNAL, true).build())
                .build()
            WorkManager.getInstance(context)
                .enqueueUniquePeriodicWork("signal", ExistingPeriodicWorkPolicy.KEEP, request)
        }

        fun start(context: Context) {
            val request = OneTimeWorkRequestBuilder<SendWorker>()
                .setConstraints(online())
                .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 10, TimeUnit.SECONDS)
                .build()
            WorkManager.getInstance(context)
                .enqueueUniqueWork("send", ExistingWorkPolicy.APPEND_OR_REPLACE, request)
        }
    }
}
