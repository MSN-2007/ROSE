package app.rose

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.io.IOException
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit

class RoseClientTest {
    @Test fun readsTheCode() {
        val i = Invitation.parse(" rose://pair?url=https%3A%2F%2F192.168.1.5%3A8001&key=ABCD2345&pin=x-_9 ")
        assertEquals(Invitation("https://192.168.1.5:8001", "ABCD2345", "x-_9"), i)
        assertEquals("", Invitation.parse("rose://pair?url=https%3A%2F%2Fpc.tail1.ts.net&key=K")!!.pin)
    }

    @Test fun refusesOtherCodes() {
        for (bad in listOf("", "hello", "https://192.168.1.5:8001/auto-login#KEY", "rose://pair?url=https%3A%2F%2Fa.b",
            "rose://pair?url=http%3A%2F%2F192.168.1.5&key=K", "rose://other?url=https%3A%2F%2Fa.b&key=K")) assertNull(bad, Invitation.parse(bad))
    }

    /** Against a running ROSE: tests/test_android_client.py starts one and passes its code in ROSE_INVITE. */
    @Test fun talksToRose() {
        val code = System.getenv("ROSE_INVITE")
        assumeTrue(code != null)
        val i = Invitation.parse(code!!)!!
        assertThrows("a different key must be refused", IOException::class.java) { RoseClient(i.url, "A".repeat(43)).pair(i.key) }
        val device = RoseClient(i.url, i.pin).pair(i.key)
        assertThrows("a code works once", IOException::class.java) { RoseClient(i.url, i.pin).pair(i.key) }
        assertThrows(NotPaired::class.java) { RoseClient(i.url, i.pin, "wrong").signIn() }

        val rose = RoseClient(i.url, i.pin, device)
        val events = LinkedBlockingQueue<JSONObject>()
        rose.listen(events::add) {}
        assertEquals("history", events.poll(10, TimeUnit.SECONDS)?.optString("type"))
        assertTrue(rose.ask("hello from the phone").getBoolean("ok"))
        val waiting = rose.pending()
        assertEquals(1, waiting.length())
        assertTrue(rose.decide(waiting.getJSONObject(0).getString("id"), false).optBoolean("ok", true))
        assertEquals(0, rose.pending().length())
        assertNotNull(events.poll(10, TimeUnit.SECONDS))
    }
}
