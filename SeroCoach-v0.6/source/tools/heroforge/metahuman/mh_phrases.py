# A mentor's pre-recorded phrase library (PHRASES[id]): speaks each line with the mentor's app voice (edge-tts, voices.json) and
# writes <export>/phrases/<key>.wav (48 kHz mono PCM, for Unreal's audio-driven facial animation) + phrases.json (key -> text,
# word timings). Rendered as lip-synced clips by cmd/phrase_clip.py.
#   python mh_phrases.py [id]
import sys, os, json, asyncio, subprocess, edge_tts, imageio_ffmpeg
MID = (sys.argv[1:] or ['nova'])[0]
OUT = 'C:/Temp/serocoach_v06/Sero Coach v0.6/models/unreal/export/%s/phrases/' % MID; os.makedirs(OUT, exist_ok=True)
V = json.load(open('C:/Temp/serocoach_v06/Sero Coach v0.6/source/shared/prompts/voices.json'))['coaches'][MID]
PHRASES = {}
PHRASES['nova'] = {
    'hello':      "Hey, I'm Nova! Ready to move? Let's get your body feeling strong today.",
    'warmup':     "Let's start with a quick warm-up. Roll your shoulders back, nice and easy.",
    'go':         "Okay, let's go! Find your rhythm and keep breathing.",
    'form':       "Keep your core tight, and your back straight. Quality over speed.",
    'push':       "You've got this! Just three more. Push!",
    'rest':       "Great set. Take thirty seconds, shake it out, and breathe.",
    'welldone':   "That was amazing work. I'm really proud of you today.",
    'water':      "Grab some water. Your muscles will thank you.",
    'checkin':    "How are you feeling? Tell me if anything hurts, and we'll adjust.",
    'bye':        "That's a wrap! Rest well, and I'll see you next session.",
    # generic mouth loop shown under live TTS (no audio in the clip): varied visemes, calm delivery
    'talkloop':   "So here's the plan for today. We'll warm up, then build some strength, and finish with a stretch. Remember, steady breathing, "
                  "good posture, and listen to your body. Small steps every day add up to big changes.",
}
# KADE, the Strategist (Influence: presence, pace, listening, clear asks); voices.json: en-US-ChristopherNeural -4% -8Hz
PHRASES['kade'] = {
    'hello':      "Hello. I'm Kade. Let's work on how you show up, and how you are heard.",
    'posture':    "Stand tall, shoulders easy. Let your breath settle before you speak.",
    'pause':      "Slow down. A pause is not weakness. It is where people lean in.",
    'listen':     "Listen first. Ask one good question, then let them finish.",
    'ask':        "Make your ask clear and simple. Say what you want, then stop talking.",
    'eyes':       "Hold their eyes a moment longer than feels natural. Calm, not hard.",
    'nerves':     "Nerves mean it matters. Use that energy, and lead with your point.",
    'welldone':   "Well handled. You stayed steady, and it showed.",
    'checkin':    "How did that feel? Tell me what worked, and what you would change.",
    'bye':        "Good work today. Carry this presence into your next conversation.",
    'talkloop':   "Here is how we will approach it. First, decide the one thing you want them to remember. Then say it plainly, "
                  "pause, and watch how they respond. Good influence is quiet. It comes from clarity, patience and respect.",
}
# HALE, the systems architect (Discipline: the hard thing first, five-minute starts, no guilt); voices.json: en-GB-SoniaNeural
PHRASES['hale'] = {
    'hello':      "Hi, I'm Hale. Let's build a day that actually works for you.",
    'first':      "Pick the hard thing. We start there, before anything else.",
    'five':       "Just five minutes. Set a timer and begin. That's all I'm asking.",
    'small':      "Too big? Then we make it smaller, until starting is easy.",
    'plan':       "When the clock says nine, you open the file. Decide it now, not later.",
    'friction':   "Make the good habit easy, and the distraction a little harder to reach.",
    'noguilt':    "Missed a day? No guilt. We simply start again, right here.",
    'welldone':   "Done is better than perfect. That was real progress.",
    'checkin':    "What's the one thing you keep putting off? Tell me, and we'll plan it.",
    'bye':        "Good work. Same time tomorrow, and we'll keep building.",
    'talkloop':   "Here's the system. First we choose one task that matters. Then we make the start tiny, so it's easy to begin. "
                  "We protect that time, we finish, and we note what worked. Small steps, done every day, become who you are.",
}
# SAGE, the scholar (Mastery: deliberate practice, retrieval, deep work); voices.json: en-GB-RyanNeural -6% -6Hz
PHRASES['sage'] = {
    'hello':      "Hello, I'm Sage. Shall we learn something properly today?",
    'focus':      "Phone away, one task in front of you. Now we can think.",
    'edge':       "Practise just beyond what feels comfortable. That edge is where you grow.",
    'recall':     "Close the book and tell me what you remember. Recall is how it sticks.",
    'teach':      "Explain it to me as if I were twelve. Where you stumble, we study.",
    'space':      "Review it again tomorrow, and once more next week. Spacing beats cramming.",
    'question':   "That is a good question. Let us follow it carefully.",
    'welldone':   "Well done. You understand this far better than an hour ago.",
    'checkin':    "What is the one skill you most want to master? Tell me, and we will plan the practice.",
    'bye':        "Rest your mind now. Knowledge settles while you sleep.",
    'talkloop':   "Let us take this one step at a time. First we find the part you do not yet understand. Then we practise it, "
                  "with feedback, until it becomes easy. Slow and careful work today becomes fluent skill tomorrow.",
}
# VESSA, the anchor (Stillness: breath, grounding, rest without guilt); voices.json: en-IN-PrabhatNeural -12% -4Hz
PHRASES['vessa'] = {
    'hello':      "Hello. I am Vessa. There is no hurry here. Let us breathe together.",
    'sigh':       "Breathe in through your nose, then once more, a little higher. Now let it all out slowly.",
    'box':        "In for four. Hold for four. Out for four. Hold, and begin again.",
    'ground':     "Look around you. Name five things you can see. Let your eyes rest on each one.",
    'body':       "Notice your shoulders. Let them drop. Unclench your jaw. Soften your hands.",
    'name':       "Name the feeling, quietly. Naming it already makes it a little smaller.",
    'kind':       "Speak to yourself the way you would speak to a friend. Gently.",
    'welldone':   "Good. Your breath is slower now. You did that yourself.",
    'checkin':    "How does your body feel right now? Take your time before you answer.",
    'bye':        "Carry this calm with you. You can return to it whenever you need.",
    'talkloop':   "Let your breath find its own pace. There is nothing you need to fix right now. Feel your feet on the ground, "
                  "and the weight of your body resting. With every slow breath out, let a little more of the tension go.",
}
PHRASES = PHRASES[MID]


