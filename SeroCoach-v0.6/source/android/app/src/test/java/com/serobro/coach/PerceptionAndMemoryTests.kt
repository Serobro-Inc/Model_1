package com.serobro.coach

import com.serobro.coach.hud.BodyPose
import com.serobro.coach.hud.CompanionPlacement
import com.serobro.coach.hud.HudLayout
import com.serobro.coach.brain.HudItem
import com.serobro.coach.brain.Point
import com.serobro.coach.memory.MemoryItem
import com.serobro.coach.memory.MemoryLogic
import com.serobro.coach.perception.Cosine
import com.serobro.coach.perception.ExpressionMapper
import com.serobro.coach.perception.GestureCommand
import com.serobro.coach.perception.GestureCommandMapper
import com.serobro.coach.perception.HazardLogic
import com.serobro.coach.perception.PerceptionBudget
import com.serobro.coach.perception.PersonalObjectIndex
import com.serobro.coach.perception.ProsodyExtractor
import com.serobro.coach.perception.RepCounter
import com.serobro.coach.perception.SocialCueGuard
import com.serobro.coach.perception.SpeakerGate
import com.serobro.coach.perception.VoiceEmotionAnalyzer
import com.serobro.coach.perception.Yin
import com.serobro.coach.sensors.ble.HeartRateParser
import com.serobro.coach.sensors.ble.ParserRegistry
import com.serobro.coach.speech.WakePhrase
import com.serobro.coach.state.Mapping2D
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.PI
import kotlin.math.sin
import kotlin.random.Random

class HeartRateParserTest {
    @Test
    fun uint8NoRr() {
        val m = HeartRateParser.parse(byteArrayOf(0x00, 72))!!
        assertEquals(72, m.bpm)
        assertTrue(m.rrMs.isEmpty())
    }

    @Test
    fun uint16WithContactEnergyAndRr() {
        // flags: uint16 (0x01) | contact detected (0x02) | contact supported (0x04) | energy (0x08) | RR (0x10)
        val rr1 = 1024 // 1000 ms
        val rr2 = 820  // ~800.8 ms
        val b = byteArrayOf(0x1F, 0x2C, 0x01, 0x10, 0x00, (rr1 and 0xFF).toByte(), (rr1 shr 8).toByte(), (rr2 and 0xFF).toByte(), (rr2 shr 8).toByte())
        val m = HeartRateParser.parse(b)!!
        assertEquals(300, m.bpm)
        assertTrue(m.contactSupported && m.contactDetected)
        assertEquals(16, m.energyKj)
        assertEquals(2, m.rrMs.size)
        assertEquals(1000f, m.rrMs[0], 0.01f)
        assertEquals(800.78f, m.rrMs[1], 0.01f)
    }

    @Test
    fun uint8WithRrOnly() {
        val b = byteArrayOf(0x10, 60, 0x00, 0x04)
        val m = HeartRateParser.parse(b)!!
        assertEquals(60, m.bpm)
        assertEquals(1000f, m.rrMs.single(), 0.01f)
    }

    @Test
    fun malformed() {
        assertNull(HeartRateParser.parse(byteArrayOf()))
        assertNull(HeartRateParser.parse(byteArrayOf(0x01, 0x10)))
    }

    @Test
    fun genericGazeParser() {
        val bb = ByteBuffer.allocate(16).order(ByteOrder.LITTLE_ENDIAN).putFloat(0.2f).putFloat(-0.4f).putFloat(850f).putFloat(4.2f)
        val g = ParserRegistry.gazeFloatXy.parse(bb.array(), 5)!!
        assertEquals(0.6f, g.x, 1e-5f)
        assertEquals(0.3f, g.y, 1e-5f)
        assertEquals(850f, g.fixMs, 0f)
        assertEquals(4.2f, g.pupilMm!!, 1e-5f)
    }

    @Test
    fun genericFnirsParser() {
        val n = 4
        val bb = ByteBuffer.allocate(1 + 4 * n).order(ByteOrder.LITTLE_ENDIAN)
        bb.put(n.toByte())
        listOf(100, 200, -50, 0).forEach { bb.putShort(it.toShort()) }
        listOf(-10, -20, 5, 0).forEach { bb.putShort(it.toShort()) }
        val s = ParserRegistry.fnirsInt16.parse(bb.array(), 0)!!
        assertEquals(1.0f, s.hbo[0], 1e-5f)
        assertEquals(-0.2f, s.hbr[1], 1e-5f)
        assertEquals(listOf(0, 1), s.leftChannels.toList())
    }
}

