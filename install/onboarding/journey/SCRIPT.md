# Journey script

Two voices, film subtitles. The page (`index.html`) plays `voice/<id>.mp3` for each line; when a file is missing it
shows the subtitle alone, timed to the text length, so the page works with no audio at all.

- **Narration**: the cinematic narrator, only for the film's explanation of the universe.
- **Questions**: your Daemon talking to you, warm and conversational: the onboarding questions and what happens next.

Each section has its own voice in `gen-voice.sh` (`NARRATION_VOICE`, `QUESTIONS_VOICE`, with model and settings).
Narration: ElevenLabs `ZGgk7KqsgEdrlwJ93DA8` (chosen by the owner, 2026-12-01). Questions (the Daemon, Maya's story
included): River `SAz9YHcvj6GT2YYXdXww` (owner, 2026-12-01). Regenerate with `./gen-voice.sh narration|questions [--voice ID] [--only n24,n25]`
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
| n34 | But a mind that only remembers is a library. Yours can also act. |
| n14 | Around the core, four forces. Not four tools: four parts of one mind, turning like seasons. |
| n15 | The Architect. It notices what you need, sometimes before you do. It draws the plan, and builds the tool. |
| n16 | The Operator. It carries the plan into your day. Your inbox, cleared before you wake. A trip, booked. A website, live by morning. |
| n17 | The Reviewer. It weighs every piece of work. What isn't right goes back. Only what's ready reaches you. |
| n18 | The Guardian. It watches over everything. Your secrets stay inside. Nothing goes out without your yes. |
| n35 | And the Guardian feeds the Architect. What one learns, the next builds on. The circle turns again, and each turn, it knows you a little better. |
| n36 | And at the centre, the fifth: your Daemon. |
| n19 | Four forces, one orbit. They turn together, as one. |
| n48 | For billions of years, the universe has held together the same way: in cycles. Stars are born, burn, and return as dust that makes new stars. Without its cycles, it would fly apart. |
| n20 | Your universe has a pulse too. Like a heart: a beat to act, a beat to rest. |
| n21 | Like the seasons. Spring, to build. Summer, to launch. Autumn, to repair. Winter, to protect what matters. |
| n49 | That rhythm is what keeps it steady. Never frozen, never out of control. Each cycle, it grows a little, and stays at its best, with you. |
| n39 | You choose the season. It keeps the rhythm. |
| n37 | Remember the light at its centre? |
| n38 | It was never far away. It lives here, on your Mac. |
| n22 | Your universe begins here. |

## Questions

| id | text |
|----|------|
| n40 | Let me show you what that looks like. This is Maya. She runs a small studio, on her own. |
| n41 | Seven in the morning. Her brief is waiting on her paper tablet. In the margin, she writes: follow up the Dupont quote. |
| n42 | Nine. The follow-up is drafted in Telegram. It only goes out after her yes. |
| n43 | Two in the afternoon. She asks for a tool to sort her invoices. The Architect builds it. The Reviewer checks it. |
| n44 | Ten at night. The evening brief closes her day. |
| n45 | Three in the morning. Maya sleeps. The Guardian runs the backup. Her Daemon sorts the day, and keeps what matters. |
| n46 | That's Maya's day. Now, let's set up yours. |
| n50 | First, where should I think? Here, on your Mac. Or in the cloud, with Claude or Codex. You can change it later. |
| n47 | What would you like to set up first? Pick as many as you like. The rest, we can do later. |
| n26 | What time works? |
| n31 | One last step: bring me home. Paste this command in Terminal, on your Mac. |
| n32 | In a few minutes, your Mac builds your universe. Your memory, kept on your Mac. The four forces. The Guardian, locking your secrets inside. |
| n33 | Then I wake up, and say hello. On Telegram, or right on your Mac. The rest, we set up together. |

## Beats

| beat | lines | camera |
|------|-------|--------|
| universe | n01-n03 | far, tilted, slow dive |
| daemon | n04-n09 | into the core; the observer ("YOU") appears outside |
| name | n10 | question: name your Daemon |
| memory | n11-n13 | close on the core; motes drift in, one in three settles in the lasting ring |
| forces | n34, n14-n18 | the four guardians on ONE shared orbit, a quarter turn apart; the camera visits Wood, Fire, Metal, Water |
| cycle | n35-n36 | pull back; a light runs along the orbit, Wood to Fire to Metal to Water and back; then close on the core, the fifth element (Earth): your Daemon, its name written under the light |
| rhythm | n19 | pull back, the four turn together |
| pulse | n48, n20, n21, n49, n39 | the universe held together by cycles (stars born, burn, return as dust); then heartbeat: the core beats lub-dub and rings leave it (heard, softly); then the four seasons, named on screen, colour moving through them |
| home | n37-n38 | we leave the universe: the galaxy contracts into one light, the frame widens, it is the front LED of a Mac mini |
| maya | n40-n46 | motion design over the Mac (LED beats when her Daemon acts), the sky follows the hours: Maya; 07:00 e-ink brief, margin note; 09:00 Telegram draft, sent after her yes; 14:00 Architect builds, Reviewer checks; 22:00 evening brief; 03:00 backup, memory sorted, Maya sleeps |
| begin | n22 | back through the LED into the galaxy, title card |
| setup | n47, n26 | one screen of choices, not a quiz: Telegram, morning brief, reMarkable or iPad, bring my other AI (any, or none); the time only if the brief is picked. First priority is asked by the Daemon in its first chat |
| next | n31-n33 | right after the choices. web: install command + Copy, then the story of the install: 1 paste it, 2 your Mac builds (memory, forces, secrets locked inside), 3 the Daemon wakes and says hello (app: 2-3, live install status); then Zoom out / Replay / Change my answers |

Length: 42 lines; narration 2024 characters, questions 1015 characters (ElevenLabs bills per character).
