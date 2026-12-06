# disc_music_bot

A small Discord bot that plays music in voice and stage channels from YouTube links, YouTube searches, or Spotify track links. Spotify audio is DRM-locked, so a Spotify link is looked up by its song name and played from YouTube.

It can also auto-delete messages in chosen channels (this was the separate message-delete-bot): user messages after 1 second, bot messages after 5 seconds.

## Commands

Each command works as a slash command (`/play`) or with the `!` prefix (`!play`).

| Command | What it does |
|---|---|
| `/play <YouTube link, Spotify track link, or search words>` | Plays the song now, or adds it to the queue if one is already playing |
| `/skip` | Skips the current song |
| `/queue` | Shows the queue |
| `/volume [0-100]` | Sets the volume (kept for later songs), or shows it if you leave out the number |
| `/stop` | Clears the queue and leaves the channel |

Join a voice or stage channel before you use `/play`.

## Setup

### 1. Create the Discord bot

1. Go to https://discord.com/developers/applications and create a new application.
2. Open **Bot**, turn on **Message Content Intent**, and copy the token. Keep the token secret.
3. Open **OAuth2 → URL Generator** and tick:
   - Scopes: `bot` and `applications.commands`
   - Bot permissions: Connect, Speak, Send Messages, Read Message History, and **Manage Messages** for auto-delete. Add **Mute Members** if you want the bot to speak in stage channels.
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
# Optional: comma-separated channel IDs whose messages get auto-deleted
TARGET_CHANNEL_IDS=123456789012345678,234567890123456789
# Optional: show the bot as offline
INVISIBLE=true
```

To get a channel ID, turn on **Developer Mode** in Discord (Settings → Advanced), then right-click the channel → **Copy Channel ID**.

Then start the bot from this folder:

```powershell
.\.venv\Scripts\python bot.py
```

The slash commands register when the bot starts. They can take a few minutes to show up in Discord the first time.

## Limits

- Discord doesn't let bots join DM or group calls, and bots can't stream video. The bot plays audio only, in server voice and stage channels.
- Only single Spotify tracks work. Spotify playlist and album links don't.
- Auto-delete also deletes the bot's own replies in those channels after 5 seconds.
- The queue is kept in memory and is lost when the bot restarts.
- YouTube stream links expire after a few hours, so a song that waits that long in the queue may fail to play.
- If YouTube playback stops working, update yt-dlp: `.\.venv\Scripts\python -m pip install -U yt-dlp`
