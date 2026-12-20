# Sero Coach shared brain content

Both apps (sim/ and android/) load these files. DESIGN.md is the binding contract.

## Files
| file | what it is | who loads it |
|---|---|---|
| `prompts/coach_system.md` | Master system prompt (persona, input reading, output contract, brevity, hand-offs, toolkit, ethics, proactive, driving, privacy, memory, 6 few-shot examples). | Both apps, as the system prompt every turn |
| `prompts/safety.md` | Crisis, medical and danger rules, safety levels, HUD by level. **Append it to the system prompt every turn** (after coach_system.md). | Both apps |
| `prompts/coaches.json` | Coach roster: 18 entries in two tiers. `tier: "mentor"`: `main` (the user's own forged mentor) + the 5 serobro.com mentors `nova` NOVA (Strength, The Coach), `kade` KADE (Influence, The Strategist), `hale` HALE (Discipline, The Foreman), `sage` SAGE (Mastery, The Scholar), `vessa` VESSA (Stillness, The Anchor). `tier: "specialist"`: the 12 specialists. Fields: `id, name, title, tier, domain, triggers[], style, voice{pitch,rate}, look{archetype,primary,secondary,accessory,...}, locked, intro_line, system_addon`; mentors add `lane, note, copy, sample_line, readout` (their typical HUD readout) and richer stylised `look` keys (`outfit, hairStyle, skin, hair, eyes, body`) that the three.js mascot understands. KADE's addon forbids manipulation/deception and uses social cues only through the opt-in Social cue assistant. `main` and `safety` are `locked: true` (they cannot be disabled). `main` uses `{{mascot_name}}` and `look` values of `"user"` = take them from the user's mascot settings. | Both apps |
| `prompts/forge.json` | The Mentor Forge: `styles[]` (Fierce=Blunt #F2A73C, Warm=Gentle #8D6EFF, Calm=Poetic #8CF0C9, Playful=Witty #E4626F, Stoic=Tactical #4C6EF5; each with `persona`, `voice_text`, `tts{pitch,rate}`, default `sliders`), `skills[]` (8 site skills + Creativity, `max_skills` 4), `blueprints[]` (The Stoic, The Realist, The Optimist), `starting_mentors[]`, `persona_template` (how Forge choices become `{{mascot_persona}}`). | Both apps (Forge UI + persona text) |
| `prompts/inner_gym.json` | The Inner Gym: 6 `tracks[]` (boundaries, calm, drive, voice, peace, worth) with `promise, how, mentor, trigger{name,signals[],rule}, technique, steps[], hud, reframe`; `reframe_pattern` (grounded reframe), `milestones[]` D1/D30/D90/Y1, `progress` (reps and levels). | Both apps (Inner Gym panel; prompt summary lives in coach_system.md) |
| `prompts/daily_rituals.json` | `morning_intention, midday_check, evening_reflection, weekly_review`: `{id, time_hint, prompt_to_model, hud_template[]}`. Send `prompt_to_model` as the user-turn text (it starts with `RITUAL <id>`) when the ritual fires. `hud_template` items use `{{...}}` slots the app may fill locally or ignore. | Both apps |
| `prompts/daily_tools.json` | v0.3 daily assistant: 13 client tool definitions (reminders, timers, lists, habits, calc, convert, weather, briefing, directions) + `prompt_addendum` for the cached system block. See "Daily assistant tools" below. | Both apps (brain tool loop) |
| `prompts/exercises.json` | Scripted guided exercises for every DESIGN exercise type: `{type, title, secs, breath_pattern, steps[{t_s, say, hud}]}`. `breath_pattern` = `{inhale, hold, exhale, hold_after, cycles}` seconds for breathing types, `null` otherwise. When a turn returns `exercise.type`, play the matching script (scale or loop to `exercise.secs`). | Both apps |
| `prompts/voices.json` | Per-coach neural TTS voice map (edge-tts voice, rate `+N%`, pitch `+NHz`), DESIGN 10.3. Served by the sim at `POST /api/tts` / `GET /api/voices`. | TTS |
| `schema/turn.schema.json` | JSON Schema 2020-12 for the model's turn object (DESIGN section 5). Required: `speak, hud, coach, mascot`; `exercise, remember, followup_s, safety` are optional and default to `null` / `[]` (the prompt asks the model to emit all eight). Limits: hud <= 3 items, remember <= 3. Optional extra key `readout` (null or a string <= 80 chars, e.g. `reading · focus rising · load climbing · state dialed-in`) shown under the mentor on the HUD. Optional extra key `sources` (`[]` or up to 3 `{title, url}` pages used from web_search / fetch_page, DESIGN 10.1). The `coach` enum includes the mentor ids. | Parsers and validators |
| `schema/sensors.schema.json` | JSON Schema 2020-12 for the sensor snapshot (DESIGN section 4). Only `t` is required; missing blocks = sensor absent. Extra optional field: `motion.speed_kmh`. | Both apps, tests |

## Placeholders (substitute before sending; use `{{name}}` exactly)
coach_system.md:
- `{{mascot_name}}`: the user's mascot name.
- `{{mascot_persona}}`: built from the Forge choices with `forge.json` `persona_template` (name, origin blueprint/mentor, style persona, voice text, skills, sliders, stylised look), or a plain archetype + sliders text when nothing was forged.
- `{{user_profile}}`: name, pronouns, age range, goals, faith (optional), baseline HR, settings summary.
- `{{memories}}`: keyword-matched `remember` items, one per line (`- [goal] ...`), or `(none)`.
- `{{derived_state}}`: e.g. `stressed (since 70 s); not focused` or `idle`. Add `driving` or `conversation` here when the device detects them.
- `{{sensors}}`: the sensor snapshot JSON.
- `{{local_time}}`: `HH:MM` plus weekday, e.g. `Tue 18:40`.
- `{{active_coach}}`: the active coach's `id`, `name`, `title`, `style` and `system_addon` (substitute its placeholders too).
- `{{coach_roster}}`: the enabled mentors and specialists, one per line as `id: name, title - domain` (tier may be shown). Disabled specialists are omitted; `safety` is always listed.

safety.md (also found in the safety coach's `system_addon` and in the few-shot examples):
- `{{emergency_number}}`: the local emergency number from settings (default 112, or 911 in the US/Canada).
- `{{crisis_line}}`: the local crisis line from settings; if it is empty, substitute `a local crisis line`.

coaches.json: `{{mascot_name}}` (main's name) and `{{emergency_number}}` (safety's addon).

daily_rituals.json `hud_template` slots (filled by the app or the model, optional): `{{intention}} {{cue}} {{action}} {{status}} {{body_need}} {{n}} {{win}} {{lesson}} {{wins_count}} {{goal}} {{old_goal}}`.

## User-turn markers the prompt understands
- `PROACTIVE ...`: device-initiated check; the model usually returns `"speak": ""`.
- `CONVERSATION ...`: the user is talking with someone; the model stays silent unless it's a safety issue.
- `RITUAL <id> ...`: a daily ritual (from daily_rituals.json).
- The camera frame is attached as an image with a red gaze crosshair at gaze x,y.

## Suggested assembly
`system = coach_system.md (substituted) + "\n\n" + safety.md (substituted)`; messages = last 12 turns + current user turn (frame image + text).
Parse the reply as JSON (strip stray code fences defensively), validate against turn.schema.json, and fill missing optional keys with `null` / `[]`.

## Daily assistant tools (v0.3) - contract for both apps
Files: `prompts/daily_tools.json` = `{version, about, tools[13], prompt_addendum}`. Reference implementation: `sim/daily.py`
(+ `sim/brain.py` dispatch, `sim/server.py` scheduler/endpoints). Android mirrors the same tool names, inputs and result shapes.

**Prompt caching:** send `tools = [web_search, fetch_page] + daily_tools.json tools` in exactly that order and byte-identical every
turn (load once, never rebuild per turn). Append `prompt_addendum` to the CACHED system block after the web addendum. Per-turn
data goes in the uncached TURN CONTEXT block only, as two extra lines:
`user_local: Monday 26 October 2026 15:40, time zone Asia/Singapore, city Singapore` and
`active_reminders: 15:42 drink water (r1a2b3c, in 2 min); ...`. `{{local_time}}` = `HH:MM (Weekday DD Month YYYY, <IANA zone>)`
in the USER's zone (profile `timezone` > `city` > `country` > device zone); a simulator/device `ctx.local_time` override wins.

**Profile additions:** `city` (e.g. "Singapore"), `timezone` (IANA, optional, else from city/country), `units` (optional).

**Tools** (all inputs validated by the app: eager input streaming means the API does not validate them; bad input ->
`tool_result` with `is_error: true` and `{"error": "..."}`; invalid JSON -> `Error: INVALID_JSON ...`). Every result is compact
JSON with a one-line `summary`. Results of `get_weather`, `daily_briefing`, `get_directions` carry web data and are prefixed
with the same `UNTRUSTED WEB DATA ...` line as web_search.
| tool | input | result (main fields) | rules |
|---|---|---|---|
| `set_reminder` | `text` (<=120), `when`: "in 2 minutes", "1h30m", "half an hour", "PT5M", "15:30", "3pm", "tonight at 8", "tomorrow 9am", "friday 18:00", ISO 8601 (naive = user local) | `id, kind:"reminder", text, at "HH:MM", say_at "3:42 pm", in "2 min", day?` | must be >= 5 s ahead, <= 1 year; max 50 active |
| `set_timer` | `seconds` 1..86400, `label?` | same + `label` | id prefix `t` |
| `list_reminders` | - | `count, reminders[<=10]` | active only, sorted by due |
| `cancel_reminder` | `id?` or `text?` (substring, "timer", "all") | `cancelled[]` | error if ambiguous/none |
| `add_note` | `text`, `list?` | `list, added[], already_there[], count` | list names normalised: shopping/grocery(ies) -> `shopping`, todo/to-do/tasks -> `todo`, default `notes`; shopping/todo split on `,` `;` newlines and a trailing "and" of a comma list; case-insensitive dedupe; max 200 items |
| `get_notes` | `list?` | `list, count, items[<=30], other_lists[]` | |
| `remove_note` | `text` (items or "all"), `list?` | `removed[], not_found[], left` | exact then substring match |
| `track_habit` | `name`, `done?` bool (true=log today, false=undo, absent=read; name "all" = every habit) | `habit, done_today, streak_days, last_7_days, total_days, best_streak` | no-guilt: never surface missed days / broken streaks |
| `calc` | `expr` | `expr, result` (exact, Fraction-based, thousands separators, <= 10 dp) | safe AST whitelist (+ - * / // % **, sqrt round abs min max floor ceil log ln log2 exp sin cos tan, pi e), NEVER eval; `X + Y%` = X*(1+Y/100), `Y% of X`; `^`->`**`, `x`/`×`->`*`; limits: 200 chars, exponent <= 1000, result <= 1e30 |
| `convert` | `value`, `from`, `to` | `kind, from, result, summary` (+ `rate, rates_source, rates_date` for currency; `difference_h` for time zones) | units: length, mass, volume (cup/tbsp/tsp/fl oz/pint/gal), area, speed, time, data, energy, pressure, power, temperature, fuel (mpg <-> L/100 km); currency via open.er-api.com -> frankfurter.app, cached 1 h; time zones: value = "HH:MM"/"now", from/to = city / IANA / abbreviation / "UTC+8" / "here" |
| `get_weather` | `place?` (default profile city), `day?` today/tomorrow | `place, now, feels_like, high, low, rain_chance, conditions, summary, source:"wttr.in"` | error if no place: the model asks for the city |
| `daily_briefing` | - | `date, local_time, city, weather, headlines[3], reminders_today[], habit_streaks[], intention, close_with, shopping_items?` | headlines: Google News RSS for the profile country -> BBC World; `close_with` is always the last spoken sentence |
| `get_directions` | `destination`, `origin?` (default device coarse place), `mode?` walk/drive/transit/any | `from, to, straight_line_km, road_km, drive_min_no_traffic, walk_min, walk_practical, note, summary, next?` | Nominatim -> Photon geocoding (biased to profile city/country), OSRM road route; walking 4.8 km/h; no live traffic/transit/turn-by-turn (the model web_searches transit) |

**Reminder delivery:** the app's scheduler (1 s tick) marks due items `fired`; the UI/engine speaks each one as a device turn
WITHOUT a model call (`POST /api/turn {text: "REMINDER <id>"}` in the sim; Android: build the same turn locally):
timer -> "Your 5-minute pasta timer is done." + HUD card "Timer done: pasta"; reminder -> "Reminder: drink water." + HUD card
"Reminder: drink water"; > 15 min late -> prefixed "Missed earlier: ". It bypasses the proactive rate limit; driving -> audio only
(no HUD); talking with someone -> HUD only (no voice); delivered once (state `done`). The history gets a readable line.

**Sim endpoints:** `GET /api/daily` -> `{reminders[{id, kind, text, at, say_at, in, secs_left, total?}], due[], lists{}, habits[], tz,
now, city}`; `POST /api/daily {cancel:id} | {add:{list,text}} | {remove:{list,text}} | {habit:{name,done}}`;
`POST /api/translate {text<=600, to, from?}` -> `{text, to, mode, ms}` (one call, no tools, no history, `max_tokens` 400,
`output_config.effort: "low"`, nothing stored; the language name must match `^[A-Za-z][A-Za-z \-()']{1,30}$`).

**Visual Q&A:** when the user asks about what they see ("what am I looking at", "what's this", "how much is this", GESTURE
`what_is_this` / double-tap) the frame is sent at 1024 px (not 768) with the crosshair, the sensor line adds a `VISUAL QUESTION`
note, and the model may web_search visible brands/text to identify products, landmarks or plants. Expect one `label` HUD item
anchored on the object. Detection regex: `brain.VISUAL_RX`.

**Captions (UI only):** continuous speech recognition of people talking to the user, shown as large subtitles with optional
translation via `/api/translate`. Same guardrails as section 9: nothing stored or sent to the coach, no speaker identification,
hidden while driving, stops when the user talks to the coach.

Storage: `<data>/daily.json` (`reminders[]` with `state active|fired|done|cancelled`, `lists{name: [{text, added}]}`,
`habits{name: {days: ["YYYY-MM-DD"], created}}`), local only, gitignored (sim/data/).
