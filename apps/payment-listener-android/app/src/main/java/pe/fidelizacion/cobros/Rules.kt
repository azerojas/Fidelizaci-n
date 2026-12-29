package pe.fidelizacion.cobros

import java.math.BigDecimal
import java.security.MessageDigest
import org.json.JSONObject

data class Receipt(val wallet: String, val amountCents: Long, val payer: String?, val operation: String?)

data class SourceRule(
    val packageName: String,
    val certificates: Set<String>,
    val wallet: String,
    val pattern: Regex,
) {
    fun read(text: String): Receipt? {
        val match = pattern.find(text) ?: return null
        val cents = cents(match.groups["amount"]?.value ?: return null) ?: return null
        return Receipt(wallet, cents, match.group("payer")?.take(120), match.group("operation"))
    }

    private fun MatchResult.group(name: String): String? =
        if (pattern.pattern.contains("(?<$name>")) groups[name]?.value?.trim()?.ifEmpty { null } else null
}

fun cents(raw: String): Long? {
    val plain = raw.replace(",", "")
    if (!Regex("\\d{1,7}(\\.\\d{1,2})?").matches(plain)) return null
    return BigDecimal(plain).movePointRight(2).longValueExact().takeIf { it > 0 }
}

fun readRules(json: String): List<SourceRule> {
    val sources = JSONObject(json).getJSONArray("sources")
    return List(sources.length()) { index ->
        val item = sources.getJSONObject(index)
        val certificates = item.getJSONArray("certificates")
        SourceRule(
            packageName = item.getString("package"),
            certificates = List(certificates.length()) { certificates.getString(it).lowercase() }.toSet(),
            wallet = item.getString("wallet"),
            pattern = Regex(item.getString("pattern")),
        ).also { require(it.certificates.isNotEmpty()) }
    }
}

fun sha256(value: ByteArray): String =
    MessageDigest.getInstance("SHA-256").digest(value).joinToString("") { "%02x".format(it) }

fun externalId(packageName: String, key: String, moment: Long, text: String): String =
    sha256("$packageName\n$key\n$moment\n$text".toByteArray())

fun signedMessage(timestamp: String, nonce: String, body: ByteArray): ByteArray =
    "$timestamp\n$nonce\n${sha256(body)}".toByteArray()