class MemoryDedupeTest {
    private fun item(t: String, kind: String = "fact", at: Long = 0) = MemoryItem(MemoryLogic.newId(t, at), kind, t, at)

    @Test
    fun sameWordSetIsDuplicate() {
        assertTrue(MemoryLogic.isDuplicate("Goal: 8k steps on weekdays", "goal - 8k STEPS on weekdays!"))
        assertTrue(MemoryLogic.isDuplicate("Likes oat milk in coffee", "likes coffee with oat milk"))
    }

    @Test
    fun differentFactsKept() {
        assertFalse(MemoryLogic.isDuplicate("Has a dog named Rex", "Has a cat named Rex"))
    }

    @Test
    fun addDedupes() {
        var list = emptyList<MemoryItem>()
        list = MemoryLogic.add(list, item("Prefers short answers", "preference")).first
        val (l2, added) = MemoryLogic.add(list, item("prefers SHORT answers.", "preference", 5))
        assertFalse(added)
        assertEquals(1, l2.size)
        val (l3, added3) = MemoryLogic.add(l2, item("Training for a 10k run in May", "goal", 9))
        assertTrue(added3)
        assertEquals(2, l3.size)
    }

    @Test
    fun sensitiveNeverStored() {
        assertFalse(MemoryLogic.add(emptyList(), item("My bank password is hunter2")).second)
        assertFalse(MemoryLogic.add(emptyList(), item("card 4111 1111 1111 1111")).second)
    }

    @Test
    fun relevanceAndPreferences() {
        val list = listOf(
            item("Training for a 10k run in May", "goal", 1),
            item("Doesn't like being called buddy", "avoid", 2),
            item("Sister lives in Lisbon", "fact", 3),
            item("Allergic to peanuts and tree nuts", "fact", 4),
        )
        val r = MemoryLogic.relevant(list, "Can I eat this snack? It has peanuts and nuts")
        assertEquals("Allergic to peanuts and tree nuts", r.first().text)
        assertFalse(r.any { it.text.contains("Lisbon") })
        // goals and avoid-items apply broadly with one overlapping word
        assertTrue(MemoryLogic.relevant(list, "going for a run").any { it.kind == "goal" })
    }

    @Test
    fun conversationTrim() {
        val c = (1..20).map { com.serobro.coach.memory.ConversationTurn("user", "m$it", it.toLong()) }
        assertEquals(12, MemoryLogic.trimConversation(c).size)
        assertEquals("m20", MemoryLogic.trimConversation(c).last().text)
    }
}

class ProsodyTest {
    private val sr = 16000

    private fun tone(hz: Float, secs: Float, amp: Float = 0.3f, vibratoHz: Float = 0f, vibratoDepth: Float = 0f): FloatArray {
        val n = (sr * secs).toInt()
        var phase = 0.0
        return FloatArray(n) { i ->
            val t = i / sr.toFloat()
            val f = hz + vibratoDepth * sin(2 * PI * vibratoHz * t).toFloat()
            phase += 2 * PI * f / sr
            // a few harmonics, like a voice
            (amp * (sin(phase) + 0.5 * sin(2 * phase) + 0.25 * sin(3 * phase)) / 1.75).toFloat()
        }
    }

    @Test
    fun yinFindsPitchOfSine() {
        val y = Yin(sr)
        for (hz in listOf(110f, 165f, 220f, 300f)) {
            val p = y.pitch(tone(hz, 0.1f))!!
            assertEquals("pitch for $hz", hz, p, hz * 0.02f)
        }
    }

    @Test
    fun yinRejectsNoise() {
        val r = Random(1)
        val noise = FloatArray(2048) { (r.nextFloat() - 0.5f) * 0.5f }
        assertNull(Yin(sr).pitch(noise))
    }

    @Test
    fun featuresOfVoicedTone() {
        val f = ProsodyExtractor.extract(tone(180f, 2f), sr)
        assertEquals(180f, f.pitchHz!!, 4f)
        assertTrue(f.voicedRatio > 0.9f)
        assertTrue(f.pauseRatio < 0.1f)
        assertTrue("jitter ${f.jitter}", f.jitter < 0.02f)
    }

