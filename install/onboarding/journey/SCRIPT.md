# Journey script

Two voices, film subtitles. The page (`index.html`) plays `voice/<id>.mp3` for each line; when a file is missing it
shows the subtitle alone, timed to the text length, so the page works with no audio at all.

- **Narration**: the cinematic narrator, only for the film's explanation of the universe.
- **Questions**: your Daemon talking to you, warm and conversational: the onboarding questions and what happens next.

Each section has its own voice in `gen-voice.sh` (`NARRATION_VOICE`, `QUESTIONS_VOICE`, with model and settings).
Narration: ElevenLabs `ZGgk7KqsgEdrlwJ93DA8` (chosen by the owner, 2026-12-01). Questions: not chosen yet, so those
lines play as subtitles only. Regenerate with `./gen-voice.sh narration|questions [--voice ID] [--only n24,n25]`
(key read from the macOS Keychain, never printed), then `python3 ../embed.py` so the installer carries the files.

The tables are the source for `gen-voice.sh`: one line per row, `| id | text |`, under its section heading. The
page's `say()` calls use the same ids and texts; change both together.

## Narration

| id | text |
|----|------|
| n01 | Every mind is a universe. |
| n02 | But your digital mind never had a place to live. |
| n03 | Until now. |
| n04 | At its centre... a light. |
| n05 | The ancients called it the daimōn. The spirit that walks beside you. |
| n06 | In machines, a daemon is the process that never sleeps. |
| n07 | It keeps your memories. It learns how you think. |
| n08 | It is your reflection. Not you. |
| n09 | You are the observer. Outside the galaxy... looking in. |
| n10 | Every daemon has a name. What will you call yours? |
| n11 | It remembers the way you do. |
| n12 | By day, it listens. At night, like sleep, it chooses what to keep. |
| n13 | Nothing is ever lost. |
| n34 | But a mind that only remembers is a library. Yours can also move. |
| n14 | Around the core, four forces. Not four tools: four parts of one mind, turning like seasons. |
| n15 | Wood. The Architect. It notices what you need, sometimes before you do. It draws the plan, and builds the tool. |
| n16 | Fire. The Operator. It carries the plan into your day. Mail answered. Calendar kept. The task you handed it, done. |
| n17 | Metal. The Reviewer. It weighs every piece of work. What isn't right goes back. Only what's ready reaches you. |
| n18 | Water. The Guardian. It watches over everything. Your secrets stay inside. Nothing goes out without your yes. |
| n35 | And water feeds the wood. What one learns, the next builds on. The circle turns again, and each turn, it knows you a little better. |
| n36 | And at the centre, the fifth: the one you named. |
| n19 | Each turns at its own rhythm. |
| n20 | And your universe has a pulse. |
| n21 | Seasons to build. Seasons to rest. It moves with yours. |
| n22 | Your universe begins here. |
| n30 | Now... it wakes. |

## Questions

| id | text |
|----|------|
| n23 | Hi. A few quick questions, and I'm all yours. |
| n24 | Want me to reach you on your phone too? On Telegram. |
| n25 | Every morning I can have a one-page brief ready for you. Would you like that? |
| n26 | What time works? |
| n27 | Do you read on a tablet? A reMarkable, or an iPad? |
| n28 | Do you already use another AI? I can learn from what it knows about you. |
| n29 | Last one. What should I take off your plate first? |
| n31 | Paste that command in Terminal on your Mac. |
| n32 | Your Mac builds your universe while you watch. |
| n33 | Then I'll say hello. On Telegram, or right on your Mac. |

## Beats

| beat | lines | camera |
|------|-------|--------|
| universe | n01-n03 | far, tilted, slow dive |
| daemon | n04-n09 | into the core; the observer ("YOU") appears outside |
| name | n10 | question: name your Daemon |
| memory | n11-n13 | close on the core; motes drift in, one in three settles in the lasting ring |
| forces | n34, n14-n18 | four bodies on their orbits; the camera visits Wood, Fire, Metal, Water |
| cycle | n35-n36 | pull back, the circle closes; then close on the core, the fifth element (Earth): your Daemon |
| rhythm | n19 | pull back, all four orbit at their own speed |
| pulse | n20-n21 | rings breathe out of the core; colour moves through the four seasons |
| begin | n22 | wide pull back, title card |
| questions | n23-n29 | one screen each: Telegram, brief (+ time), tablet, existing AI, first priority (your Daemon speaks, first person) |
| end | n30 | narrator: "it wakes" |
| next | n31-n33 | web: install command + Copy, then 1 run it, 2 your Mac builds, 3 hello (app: 2-3, live install status); then Zoom out / Replay / Change my answers |

Length: 36 lines; narration 850 characters, questions 506 characters (ElevenLabs bills per character).
