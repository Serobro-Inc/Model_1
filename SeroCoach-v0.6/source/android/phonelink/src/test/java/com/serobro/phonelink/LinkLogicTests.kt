package com.serobro.phonelink

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayInputStream

class LinkLogicTests {
    @Test fun base32MatchesRfc4648() {
        assertEquals("MZXW6YTBOI", LinkLogic.base32("foobar".toByteArray()))
        assertEquals("MY", LinkLogic.base32("f".toByteArray()))
    }

    @Test fun pairingCodeGroupsOf4() {
        assertEquals("ABCD-EFGH-IJKL-MNOP", LinkLogic.pairingCode("ABCDEFGH", "IJKLMNOP"))
        assertEquals(8, LinkLogic.newToken().length)
        assertEquals(8, LinkLogic.fingerprint8(byteArrayOf(1, 2, 3)).length)
    }

    @Test fun parsesRequestWithBodyAndQuery() {
        val raw = "POST /act?token=AB%20C HTTP/1.1\r\nHost: x\r\nX-Sero-Token: T\r\nContent-Length: 5\r\n\r\nhello"
        val r = LinkLogic.readRequest(ByteArrayInputStream(raw.toByteArray()))
        assertEquals("POST", r.method); assertEquals("/act", r.path)
        assertEquals("AB C", r.query["token"]); assertEquals("T", r.header("x-sero-token"))
        assertEquals("hello", String(r.body))
    }

    @Test fun matchesAppsByName() {
        val apps = listOf(
            LinkLogic.App("WhatsApp", "com.whatsapp", "a"), LinkLogic.App("WhatsApp Business", "com.whatsapp.w4b", "b"),
            LinkLogic.App("Google Maps", "com.google.android.apps.maps", "c"), LinkLogic.App("Calendar", "com.google.android.calendar", "d"),
        )
        assertEquals("com.whatsapp", LinkLogic.matchApp("whatsapp", apps)?.pkg)
        assertEquals("com.whatsapp", LinkLogic.matchApp("the WhatsApp app", apps)?.pkg)
        assertEquals("com.google.android.apps.maps", LinkLogic.matchApp("maps", apps)?.pkg)
        assertEquals("com.google.android.calendar", LinkLogic.matchApp("Calendar", apps)?.pkg)
        assertNull(LinkLogic.matchApp("telegram", apps))
    }

    @Test fun elementLineHidesPasswords() {
        val e = LinkLogic.Element(3, "EditText", "secret", "", "", "pw", true, false, true, false, false, false, false, true, true, true, 10, 20, 0)
        val l = LinkLogic.line(e)
        assertTrue(l.startsWith("[3] EditText"))
        assertFalse(l.contains("secret"))
        assertTrue(l.contains("{click,edit,focused,password}"))
        assertTrue(l.endsWith("@10,20"))
    }
}