    @Test
    fun pausesAreMeasured() {
        val voiced = tone(200f, 0.5f)
        val pcm = FloatArray(sr * 2)
        voiced.copyInto(pcm, 0); voiced.copyInto(pcm, sr)
        val f = ProsodyExtractor.extract(pcm, sr)
        assertTrue("pause ${f.pauseRatio}", f.pauseRatio in 0.35f..0.65f)
    }

    @Test
    fun noiseIsUnvoiced() {
        val r = Random(2)
        val f = ProsodyExtractor.extract(FloatArray(sr * 2) { (r.nextFloat() - 0.5f) * 0.4f }, sr)
        assertTrue("voiced ${f.voicedRatio}", f.voicedRatio < 0.2f)
        assertNull(VoiceEmotionAnalyzer().analyze(f))
    }

    @Test
    fun arousalRisesAgainstOwnBaseline() {
        val v = VoiceEmotionAnalyzer()
        repeat(10) { v.analyze(ProsodyExtractor.extract(tone(150f, 1.5f, 0.1f), sr)) }
        val calm = v.score(ProsodyExtractor.extract(tone(150f, 1.5f, 0.1f), sr))
        val excited = v.score(ProsodyExtractor.extract(tone(210f, 1.5f, 0.45f, vibratoHz = 3f, vibratoDepth = 25f), sr))
        assertTrue("calm ${calm.arousal} excited ${excited.arousal}", excited.arousal > calm.arousal + 0.2f)
        assertTrue(calm.arousal in 0.3f..0.7f)
    }

    @Test
    fun speakerGateSeparatesVoices() {
        val g = SpeakerGate(sr)
        assertTrue(g.enroll(tone(120f, 3f, 0.3f)))
        val user = tone(125f, 1f, 0.3f)
        val other = tone(260f, 1f, 0.08f)
        assertEquals("user", g.classify(user, ProsodyExtractor.db(ProsodyExtractor.rms(user, 0, user.size))))
        assertEquals("other", g.classify(other, ProsodyExtractor.db(ProsodyExtractor.rms(other, 0, other.size))))
        assertEquals("none", g.classify(FloatArray(sr), -120f))
    }
}

class GestureMappingTest {
    @Test
    fun openPalmNeedsOneSecondHold() {
        val m = GestureCommandMapper()
        assertNull(m.update("Open_Palm", 0.9f, 0))
        assertNull(m.update("Open_Palm", 0.9f, 500))
        assertNull(m.update("Open_Palm", 0.9f, 900))
        assertEquals(GestureCommand.PAUSE, m.update("Open_Palm", 0.9f, 1000))
        // fires once per hold
        assertNull(m.update("Open_Palm", 0.9f, 2500))
        // released and raised again -> fires again
        assertNull(m.update(null, 0f, 2600))
        assertNull(m.update("Open_Palm", 0.9f, 2700))
        assertEquals(GestureCommand.PAUSE, m.update("Open_Palm", 0.9f, 3800))
    }

    @Test
    fun thumbsAndVictory() {
        val m = GestureCommandMapper()
        m.update("Thumb_Up", 0.8f, 0)
        assertEquals(GestureCommand.YES, m.update("Thumb_Up", 0.8f, 350))
        m.update("Victory", 0.8f, 400)
        assertEquals(GestureCommand.WHAT_IS_THIS, m.update("Victory", 0.8f, 800))
        m.update("Thumb_Down", 0.8f, 900)
        assertEquals(GestureCommand.NO, m.update("Thumb_Down", 0.8f, 1300))
    }

    @Test
    fun lowConfidenceAndOtherGesturesIgnored() {
        val m = GestureCommandMapper()
        m.update("Thumb_Up", 0.3f, 0)
        assertNull(m.update("Thumb_Up", 0.3f, 2000))
        m.update("Closed_Fist", 0.9f, 2100)
        assertNull(m.update("Closed_Fist", 0.9f, 4000))
        m.update("Open_Palm", 0.9f, 4100)
        assertNull(m.update("Thumb_Up", 0.9f, 5200)) // switched before the hold completed
    }
}

class GuardrailTest {
    private fun policy(opt: Boolean, ctx: String, other: Boolean = false, blocked: List<String> = listOf("work", "school")) =
        SocialCueGuard.Policy(opt, other, blocked, ctx)

    @Test
    fun offByDefault() {
        val d = com.serobro.coach.core.PerceptionSettings()
        assertFalse(d.socialCueAssistant)
        assertFalse(d.otherVoiceEmotion)
        assertTrue(d.userVoiceEmotion)
        assertFalse(SocialCueGuard.faceExpressionsAllowed(policy(d.socialCueAssistant, "home")))
    }

