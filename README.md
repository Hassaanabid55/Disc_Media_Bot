# disc_music_bot

A small Discord bot that plays music in voice and stage channels from YouTube links, YouTube searches, or Spotify track, playlist and album links. Spotify audio is DRM-locked, so a Spotify link is looked up by its song name and played from YouTube.

It can also auto-delete messages in chosen channels (this was the separate message-delete-bot): user messages after 1 second, bot messages after 5 seconds.

It can post the free Epic Games Store games in a chosen channel, either as soon as a new one goes free or on a daily or weekly schedule.

## Commands

Each command works as a slash command (`/play`) or with the `!` prefix (`!play`).

| Command | What it does |
|---|---|
| `/play <YouTube link, Spotify track/playlist/album link, or search words>` | Plays the song now, or adds it to the queue if one is already playing. A Spotify playlist or album plays on shuffle and repeats until you give another one; songs added to it on Spotify join the shuffle within a minute. Single songs you `/play` go ahead of the playlist |
| `/skip` | Skips the current song |
| `/queue` | Shows the queue |
| `/volume [0-100]` | Sets the volume (kept for later songs), or shows it if you leave out the number |
| `/stop` | Clears the queue and leaves the channel |
| `/freegame` | Shows the games that are free on Epic right now |
| `/help` | Lists all commands and how to use them |

### Settings (need the Manage Server permission)

Settings are saved per server in `settings.json`, so they survive restarts.

| Command | What it does |
|---|---|
| `/epicchannel [#channel]` | Sends free game alerts to that channel. Leave it empty to turn alerts off |
| `/epicschedule <new\|daily\|weekly> [HH:MM] [day]` | When to send alerts. `new` posts each giveaway once, as soon as it goes free (checked every 30 minutes). `daily` and `weekly` post the current free games at that time, in **UTC** (default 17:00, Thursday) |
| `/autodelete <#channel>` | Turns auto-delete on or off for a channel |
| `/settings` | Shows this server's settings |

Example: `/epicchannel #free-games` then `/epicschedule weekly 17:00 thursday`. Epic swaps its free games on Thursdays at 16:00 UTC.

Join a voice or stage channel before you use `/play`.

## Setup

### 1. Create the Discord bot

1. Go to https://discord.com/developers/applications and create a new application.
2. Open **Bot**, turn on **Message Content Intent**, and copy the token. Keep the token secret.
3. Open **OAuth2 → URL Generator** and tick:
   - Scopes: `bot` and `applications.commands`
   - Bot permissions: View Channels, Send Messages, **Embed Links** (for `/help`, `/freegame` and game alerts), Connect, Speak, and **Manage Messages** for auto-delete. Add **Mute Members** if you want the bot to speak in stage channels.
4. Open the generated link and invite the bot to your server.

### 2. Install the requirements (Windows)

You need Python 3.10 or newer, plus ffmpeg (plays the audio) and Deno (needed by yt-dlp for YouTube):

```powershell
winget install Gyan.FFmpeg
winget install DenoLand.Deno
```

Open a new terminal after installing them so they're on your PATH. Then, in this folder:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

### 3. Run it

Put your token in the `.env` file in this folder (it's gitignored):

```
DISCORD_TOKEN=your-token-here
# Optional: show the bot as offline
INVISIBLE=true
```

Then start the bot from this folder:

```powershell
.\.venv\Scripts\python bot.py
```

The slash commands register when the bot starts. They can take a few minutes to show up in Discord the first time.

## Limits

- Discord doesn't let bots join DM or group calls, and bots can't stream video. The bot plays audio only, in server voice and stage channels.
- Spotify playlists must be public. Each song is looked up on YouTube when its turn comes, so a song YouTube can't find is skipped with a message. A new playlist starts after the current song; use `/skip` to start it now. YouTube playlist links play only their first video.
- Auto-delete also deletes the bot's own replies in those channels after 5 seconds.
- A channel can't be both the free game alert channel and an auto-delete channel, or the alerts would vanish.
- If the bot is offline at a scheduled time, it sends that alert when it comes back.
- The queue is kept in memory and is lost when the bot restarts.
- YouTube stream links expire after a few hours, so a song that waits that long in the queue may fail to play.
- If YouTube playback stops working, update yt-dlp: `.\.venv\Scripts\python -m pip install -U yt-dlp`