async def one(key, text):
    comm = edge_tts.Communicate(text, V['voice'], rate=V.get('rate', '+0%'), pitch=V.get('pitch', '+0Hz'), boundary='WordBoundary')
    mp3 = OUT + key + '.mp3'; words = []
    with open(mp3, 'wb') as f:
        async for ch in comm.stream():
            if ch['type'] == 'audio': f.write(ch['data'])
            elif ch['type'] == 'WordBoundary': words.append({'text': ch['text'], 'offset_ms': ch['offset'] / 1e4, 'duration_ms': ch['duration'] / 1e4})
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-y', '-loglevel', 'error', '-i', mp3, '-af', 'apad=pad_dur=0.6', '-ar', '48000', '-ac', '1',
                    '-c:a', 'pcm_s16le', OUT + key + '.wav'], check=True)
    return words


import time
old = json.load(open(OUT + 'phrases.json')) if os.path.exists(OUT + 'phrases.json') else {}
meta = {}
for k, t in PHRASES.items():
    o = old.get(k, {})
    if o.get('text') == t and o.get('voice') == V['voice'] and o.get('rate') == V.get('rate', '+0%') and os.path.exists(OUT + k + '.wav'):
        meta[k] = o; print(k, 'kept'); continue   # already spoken in this voice (a flaky connection restarts the run)
    for attempt in range(10):   # the speech service drops / returns no audio now and then (2026-11-25): back off, retry this phrase
        try: words = asyncio.run(one(k, t)); break
        except Exception as e: print(k, 'retry', attempt + 1, type(e).__name__, flush=True); time.sleep(5 * (attempt + 1))
    else: raise SystemExit('speech service unreachable for ' + k)
    meta[k] = {'text': t, 'voice': V['voice'], 'rate': V.get('rate', '+0%'), 'words': words}; print(k, len(words), 'words', flush=True)
    json.dump(dict(old, **meta), open(OUT + 'phrases.json', 'w'), indent=1)   # progress survives a failed run
json.dump(meta, open(OUT + 'phrases.json', 'w'), indent=1)