    @Test
    fun optInAllowsOutsideBlockedContexts() {
        assertTrue(SocialCueGuard.faceExpressionsAllowed(policy(true, "home")))
        assertTrue(SocialCueGuard.otherVoiceAllowed(policy(true, "out", other = true)))
    }

    @Test
    fun autoOffAtWorkAndSchool() {
        assertFalse(SocialCueGuard.faceExpressionsAllowed(policy(true, "work")))
        assertFalse(SocialCueGuard.faceExpressionsAllowed(policy(true, " School ")))
        assertFalse(SocialCueGuard.otherVoiceAllowed(policy(true, "work", other = true)))
        assertFalse(SocialCueGuard.faceExpressionsAllowed(policy(true, "clinic", blocked = listOf("work", "clinic"))))
    }

    @Test
    fun otherVoiceNeedsItsOwnOptIn() {
        assertFalse(SocialCueGuard.otherVoiceAllowed(policy(true, "home", other = false)))
    }

    @Test
    fun wordingIsSeemsAndThresholded() {
        assertEquals("the person you're talking to seems tense", SocialCueGuard.phrase("angry", 0.7f))
        assertNull(SocialCueGuard.phrase("angry", 0.2f))
        assertNull(SocialCueGuard.phrase("neutral", 0.9f))
    }

    @Test
    fun expressionMapping() {
        val smile = ExpressionMapper.top(mapOf("mouthSmileLeft" to 0.9f, "mouthSmileRight" to 0.85f, "cheekSquintLeft" to 0.5f, "cheekSquintRight" to 0.5f))
        assertEquals("happy", smile.first)
        assertEquals("neutral", ExpressionMapper.top(emptyMap()).first)
    }
}

class CosineAndObjectsTest {
    @Test
    fun cosine() {
        assertEquals(1f, Cosine.similarity(floatArrayOf(1f, 2f, 3f), floatArrayOf(2f, 4f, 6f)), 1e-6f)
        assertEquals(0f, Cosine.similarity(floatArrayOf(1f, 0f), floatArrayOf(0f, 1f)), 1e-6f)
        assertEquals(-1f, Cosine.similarity(floatArrayOf(1f, 1f), floatArrayOf(-1f, -1f)), 1e-6f)
        assertEquals(0f, Cosine.similarity(floatArrayOf(0f, 0f), floatArrayOf(1f, 1f)), 0f)
    }

    @Test
    fun teachAndMatch() {
        val idx = PersonalObjectIndex(threshold = 0.9f)
        val keys = floatArrayOf(0.9f, 0.1f, 0.0f, 0.4f)
        val pills = floatArrayOf(0.0f, 0.2f, 0.95f, 0.1f)
        idx.teach("My keys", keys)
        idx.teach("my medication", pills)
        assertEquals("keys", idx.match(floatArrayOf(0.85f, 0.15f, 0.05f, 0.42f))!!.first.name)
        assertEquals("medication", idx.match(floatArrayOf(0.02f, 0.25f, 0.9f, 0.1f))!!.first.name)
        assertNull(idx.match(floatArrayOf(0f, 1f, 0f, 0f)))
        idx.markSeen("keys", 1234, null, listOf("kitchen"))
        val copy = PersonalObjectIndex().apply { load(idx.toJson()) }
        assertEquals(1234L, copy.find("my keys")!!.lastSeenAt)
    }

    @Test
    fun parsesCommands() {
        assertEquals("teach" to "keys", PersonalObjectIndex.parseCommand("This is my keys"))
        assertEquals("find" to "keys", PersonalObjectIndex.parseCommand("Where did I leave my keys?"))
        assertEquals("find" to "glasses", PersonalObjectIndex.parseCommand("where are my glasses"))
        assertEquals("forget" to "wallet", PersonalObjectIndex.parseCommand("forget my wallet"))
        assertNull(PersonalObjectIndex.parseCommand("this is nice"))
    }
}

