package pe.fidelizacion.cobros

import java.net.HttpURLConnection
import java.net.URL
import java.security.SecureRandom
import org.json.JSONArray
import org.json.JSONObject

class Refused(val status: Int) : Exception()

object Gateway {
    fun pair(code: String): String {
        val body = JSONObject().put("code", code).put("public_key", Keys.createSigningKey())
        val answer = post("/v1/devices/pair", body.toString().toByteArray(), emptyMap())
        return JSONObject(answer).getString("device_id")
    }

    fun send(deviceId: String, payments: List<JSONObject>) {
        val body = JSONObject().put("payments", JSONArray(payments)).toString().toByteArray()
        val timestamp = (System.currentTimeMillis() / 1000).toString()
        val nonce = ByteArray(16).also(SecureRandom()::nextBytes).joinToString("") { "%02x".format(it) }
        val headers = mapOf(
            "X-Device-Id" to deviceId,
            "X-Timestamp" to timestamp,
            "X-Nonce" to nonce,
            "X-Signature" to Keys.sign(signedMessage(timestamp, nonce, body)),
        )
        post("/v1/devices/payments", body, headers)
    }

    private fun post(path: String, body: ByteArray, headers: Map<String, String>): String {
        val connection = URL(BuildConfig.GATEWAY_URL + path).openConnection() as HttpURLConnection
        try {
            connection.requestMethod = "POST"
            connection.connectTimeout = 10_000
            connection.readTimeout = 15_000
            connection.instanceFollowRedirects = false
            connection.doOutput = true
            connection.setFixedLengthStreamingMode(body.size)
            connection.setRequestProperty("Content-Type", "application/json")
            headers.forEach(connection::setRequestProperty)
            connection.outputStream.use { it.write(body) }
            if (connection.responseCode != HttpURLConnection.HTTP_OK) throw Refused(connection.responseCode)
            return connection.inputStream.bufferedReader().use { it.readText() }
        } finally {
            connection.disconnect()
        }
    }
}
