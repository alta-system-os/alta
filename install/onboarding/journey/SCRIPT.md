# Journey narration script

One narrator, film subtitles. The page (`index.html`) plays `voice/<id>.mp3` for each line; when a file is missing
it shows the subtitle alone, timed to the text length. So the page works with no audio at all.

Voice: not chosen yet (the owner rejected the first two voices, 2026-12-01). Generate every line with
`./gen-voice.sh <elevenlabs_voice_id>` (key read from the macOS Keychain, never printed), then
`python3 ../embed.py` so the installer carries the new files. Model and settings live in `gen-voice.sh` only.

The table below is the source for `gen-voice.sh`: keep one line per row, `| id | text |`. The page's `say()` calls
use the same ids and texts; change both together.

| id | text |
|----|------|
| n01 | Every mind is a universe. |
| n02 | But your digital world never had a place to live. |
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
| n13 | Nothing is ever lost. And nothing it hears is an order. |
| n14 | Around it, four forces. |
| n15 | Wood. The Architect builds. |
| n16 | Fire. The Operator acts. |
| n17 | Metal. The Reviewer judges. |
| n18 | Water. The Guardian protects. |
| n19 | Each turns at its own rhythm. |
| n20 | And your universe has a pulse. |
| n21 | Seasons to build. Seasons to rest. It moves with yours. |
| n22 | Your universe begins here. |
| n23 | A few questions. Then it is yours. |
| n24 | Should it reach you on your phone? Through Telegram. |
| n25 | Each morning, a single page. Your day, before it begins. Would you like it? |
| n26 | At what hour? |
| n27 | Do you read on paper? A reMarkable. An iPad. |
| n28 | Has another AI already met you? Your Daemon can learn from it. |
| n29 | Last question. What should it take off your plate first? |
| n30 | Now... it wakes. |

## Beats

| beat | lines | camera |
|------|-------|--------|
| universe | n01-n03 | far, tilted, slow dive |
| daemon | n04-n09 | into the core; the observer ("YOU") appears outside |
| name | n10 | question: name your Daemon |
| memory | n11-n13 | close on the core; motes drift in, one in three settles in the lasting ring |
| forces | n14-n18 | four bodies on their orbits; the camera visits Wood, Fire, Metal, Water |
| rhythm | n19 | pull back, all four orbit at their own speed |
| pulse | n20-n21 | rings breathe out of the core; colour moves through the four seasons |
| begin | n22 | wide pull back, title card |
| questions | n23-n29 | one screen each: Telegram, brief (+ time), tablet, existing AI, first priority |
| end | n30 | app: "is waking up"; web: install command with the answers |

Length: 30 lines, 1,174 characters in total (ElevenLabs bills per character).