class HudAndMiscTest {
    @Test
    fun companionWorldLocked() {
        val p = CompanionPlacement(hFovDeg = 40f)
        val a = p.update(BodyPose(yaw = 0f, walking = false), 0.016f)
        assertTrue(a.visible)
        assertTrue("to the right", a.x > 0.5f)
        assertTrue("bottom 35%", a.y >= 0.65f)
        assertTrue(a.facingUser)
        // head turns 60 deg left while standing: companion stays in the world -> out of view on the right
        val b = p.update(BodyPose(yaw = 300f, walking = false), 0.016f)
        assertFalse(b.visible)
        assertEquals(1, b.edge)
        // head turns right toward it: visible again near the centre
        val c = p.update(BodyPose(yaw = 17f, walking = false), 0.016f)
        assertTrue(c.visible)
        assertEquals(0.5f, c.x, 0.05f)
    }

    @Test
    fun companionFollowsWalkingHeading() {
        val p = CompanionPlacement()
        p.update(BodyPose(yaw = 0f, walking = true), 0.1f)
        var last: CompanionPlacement.Placement? = null
        repeat(200) { last = p.update(BodyPose(yaw = 90f, walking = true, cadence = 110f), 0.1f) }
        assertTrue(last!!.visible)
        assertFalse(last!!.facingUser)
        assertEquals(90f, p.anchorHeading!!, 1f)
    }

    @Test
    fun hudKeepsCompanionBandClear() {
        val items = listOf(HudItem("card", "a"), HudItem("tip", "b"), HudItem("step", "c"), HudItem("label", "Yogurt", Point(0.3f, 0.8f)))
        val placed = HudLayout.place(items, Mapping2D.IDENTITY, walking = false, urgent = false)
        placed.filter { it.item.kind != "label" }.forEach { assertTrue(it.y < HudLayout.COMPANION_TOP) }
        val label = placed.first { it.item.kind == "label" }
        assertEquals(0.3f, label.x, 1e-5f)
        assertEquals(0.8f, label.y, 1e-5f)
        // walking: unanchored items go to the corners, not the centre
        HudLayout.place(items.take(2), Mapping2D.IDENTITY, walking = true, urgent = false).forEach { assertTrue(it.x < 0.2f || it.x > 0.6f) }
    }

    @Test
    fun wakePhrase() {
        assertEquals("what is this", WakePhrase.match("Hey Sero, what is this?", "Sero"))
        assertEquals("", WakePhrase.match("hey zero", "Sero"))
        assertEquals("help", WakePhrase.match("ok sunnie help", "Sunny"))
        assertNull(WakePhrase.match("I said hey to Maria", "Sero"))
        assertNull(WakePhrase.match("what is this", "Sero"))
        assertEquals("what's that", WakePhrase.match("Sero what's that", "Sero"))
    }

    @Test
    fun hazards() {
        val h = HazardLogic.hazards(listOf("car" to floatArrayOf(0.3f, 0.4f, 0.4f, 0.4f)), emptyMap(), emptyList())
        assertTrue("vehicle_close" in h)
        assertTrue(HazardLogic.hazards(listOf("car" to floatArrayOf(0.1f, 0.1f, 0.05f, 0.05f)), emptyMap(), emptyList()).isEmpty())
        assertTrue("vehicle_close" in HazardLogic.hazards(emptyList(), mapOf("car" to 0.3f), emptyList()))
    }

    @Test
    fun budgetThrottles() {
        val b = PerceptionBudget()
        val full = b.rates(PerceptionBudget.Device(80, false, 0), handsOrFacesPresent = true, walking = true)
        assertEquals(5f, full.detectorFps, 0f)
        assertEquals(10f, full.handsFaceFps, 0f)
        assertEquals(1000L, full.audioEveryMs)
        val low = b.rates(PerceptionBudget.Device(10, false, 0), true, true)
        assertTrue(low.detectorFps < full.detectorFps)
        val hot = b.rates(PerceptionBudget.Device(90, true, 4), true, true)
        assertEquals(0f, hot.detectorFps, 0f)
        assertEquals(2f, b.rates(PerceptionBudget.Device(), false, false).detectorFps, 0f)
    }

    @Test
    fun repCounter() {
        val r = RepCounter()
        listOf(170f, 140f, 95f, 120f, 165f, 90f, 170f, 100f).forEach { r.updateAngle(it) }
        assertEquals(2, r.reps)
    }

    @Test
    fun mappingFallback() {
        val (x, y) = Mapping2D.DEFAULT_EYE.map(0f, 0f)
        assertEquals(0.5f, x, 0f); assertEquals(0.5f, y, 0f)
        assertNotNull(Mapping2D.IDENTITY)
    }
}
