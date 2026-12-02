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
| n00 | While your Mac is installing, let me explain everything. |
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

## Team

Alta.app, meeting the team (`app/app.html`, the `iv`/`sv`/`qv` voice ids): River, the same voice as Maya. The
Daemon's chosen name is never voiced (t03 is the line after "I'm <name>.").

| id | text |
|----|------|
| t01 | Hello. I'm your Daemon, the light at the centre. I don't have a name yet. |
| t02 | First, what would you like to call me? |
| t03 | From now on, I'm the one you talk to. The four around me work with me, and you'll meet them in a minute. |
| t05 | Which mind should I think with? |
| t06 | Then I'll think right here. Your memory and your questions never leave. |
| t07 | Then I'll think with Claude. Your memory files stay here; only what you ask me goes out to be answered. You can switch to another LLM provider at any time. |
| t08 | Then I'll think with Codex. Your memory files stay here; only what you ask me goes out to be answered. You can switch to another LLM provider at any time. |
| t09 | When the install gets there, a Terminal window opens with Claude. Sign in there, once. |
| t10 | When the install gets there, your browser opens to sign in to ChatGPT, once. I'll show you the steps here. |
| t11 | Where do you want to talk to me? |
| t12 | Should I read your past ChatGPT or Claude conversations, so I don't start from zero? |
| t13 | Now meet the four who work with me. They turn around me like the seasons: each one feeds the next. |
| t14 | I'm the Architect. Wood: when you need something Alta doesn't do yet, I build it. A tool, an automation, a link to an app you use. |
| t15 | Is there something you'd like me to build? Here are a few ideas, or tell me yours. It can also wait. |
| t16 | Good. I'll draw up a plan and show it to you before I build anything. |
| t17 | I'm the Operator. Fire: I run your day. Mail, calendar, tasks, so you don't have to hold them in your head. |
| t18 | Would you like a short briefing each morning? |
| t19 | When should it arrive? |
| t20 | What should it cover? |
| t21 | Do you write by hand on a tablet? I can read your notes and turn them into tasks. |
| t22 | I'm the Reviewer. Metal: I check the work before it reaches you. If something isn't right, it goes back, not to you. |
| t23 | Alta updates itself through me: I read each new version, test it here on your Mac, and only then let it in. |
| t24 | How should I handle updates? |
| t25 | I'm the Guardian. Water: your secrets, your backups, and the door out of this Mac. |
| t26 | You chose to think on this Mac, so nothing goes out, not even your questions. |
| t27 | You chose Claude, from Anthropic: your questions go out to be answered. Your memory and your secrets stay here, in the Keychain. |
| t28 | You chose Codex, from OpenAI: your questions go out to be answered. Your memory and your secrets stay here, in the Keychain. |
| t29 | Whatever mind you choose, your memory and your secrets stay here, in the Keychain. |
| t30 | One rule, and I hold it: nothing leaves this Mac without your yes. |
| t31 | One rule, and I hold it: nothing is sent, posted or shared in your name without your yes. |
| t32 | Where should I keep a copy of your memory? |
| t33 | Water feeds Wood: what I keep safe, the Architect builds on. That's the whole cycle. |
| t34 | Before we build anything, let's set the ground: who you are, how I think, and how I remember. It takes a minute. |
| t35 | And you, what's your name? |
| t36 | Which language should we speak together? |
| t37 | Which time zone are you in? Your briefings and reminders follow it. |
| t38 | Now my memory. Everything you tell me is kept in plain files, here on this Mac. To find things again by what they mean, not just by their words, I turn each note into a map of meaning. |
| t39 | Where should I build those maps? |
| t40 | Good. Your memory stays entirely here. |
| t41 | Then you add your key once the install ends. I'll help you, and it stays on this Mac. |
| t42 | Do you use 1Password? It's optional. I can install it, so your agents reach only the secrets you allow. |
| t43 | That's the ground set. The install is using it right now, to set up your memory and your agents. |
| t44 | That's the ground set: your memory and your agents are built on it. |
| t45 | You chose 1Password: once you sign in to it, I reach only the secrets you allow, and only with your yes. |
| t46 | Your work stays on this Mac. Later, I'll offer to keep a private copy of it online. Nothing goes up until you say yes. |
| t47 | Then let's do it now. On Telegram, I'm a bot of your own: you create it, and only you can talk to me there. |
| t48 | Let's create my bot. Open BotFather, with the button or the code, and tap Start. Send slash newbot, then a name for me, then a username ending in bot. BotFather answers with a token: copy it, and paste it here. |
| t49 | Got it, that's me. Now a group for us, with one topic for each of the team. |
| t50 | In Telegram, four steps. Make a new group and add me. Turn on Topics: tap the group's name, then Edit, and switch on Topics. Then, in Administrators, add me as an admin, with Manage Topics on. Last, say hello in the group, and tell me to check. If something's missing, I'll tell you which step. |
| t51 | That's it. Once the install has set me up there, scan the code at the end and I'm on your phone. |
| t52 | No problem. Ask me any time, and we'll set it up together. |
| t53 | Then let's add your key now, so I can map your notes from day one. |
| t54 | Which one do you use? |
| t55 | Open the key page with the button, create a key named Alta, then copy it and paste it here. |
| t56 | Fine. Once the install ends, ask me and we'll add it together. |
| t57 | Got it. The install hands it to your memory, here on this Mac. It never goes in your answers. |
| t58 | For your mail and meetings, connect your Google account. Google opens in your browser: choose your account, then allow. Everything stays on this Mac. |
| t59 | Perfect. I can read your mail and meetings now, here on this Mac. |
| t60 | No problem. Connect Google from your dashboard whenever you like. |
| t61 | Here's how to export them. It takes a minute, then a link comes by email. |
| t62 | The file stays on this Mac. I keep what matters, and you can see everything I kept. |
| t63 | Right now I'm fetching the tools I'll work with, from trusted sources only. Nothing of yours leaves this Mac while I do it. |
| t64 | This is where your memory will live. Each night I sort what you told me: what matters stays, the rest fades. A bit like sleep does for you. |
| t65 | Now my mind is being set up. You can change it any time: a local model keeps every word here, Claude or Codex think faster. |
| t66 | Now I get my hands: the part that lets me act on this Mac, and only here. Anything that would leave it waits for your yes. |
| t67 | Telegram is how you'll reach me from your phone. Each of the four gets its own topic, so things stay tidy. |
| t68 | Now the four arrive: the Architect, the Operator, the Reviewer and the Guardian. Each gets its own space, and its own rules. |
| t69 | Last step: I check that everything really works, one thing at a time. If something doesn't, I'll tell you, and we fix it together. |
| t70 | One rule never changes: nothing goes out in your name without your yes. A message, a payment, a post: I always ask first. |
| t71 | Talk to me the way you'd talk to a person. Tell me what's on your mind: I'll remember it, and sort it tonight. |
| t72 | If you ask me the same thing three times, the Architect will offer to build a tool for it. You decide. |
| t73 | Each morning, the Operator can send you a short briefing: what's on today, and what needs you. |
| t74 | That's connected. Here's something to try first. |
| t75 | I'm still waiting for Claude. Look for the Terminal window with Claude in it, and follow the steps. Can't find it? Click Open Claude in Terminal. |
| t76 | Still not connected? It happens. You can keep trying, or choose another mind for now, below. You can switch back to Claude any time. |
| t77 | Claude is connected. I'll think with it from now on. |
| t78 | Let's connect Claude now. I'll wait here until it's done: |
| t79 | Which mind instead? You can come back to Claude any time. |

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
