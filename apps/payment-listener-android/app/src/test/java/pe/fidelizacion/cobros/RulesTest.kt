package pe.fidelizacion.cobros

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Test

class RulesTest {
    private val json = """
        {"sources": [{
          "package": "pe.ejemplo.billetera",
          "certificates": ["AB12"],
          "wallet": "yape",
          "pattern": "(?<payer>[^\\n]+?) te envió un pago por S/ ?(?<amount>[\\d,]+(?:\\.\\d{1,2})?)"
        }]}
    """
    private val rule = readRules(json).single()

    @Test
    fun readsAmountAndPayer() {
        val receipt = rule.read("Billetera\nMaría Q. te envió un pago por S/ 1,012.50")
        assertEquals(Receipt("yape", 101_250, "María Q.", null), receipt)
        assertEquals(setOf("ab12"), rule.certificates)
    }

    @Test
    fun ignoresEverythingElse() {
        assertNull(rule.read("Tu código de seguridad es 482913"))
        assertNull(rule.read("Pagaste S/ 20 a otra persona"))
    }

    @Test
    fun convertsAmountsExactly() {
        assertEquals(29L, cents("0.29"))
        assertEquals(1200L, cents("12"))
        assertNull(cents("0"))
        assertNull(cents("1.005"))
        assertNull(cents("abc"))
    }

    @Test
    fun rejectsSourcesWithoutCertificate() {
        val open = """{"sources":[{"package":"a","certificates":[],"wallet":"yape","pattern":"x"}]}"""
        assertThrows(IllegalArgumentException::class.java) { readRules(open) }
    }

    @Test
    fun identifierIsStable() {
        assertEquals(externalId("a", "k", 1, "t"), externalId("a", "k", 1, "t"))
        assertNotEquals(externalId("a", "k", 1, "t"), externalId("a", "k", 2, "t"))
    }

    @Test
    fun signsWhatTheServerVerifies() {
        val message = String(signedMessage("10", "n", "{}".toByteArray()))
        val digest = "44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a"
        assertEquals("10\nn\n$digest", message)
    }
}
