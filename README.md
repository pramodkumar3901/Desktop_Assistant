# Blip

A tiny, over-eager AI robot that walks along the bottom of your screen: a 3D
screen-faced robot with glowing eyes, in the spirit of the animated office
assistants of the 90s. It wants very badly to help and almost never does. Click it, though, and you can ask Claude
anything or hand it a task.

![Blip walking in through a door, strolling side-on, moonwalking, gliding and
parachuting down after being thrown, a mini Blip walking in for a second Claude Code
session and out again when it's done, a compact suggestion card, then Blip leaving
through a door](docs/blip-demo.gif)

**Start and stop:** double-click **`Start Blip.cmd`** (or `blip.pyw`). Blip walks in through a
door that opens in a bottom corner of the screen. Right-click Blip and choose **Bye, Blip
(quit)** and it walks out through a door before closing. `blip_control.pyw` does the rest:

| Command | Does |
| --- | --- |
| `pythonw blip_control.pyw start` | Opens Blip (does nothing if it's already running) |
| `pythonw blip_control.pyw stop` | Closes Blip |
| `pythonw blip_control.pyw restart` | Closes and reopens it, back on the main screen |
| `pythonw blip_control.pyw reset` | Forgets the size and Quiet mode, then restarts |

For one-click shortcuts, make a Windows shortcut to each command (right-click in the
folder → New → Shortcut, and paste the command with the full path to `blip_control.pyw`).

**Hide or show:** press **Ctrl+Alt+Q** anywhere. Blip walks out through its door, and
the same keys bring it back.

**Tray icon:** Blip puts its robot face in the notification area (the icons by the clock;
it may be in the overflow arrow, and you can drag it out). Left-click it to find Blip (or bring
it back). Right-click it for **Hide Blip / Show Blip** (it leaves or returns through a door),
**Find Blip** and the same menu as right-clicking Blip. The icon is `blip.ico`, drawn by
`tools/make_icon.py`.

| You do | Blip does |
| --- | --- |
| Move the mouse close | Stops, turns its eyes and head toward it (and wakes up if napping). Stay a while and it gets heart eyes |
| Click Blip | Jumps and opens a box above it for [your assistant](#your-assistant) or [Claude](#chat-with-claude). Click again to close it |
| Drag Blip | Hangs from where you grabbed it and swings as you move it, legs dangling; let go and it falls, lands and is dizzy |
| Throw Blip | Flick it as you let go and it flies, bouncing off the screen edges. If the fall gets dangerous it opens a **parachute**, or a **hang-glider** when it's flying sideways fast, and lands safely; a low throw makes it skid |
| Right-click Blip | The menu below |
| Click a speech card | Closes it (buttons do their own thing) |

The right-click menu keeps the everyday things on top and groups the rest:

| Menu | Holds |
| --- | --- |
| **Ask Blip…** | The same box as clicking Blip |
| **Ask about my screen…** | [Copied text and your screen](#copied-text-and-your-screen) |
| **Chat** | Show the last reply, New chat, Open in the Claude app, Choose the folder for tasks (the app and tasks are Claude only) |
| **Copied text** | Summarize, explain, translate, draft a reply, make tasks, and **Rewrite it** (improve, fix grammar, the draft chat, undo) |
| **My day** | My stuff, Today's briefing, Wrap up my day ([your assistant](#your-assistant)) |
| **Focus** | 25, 45 or 60 minutes, Stop focusing |
| **Fun** | Say something, **Skills** (Moonwalk, Take a corner break, your skills, turn them on or off, your folder) |
| **Settings** | [AI service](#ai-service), [Selected text](#improve-what-you-select), Claude Code, Size, Stay out of my way, Quiet mode, Morning briefing and wrap-up, Wait while I'm busy or away, Updates |
| **Bye, Blip (quit)** | Walks out through a door and closes Blip |

**While you work** (a key or mouse move in the last two minutes) Blip stays out of your way
on the screen you're using. It heads for the nearer side: if that's a wall, it walks to the
corner and sits leaning there, awake and without antics, until you stop or move to another
screen; if that's the border to your other screen, it crosses over and wanders there. It
follows where your mouse is moving, or the window you're typing in. Drag it somewhere on your
screen or use **Find Blip** and it won't cross over for ten minutes. Untick
**Settings → Stay out of my way while I work** to turn this off.

## Your assistant

Click Blip and type. It works out whether you're asking for a reminder, a to-do, something
to remember or help from Claude. Whatever it takes in, it shows you what it understood,
with **Edit** and **Undo**.

| Type | Blip |
| --- | --- |
| `remind me in 20 minutes to call Ravi` | Reminds you. Also `at 4`, `tomorrow at 10am`, `on Friday at 5`, `tonight` |
| `remind me every weekday at 10:30am to post standup` | Repeats it (a time of day on chosen days, or every so many minutes or hours) |
| `add: fix the login bug` | Adds a to-do. Ones saying *urgent* or *today* go first |
| `done login` | Ticks off the to-do those words match (or `done 2`, its number) |
| `what's pending?` / `what should I do next?` | Shows your list, or the one to start with |
| `remember that the staging server is on port 8080` | Keeps the note. `forget about the staging server` deletes it |
| `brief me` / `wrap up` | Today's briefing, or what you got done and a standup draft to copy |
| `focus for 45 minutes on the report` | Times it. `stop focus` ends it |
| `tell me when example.com is back up` | Watches, and tells you |
| `when I say start work, open Notepad, brief me and focus for 25 minutes` | Offers a routine to save. Then type `start work` |
| `summarize this` / `explain this error` / `make tasks from the copied email` | Works on the text you copied |
| `look at my screen` | Lets you pick part of your screen to ask about |
| anything else | Goes to [Claude chat](#chat-with-claude) |

Start a message with `?` to send it straight to Claude.

**How it understands you.** Common phrasings like those above are read on your PC, at once
and free. If a request is clearly meant for Blip but isn't one it can read for certain
(`remind me next week to renew the domain`), it asks Claude what you mean. Claude may ask
you for a missing time, or tell you Blip can't do it, such as monthly repeats. Check the
time on the card: for a vague one like *Monday morning*, Claude picks a time.

**My stuff** (menu, or the link under the box) lists your to-dos, reminders, notes,
watchers and routines, each with a way to finish or delete it.

### Reminders

A reminder card stays on your list until you choose **Done**, **In 10 min** or
**Tomorrow**. If you close or ignore it, it comes back after a few minutes. Reminders
survive restarts, and one that fell due while Blip was closed shows when it starts. A
hidden Blip comes back for a reminder. Blip can only remind you while it's running.

### Briefing and wrap-up

The first time you're at your PC each day (from 5 AM), Blip shows what's due and where to
start, if you have anything. From 6 PM it offers a wrap-up once, if you got something done:
what you ticked off, focus time and the projects Claude Code finished work in (when
[connected](#claude-code)), what carries over, and a standup draft you can copy. Both are
made on your PC. Turn them off with **Morning briefing and wrap-up**.

### Focus and good timing

During focus time, Blip's eyes turn **amber** and it walks to the nearer bottom corner of
the screen and sits there, leaning back against the screen's edge. It stays awake, holds
nothing and doesn't follow your mouse. If you're typing in that corner, it takes the
other one. It stops its antics and skills, and holds
Claude Code's "done" messages. If you select text, the button still appears, but Blip
doesn't turn or point. It goes back to normal when focus time ends. It still
shows your reminders, anything you asked it to watch, and Claude needing you. When time's
up it asks how it went.

With **Wait while I'm busy or away** ticked (the default), Blip also waits while you're
presenting, in a full-screen app or away (no key or mouse movement for 5 minutes, or a
locked screen). Reminders and alerts appear when you're back, with small news gathered
into one **Catch-up** card.

### Watchers

Blip can tell you when a website comes **up** or goes **down**, a file **appears** or
**changes** (give its full path), or a program **closes** (such as `setup.exe`). It checks
every minute while running, without using Claude, and gives up after 7 days. A site counts
as down after two missed checks.

### Routines

Describe one with `when I say ...`. Blip shows **every step** and saves nothing until you
press **Save**. A step can only open an app, file, folder, web page or mail link; show your
briefing; start focus time; or say a line. A routine can't pass commands to what it opens,
and Blip refuses scripts and installers. Opening a file or a shortcut still does whatever
Windows does with it, so read the steps before you save.

### Copied text and your screen

**Copied text** (menu, or type it) summarizes, explains, translates, drafts a
reply or finds your tasks in the text on your clipboard. Tasks are added only after you
press **Add**. Up to 12,000 characters.

**Ask about my screen** (menu, **Ctrl+Alt+S**, or `look at my screen`): drag a box, check
the preview, type your question and press **Send**. Nothing is sent before that, and Blip
doesn't save the picture. Esc cancels.

### What's kept, and what's sent

- Your reminders, to-dos, notes, watchers, routines and 30 days of finished things are in
  `blip_data.json` in Blip's folder, as plain text. Git ignores it and updates leave it
  alone. Don't keep passwords or other secrets there.
- To understand a free-form request, Claude gets that message and the day and time.
- A **chat** message also tells Claude your notes, open to-dos and coming reminders, so it
  can answer from them. It can't change them.
- Copied text and screen pictures are sent only when you ask. These one-off requests run
  Claude with no tools and aren't saved as chats.
- A website watcher visits the address you gave it.

## Music

Blip plays YouTube Music or Spotify for you. Type in its box:

- **play** *something*, such as "play lofi beats" or "put on AR Rahman": Blip finds the top
  song and YouTube Music carries on with similar ones. "play my liked songs" plays your
  likes, and "play music" picks up where you left off. Add "on spotify" or "on youtube"
  to choose for that one request; otherwise **Music > Play from** decides.
- **pause**, **play**, **next song** (or **skip**), **previous song**, **what's playing**,
  **louder**, **quieter**, **mute**, **show the player**, **hide the player**

The same controls are under **Music** in the menu.

- **Now playing.** When a song starts, Blip names it in a short card. While music plays,
  Blip wears its headphones with the player in hand, music notes drifting up, and dances
  now and then.
- **In Blip's box.** While there's a song, one slim line at the top of the box shows it,
  with previous, play/pause and next buttons.
- **Headphones off.** Headphones that pause when you take them off do that on their own,
  and Blip tells you so (and again when they play on). And if the sound moves from your headphones to the speakers (Bluetooth drops, say),
  Blip pauses the music, then plays again when they come back. Turn this off under
  **Music**.

YouTube Music runs in its own small Microsoft Edge window, with a separate Edge profile in
`%LOCALAPPDATA%\Blip\music-profile`. The first time, it opens on Google's sign-in page:
sign in once so your Premium and playlists work. After that the window hides itself, off the
taskbar too, once a song starts. **Music > Show the player** shows or hides it again. Blip reads and controls the music through Windows' media controls, so
it also shows songs from Spotify or any other player. That reader starts only while your speakers
play something and closes after two quiet minutes, so it costs no memory the rest of the time. To find a song, Blip searches
YouTube for what you typed.

### Spotify

Spotify plays in the same hidden window, as the Spotify web player. It needs **Spotify
Premium** (only Premium lets an app start songs) and a one-time setup, which Blip walks you
through when you first ask for Spotify (or **Music > Set up Spotify**):

1. At the [Spotify developer dashboard](https://developer.spotify.com/dashboard), create an
   app (any name), with the redirect URI `http://127.0.0.1:43879/callback` and **Web API**
   ticked, and copy its **Client ID**.
2. Paste it into Blip. Blip opens Spotify's own sign-in and consent page in the player
   window: agree there. Blip never sees your password, and there's no secret key.

Blip then finds songs with Spotify's search and starts them on the web player. Its sign-in
is kept in `blip_spotify.json` (never in git or updates); **Sign in to Spotify again**
redoes it.

## Improve what you select

Select a sentence or more in another app and a button appears beside it. Which one depends
on the text. Blip stops, turns and tilts its head, moves its eyes to the text and points
at it.

**Where you type: ✨ Improve.** Your text is rewritten **in English**, in a
**professional** tone, and put in its place. A draft in another language comes out in
English. Then:

- **Keep**: leave the new text.
- **Change**: Professional, Friendly, Shorter or Grammar only, or type what to change.
- **Revert**: put your original back.

**Where you read: Translate.** On a web page, a received message or other text you can't
edit, the translation is shown beside it and the page is left alone. **Copy** it, choose
**Other language…** for this once, or **Read it all** when it's long. It translates
into **English** until you choose another language.

Ignore the button for 10 seconds, or click or switch away, and it goes and Blip carries
on. If you move on from a finished rewrite, the new text stays.

**Make it yours** under **Settings → Selected text** in the menu:

- **Where you type**: the tone **Improve** uses. The result is always English.
- **Translate into**: the language you read in: English, Hindi, Telugu, Tamil, Kannada,
  Malayalam, Marathi, Bengali, Spanish, French, German, Japanese, Chinese (Simplified),
  Arabic, or type another.
- **Offer help with text I select**: turn the whole feature off.

How good a translation is depends on the [AI service](#ai-service). Check it before you
rely on it for anything that matters. Blip goes by what the app says about whether text
can be edited; an app that gets that wrong gets the wrong button.

**What's read and sent.** Right after a mouse drag, a double click, letting go of Shift or
Ctrl+A, Blip asks Windows (through the accessibility interface screen readers use) what's
selected. It doesn't read what you type, and keeps and logs none of the text. Nothing goes
to the [AI service](#ai-service) until you click **Improve** or **Translate**.

**Never offered** in password boxes, terminals or common password managers, for fewer than
two words or 12 characters (4 characters in writing without spaces, such as Japanese,
Chinese or Thai), for more than 6,000 characters, or while you're presenting or
full screen.

**Replacing safely.** Blip pastes only if the same window is in front with the same text
selected. For **Change** and **Revert** it must find its own text again without doubt;
if you've edited it, you get a **Copy** button instead. Text that can't be edited, such as
a web page, gets a suggestion to copy. Your clipboard is saved and put back, and the
passing use is kept out of clipboard history. If an app never shows the pasted text, the
new version stays on your clipboard and Blip says so (Ctrl+Z undoes in most apps).

**Limits.**

- Only apps that report their selection to Windows work. Rich text boxes and Edge's text
  boxes, web editors and pages did in testing. Old-style plain Windows text boxes don't.
- Pasting is plain text, so bold, links and other formatting in the selection are lost.
- Apps run as administrator can't be pasted into.
- Terminals built into other apps are recognised by what they report; check before you
  rely on that in your editor.
- Tested with a real mouse, paste and clipboard on a test page in Edge. **Not yet
  tested:** Word, Outlook, Teams, Chrome and other apps.

## AI service

Blip thinks with **Claude** unless you pick another under **Settings → AI service** in its menu. Each
one runs through its own command-line tool and your own sign-in, and counts against that
plan. The choice covers Blip's lines, rewrites, understanding free-form requests, copied
text, screen questions and chat. Where this README says Claude for those, read the
service you chose. Blip never switches to another service by itself.

| Service | Needs | Chat | Screen pictures | Tested |
| --- | --- | --- | --- | --- |
| **Claude** (default) | `claude`, signed in | Answers and tasks, with **Allow** / **Deny** | Yes | Yes |
| **ChatGPT (Codex)** | `codex`, then `codex login` | Answers only | Yes | Yes, with Codex CLI 0.172.0 |
| **Antigravity** | `agy`, signed in | Answers only | No | Yes, with version 1.5.6 |
| **GitHub Copilot** | `copilot`, then `copilot login` | Answers only | No | **No** |

**Answers only** means that chat can't read your files, run commands or open in an app.
Blip keeps that conversation in memory, so quitting, **New chat** or switching forgets it.
Claude Code alerts and mini Blips are about your Claude Code sessions, whichever service
you pick.

Switching away from Claude asks you to confirm, because your text then goes to that
company. Copied text and pictures can carry hidden instructions, so Blip turns off what it
can in each tool:

- **Claude:** no tools for one-off questions.
- **ChatGPT (Codex):** read-only sandbox, web search and its acting features off, your
  Codex config and rules ignored, nothing saved as a session. A screen picture goes through
  a temporary file that's deleted after the question. In testing it couldn't read or write
  a file or search the web.
- **Antigravity:** rules added for Blip's runs only block its file, command, web-page and
  MCP tools; your own settings aren't changed. In testing that stopped reading and writing
  files, including through helper agents, `@file` mentions and browser requests.
  **Web search stayed on**, so hidden text could make it search for what you copied.
  Without Blip's rules it read and wrote files without asking. It also keeps its own record
  of every question, and its own global instructions still apply.
- **GitHub Copilot:** asked to use no tools, following GitHub's documentation. **None of
  this has been tested.**

These protections rely on each tool's own options, which an update of that tool could
change. For anything sensitive, Claude or ChatGPT are the tighter choices.

**Models.** Claude uses `claude-sonnet-5-5` (change it with `BLIP_MODEL`). The others use
their tool's default. To pick one, add it to `blip_settings.json` while Blip is closed:
`"models": {"antigravity": "gemini-3.8-flash-medium"}`.

**Adding a service:** write a `Provider` in `blip_providers.py`, giving the command to run
and how to read its answer.

## Out of your way

- **Typing:** if Blip or its card would cover your typing cursor, it hurries to one side,
  leaving room for what you've typed and what comes next, and doesn't wander back.
- **Over the top:** when its stroll heads for your typing cursor, it takes off well short
  of it and jumps right over. If there's nowhere to land, or the cursor is too high, it
  turns back. It also hops over the cursor when the only way out is past it.
- **Mouse:** rest the pointer on Blip for about a second without clicking and it steps
  aside. Move onto it and click as usual, and it stays put.
- **Sharing your screen:** when Teams or Zoom shares a whole screen, Blip leaps to one of
  your other screens and stays off the shared one, even if you drag it back. While any
  screen is shared (a browser meeting too, which doesn't say which screen), Blip and its
  cards are also left out of the share: you still see them, the others don't. Turn it off
  under **Settings > Keep off screens I'm sharing**.

For this, Blip only asks Windows **where** the typing cursor is, never what you type or
what's in the window. Browsers, apps built on them (such as VS Code, Slack and the Claude app) and
classic Windows text boxes usually say. Some apps don't, and there Blip can't tell.

## Chat with Claude

Click Blip, type a question or a task for Claude and press **Enter** (Shift+Enter adds a line, Esc
closes the box and keeps what you typed). Blip types on its laptop while Claude works, says
what it's doing, and then shows **only Claude's latest reply** on its card, with:

- **Reply:** opens the box again to carry on
- **Open in Claude:** opens the whole conversation in the Claude desktop app
- **Copy:** copies the full reply, including anything the card cut short

**Stop** on the working card ends the current message. Click Blip while it's working to bring
that card back.

**One conversation.** It's a normal Claude Code session named **Blip**. Blip keeps using it,
even after a restart, until you choose **New chat**. You can carry on in the Claude app, and
Blip's next message follows on from there. Use one at a time: don't send from both while
either is still answering. A reply to something you type in Blip may not appear in an
already open app window straight away.

**Tasks need your OK.** When Claude wants to do something that needs permission, such as
changing a file or running a command, Blip's card says **Claude needs your OK** with
**Allow** and **Deny**. Each Allow covers that one request. If the request is too long for
the card, there's no Allow until you've opened it with **See all**. Reading files in the task
folder and anything your Claude Code settings already allow run without asking.

**The task folder** is the folder that holds Blip's own folder, until you pick another with
**Chat → Choose the folder for tasks**. Changing it starts a new chat. Claude Code
uses that folder's own settings, hooks and `CLAUDE.md` without showing its usual "do you
trust this folder?" question, so only choose folders you trust.

The chat uses your usual Claude Code setup, with [Blip's model](#about-the-lines), and counts
against your Claude usage. A message you send from the Claude app uses the model chosen there.

## Draft helper

Improve any text without pasting it into a chat:

1. Copy your draft (Ctrl+C) from anywhere.
2. Press **Ctrl+Alt+I**, or right-click Blip → **Copied text → Rewrite it** and pick a style:
   Improve it or Fix grammar only. For anything else, such as shorter or friendlier, use
   **Chat** (below).
3. Blip types on its laptop for a few seconds, then puts the rewrite on your clipboard.
   Press Ctrl+V to paste.

The card that appears has **Chat**, **Try again** (another version) and **Undo** (puts your
original back on the clipboard).

**Chat** opens a window for going back and forth. Type what you want changed, such as
"shorter", "less formal" or "mention Friday", and press Enter (Shift+Enter adds a line).
Blip rewrites its latest version to match, remembering your earlier feedback, and puts the
new one on your clipboard. Every version stays in the chat. You can also edit the newest one
by hand: **Copy latest** copies it, and your next feedback builds on your edits. Reopen the
chat from **Copied text → Rewrite it → Open the draft chat**. A new rewrite starts a new chat,
and quitting Blip forgets it.

Nothing is sent to Claude until you ask. Each rewrite or piece of feedback is one Claude
request. Drafts up to 12,000 characters.

## Accessories

Blip holds one accessory at a time. Every few minutes it hops and swaps to a different one.

- **Laptop:** open on the floor beside Blip, which leans over and types; tucked shut
  under its arm while walking.
- **Phone:** held up, with notification cards on its screen.
- **Music player:** wired to its headphones, with a little equaliser.
- **Coffee mug:** with steam rising.

While walking, Blip carries it out ahead in its leading hand and swings the other arm.
It also picks one up when it fits the moment: the laptop while it's working on something,
the phone when Claude Code needs you, the music player while it dances.

**Faces:** normal, happy, love, excited, wink, smug, curious, thinking, surprised,
worried, sad, crying, angry, dizzy, sleeping and loading.

Every 25–70 seconds it does something on its own:

- **Thinks** (dots over its head), then shares an AI thought
- **Glitches**, then apologizes for what it hallucinated
- **Naps** because it's "rate limited"
- **Dances**
- **Loads** with spinning eyes
- **Rides a skateboard** across the screen
- **Takes a corner break**: strolls to a bottom corner, sits with its back against the
  screen's edge and dozes (Zzz, wakes if your mouse comes near) or thinks, then gets up
  (also in **Fun → Skills → Take a corner break**)
- **Moonwalks**: faces one way and glides the other, up on its toes (also in **Fun → Skills → Moonwalk**)
- **Pulls a face** (heart eyes, a wink, a scowl, tears...) and sometimes explains it

Tick **Settings → Quiet mode** in the right-click menu to stop the random antics.

## Skills: add your own moves

Blip can learn new dances, moves and routines without an update. Each one is a small JSON
file: drop it in `my_skills` (right-click Blip, **Fun**, **Skills**, **Open my skills folder**) and
Blip picks it up while running. It comes with **Skipping** (ten turns of a skipping
rope), **The Robot**, **Disco**, **Floss**, **Big wave** and **Stretch break**. A skill can run from the menu, at random, on a timer, at
a time of day or when Claude Code finishes. Skills are data, never code.
See [docs/skills.md](docs/skills.md) to write one, or ask Claude to write it for you.

## Updates

Blip keeps itself up to date from this repo's
[GitHub releases](https://github.com/pramodkumar3901/Desktop_Assistant/releases). Shortly
after it starts, and every 6 hours after that, it checks for a newer release:

1. It says the new version is out and downloads it, with a progress bar over its laptop
   (click Blip to see how far it's got).
2. It waits until you're not busy: no draft, chat, Claude session, mini Blips or open menu.
3. It says it's installing, walks out through a door, swaps in the new files and
   restarts.
4. It walks back in through a door saying which version it is now, with the release's
   first note.

The download is checked before anything is replaced, and the old files are kept in
`.update_backup/`. Your settings are never touched. If the folder is a **git clone**, Blip
fast-forwards it to the release tag instead, but only when it's on `main` with no changes
of yours. Otherwise it just tells you a new version is out, with a link to what's new.

Right-click Blip → **Settings → Updates** shows the version, turns **Update automatically** off or on
and has **Check for updates now**.

**Making a release:** bump `VERSION` near the top of `blip.pyw`, merge it, then publish a
release tagged to match:

```
gh release create v1.1.0 --title "Blip 1.1.0" --notes "- What changed, first line is what Blip says"
```

## Needs

- Windows and Python 3 (standard library only, nothing to install). No Python? Download
  the [installer](https://github.com/pramodkumar3901/Desktop_Assistant/releases/download/installer/Blip-windows.zip) instead: it brings its own Python
- The `claude` command, signed in, or another [AI service](#ai-service)
- For [music](#music): Microsoft Edge and a YouTube Music account

### Blip's own Python

No Python? Download the **[installer](https://github.com/pramodkumar3901/Desktop_Assistant/releases/download/installer/Blip-windows.zip)** (about 15 MB), unzip it anywhere and
double-click **`Start Blip.cmd`**. It has a `runtime` folder with just the parts of Python
that Blip uses (about 37 MB unzipped), and on its first run it updates itself to the
latest version. In a copy with Python, make the same folder with
`python tools\make_runtime.py`.

With it, Blip runs as **Blip.exe**, so that's its name in Task Manager's **Details** tab.
Blip.exe is an unchanged copy of Python's signed launcher, so Windows (and Smart App
Control) still trusts it; that's also why the **Processes** tab still calls it "Python".
Updates leave the folder alone.

## Dialogue language

**Settings > Dialogue language** switches Blip's chatter between English and Malayalam:
jokes, thoughts, reactions, greetings, the built-in skills' lines and the lines the AI
writes. Menus, buttons, errors, chat and alert details stay in English. The built-in
Malayalam lines are in `blip_malayalam.py`. Malayalam cards stay up 2 seconds longer.

Malayalam lines the AI writes are also saved in `blip_lines_ml.json` (up to 100 of each
kind) and reused when the AI can't be reached.

## About the lines

- Claude writes them, through `claude -p` with tools and customizations turned off.
- One call fetches 4 lines of each kind, plus 3 for each reaction (after a moonwalk, a
  parachute landing, waking up, walking in through the door...), in about 20–60 seconds.
  Until they arrive, reactions use built-in lines.
- **Humour** is mixed: each line gets a style at random (gentle, nerdy, absurd, dry or
  punny), now and then two blended.
- Blip remembers the last 60 things it said (`blip_recent.json`) and asks Claude not to
  repeat them or reuse their jokes, and drops any line that does.
- A call happens at startup and when you ask for a line that has run out.
  Random antics only trigger one at most every 10 minutes; in between they
  fall back to built-in lines. These calls count against your Claude usage.
- For these lines, the only things sent are the day and time and Blip's own recent lines (plus
  fixed instructions about what to write). Blip does not
  record your keyboard. It reads the clipboard only when you ask for a rewrite or for help
  with copied text, and takes a picture of your screen only when you
  [ask about it](#copied-text-and-your-screen).
  [Chat](#chat-with-claude) is different: it's a full Claude Code session, so it sends what
  you type, and Claude can read files in the task folder.
- With Claude, Blip uses `claude-sonnet-5-5` for its lines, rewrites and chat. Set the
  `BLIP_MODEL` environment variable to use another one. For other services, see
  [AI service](#ai-service).
- If a call fails, Blip says so and writes the reason to `blip.log`.

## Claude Code

Right-click Blip → **Settings → Claude Code** → **Connected to Claude Code**. This works for Claude
Code in the terminal and in the desktop app (both read the same settings). Once connected:

- **Working:** while Claude works on your prompt, Blip types on its laptop.
- **Done:** Blip hops and says which project is ready.
- **Needs you:** Blip waves its phone for 25 seconds when a session asks permission or
  waits for your answer.
- Each card says where it came from: **Terminal**, **Desktop app** or **VS Code**.
- **Claude can talk through Blip:** ask Claude things like "ping me through Blip when the
  tests pass". New sessions are told how, and run `blip_say.py`. You can run it yourself
  too: `python blip_say.py "Lunch!"`.

**Mini Blips (one per session).** When more than one session is working at once, Blip
takes the first and calls in a small clone of itself for each extra one (up to 6), which
walks in through a door at the nearer corner. A clone sits beside Blip typing on its laptop; click it to see its project and how long
it's been working. When its session needs you, the clone waves its phone. When the
session finishes, the clone tells you, hangs around for a few seconds, then walks out
through a door at the nearer corner. Right-click a clone to send it home early. Turn the feature off
with **Settings → Claude Code → A mini Blip for each extra session**; Blip then reports every
session itself.

The same menu has **Show alerts** (mute without disconnecting) and **Help and test
alert**, which explains what Blip does with Claude Code and has a **Send a test alert**
button.

How it works:

- Connecting adds `blip_hook.py` hooks to `~/.claude/settings.json` (UserPromptSubmit,
  Stop, Notification, SessionStart, SessionEnd) and leaves every other setting and hook
  alone. Disconnecting removes only Blip's hooks. Before each change the old file is
  saved as `settings.json.blip-backup`.
- New sessions pick up the change; sessions already open may need a restart.
- The hooks pass the event to Blip on this PC only. They run in the background (the
  SessionStart one takes a moment) and do nothing if Blip isn't running.
- Blip writes its random port and a secret token to `blip_alerts.json`; only a message
  with that token is accepted.

## Screens

Blip walks along the bottom of every screen, just above the taskbar, turned three-quarters
toward where it's going (it turns back to face you when it stops). At an edge shared
with another screen it leaps across and lands on that screen's floor; at an outer edge it
hops and turns around. You can also drag it onto another screen. It resizes to match each
screen's display scaling, and notices screens being plugged in or rearranged.
