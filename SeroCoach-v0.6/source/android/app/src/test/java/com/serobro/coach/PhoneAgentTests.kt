package com.serobro.coach

import com.serobro.coach.phone.PhoneAgentLogic
import com.serobro.coach.phone.PhoneLinkClient
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PhoneAgentTests {
    @Test fun stopWords() {
        listOf("stop", "Stop!", "cancel that", "okay stop", "stop it now", "enough").forEach { assertTrue(it, PhoneAgentLogic.isStop(it)) }
        listOf("stop by the shop on the way", "don't stop the music").forEach { assertFalse(it, PhoneAgentLogic.isStop(it)) }
    }

    @Test fun modeWords() {
        assertTrue(PhoneAgentLogic.isEnterMode("phone mode"))
        assertTrue(PhoneAgentLogic.isEnterMode("show me my phone"))
        assertFalse(PhoneAgentLogic.isEnterMode("phone mode is weird, open maps"))
        assertTrue(PhoneAgentLogic.isExitMode("exit phone mode"))
        assertTrue(PhoneAgentLogic.isExitMode("close the phone"))
        assertFalse(PhoneAgentLogic.isExitMode("close the door"))
    }

    @Test fun onMyPhoneGoals() {
        assertEquals("open Spotify", PhoneAgentLogic.onPhoneGoal("on my phone, open Spotify"))
        assertEquals("check my calendar", PhoneAgentLogic.onPhoneGoal("check my calendar on my phone"))
        assertNull(PhoneAgentLogic.onPhoneGoal("what time is it"))
    }

    @Test fun yesNo() {
        listOf("yes", "Yeah go ahead", "ok", "sure, send it", "yes please").forEach { assertTrue(it, PhoneAgentLogic.isYes(it)) }
        listOf("no", "wait", "yes but don't send it", "not yet", "hmm").forEach { assertFalse(it, PhoneAgentLogic.isYes(it)) }
    }

    @Test fun riskGate() {
        assertTrue(PhoneAgentLogic.isRisky("Button \"Send\" (send) {click} @1000,2200"))
        assertTrue(PhoneAgentLogic.isRisky("Button desc=\"Delete message\" {click} @50,50"))
        assertTrue(PhoneAgentLogic.isRisky("Button \"Place order\" {click} @50,50"))
        assertFalse(PhoneAgentLogic.isRisky("TextView \"Sam\" {click} @300,400"))
        assertFalse(PhoneAgentLogic.isRisky("ImageButton desc=\"Search\" {click} @300,400"))
        assertTrue(PhoneAgentLogic.isSearchField("EditText hint=\"Search\" {click,edit} @540,200"))
    }

    @Test fun parsesElementsAndNearest() {
        val tree = "app: WhatsApp (com.whatsapp)  screen 1080x2400\n[0] TextView \"Chats\" @100,200\n  [1] Button \"Send\" (send) {click} @1000,2200\n"
        val m = PhoneAgentLogic.parseElements(tree)
        assertEquals(2, m.size)
        assertEquals(1000 to 2200, PhoneAgentLogic.centerOf(m[1]!!))
        assertTrue(PhoneAgentLogic.nearest(m, 990, 2190)!!.contains("Send"))
        assertNull(PhoneAgentLogic.nearest(m, 500, 1000))
    }

    @Test fun pairingCodeAndPin() {
        val p = PhoneLinkClient.Pairing.parse("abcd-efgh ijkl-mnop")!!
        assertEquals("ABCDEFGH", p.token); assertEquals("IJKLMNOP", p.fp8)
        assertNull(PhoneLinkClient.Pairing.parse("ABCD-EFGH"))
        // same base32 prefix as the companion's LinkLogic.fingerprint8 (RFC 4648 alphabet)
        assertEquals(8, PhoneLinkClient.fingerprint8(byteArrayOf(1, 2, 3)).length)
    }

    @Test fun toolsParse() {
        assertEquals(7, PhoneAgentLogic.TOOLS.size)
    }
}
