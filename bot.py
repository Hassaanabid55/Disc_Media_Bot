import asyncio
import json
import os
import urllib.parse
import urllib.request

import discord
import yt_dlp
from discord.ext import commands

YDL = yt_dlp.YoutubeDL({
    "format": "bestaudio/best", "noplaylist": True, "default_search": "ytsearch", "quiet": True,
    # shortcut: YouTube 403s stream links from yt-dlp's default clients (tested 2026-12); if songs go silent again, re-test clients.
    "extractor_args": {"youtube": {"player_client": ["visionos", "tv_simply"]}},
})
FFMPEG = {"before_options": "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5", "options": "-vn"}

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)
queues = {}  # guild id -> [(title, stream_url)]
volumes = {}  # guild id -> 0.0-1.0, kept across songs
# Auto-delete (merged from message-delete-bot): messages in these channels are deleted after a delay.
AUTO_DELETE_CHANNELS = set()  # filled from TARGET_CHANNEL_IDS at startup
USER_DELETE_DELAY, BOT_DELETE_DELAY = 1, 5  # seconds


def resolve(query):
    if "open.spotify.com/track" in query:
        # Spotify audio is DRM-locked, so look up the track name and play it from YouTube.
        with urllib.request.urlopen("https://open.spotify.com/oembed?url=" + urllib.parse.quote(query, safe="")) as r:
            query = json.load(r)["title"]
    info = YDL.extract_info(query, download=False)
    if "entries" in info:
        info = info["entries"][0]
    # shortcut: stream URLs expire after a few hours, so very long queues may fail; re-extract at play time if that matters.
    return info["title"], info["url"]


def play_next(ctx, announce=True):
    q = queues.get(ctx.guild.id)
    if not q or not ctx.voice_client or not ctx.voice_client.is_connected():
        return
    title, url = q.pop(0)

    def after(error):
        if error:
            print(f"Playback error for {title}: {error!r}")
        play_next(ctx)

    source = discord.PCMVolumeTransformer(discord.FFmpegPCMAudio(url, **FFMPEG), volumes.get(ctx.guild.id, 0.5))
    ctx.voice_client.play(source, after=after)
    if announce:
        # channel.send, not ctx.send: a slash command's reply token expires after 15 minutes.
        asyncio.run_coroutine_threadsafe(ctx.channel.send(f"Now playing: **{title}**"), bot.loop)


@bot.event
async def setup_hook():
    await bot.tree.sync()  # registers the /slash versions of the commands


@bot.listen()
async def on_ready():
    print(f"Logged in as {bot.user}")
    if os.environ.get("INVISIBLE", "").lower() in ("1", "true", "yes"):
        await bot.change_presence(status=discord.Status.invisible)


@bot.listen("on_message")  # listen, not event, so prefix commands still run
async def auto_delete(message):
    if message.channel.id in AUTO_DELETE_CHANNELS:
        await message.delete(delay=BOT_DELETE_DELAY if message.author.bot else USER_DELETE_DELAY)


@bot.hybrid_command(help="Play a YouTube/Spotify track link or search YouTube")
async def play(ctx, *, query: str):
    if not ctx.author.voice:
        return await ctx.send("Join a voice or stage channel first.")
    await ctx.defer()  # YouTube lookup can take longer than the 3s slash-command limit
    if not ctx.voice_client:
        channel = ctx.author.voice.channel
        await channel.connect()
        if isinstance(channel, discord.StageChannel):
            await ctx.guild.me.edit(suppress=False)  # become a speaker (needs Mute Members permission)
    title, url = await asyncio.to_thread(resolve, query)
    queues.setdefault(ctx.guild.id, []).append((title, url))
    if ctx.voice_client.is_playing() or ctx.voice_client.is_paused():
        await ctx.send(f"Queued: **{title}**")
    else:
        play_next(ctx, announce=False)
        await ctx.send(f"Now playing: **{title}**")


@bot.hybrid_command(help="Skip the current song")
async def skip(ctx):
    if ctx.voice_client:
        ctx.voice_client.stop()  # triggers play_next via the after callback
    await ctx.send("Skipped.")


@bot.hybrid_command(help="Stop, clear the queue and leave")
async def stop(ctx):
    queues.pop(ctx.guild.id, None)
    if ctx.voice_client:
        await ctx.voice_client.disconnect()
    await ctx.send("Stopped.")


@bot.hybrid_command(help="Show the queue")
async def queue(ctx):
    q = queues.get(ctx.guild.id)
    await ctx.send("\n".join(f"{i}. {t}" for i, (t, _) in enumerate(q, 1)) if q else "Queue is empty.")


@bot.hybrid_command(help="Set volume 0-100, or show it if no number is given")
async def volume(ctx, level: int = None):
    if level is None:
        return await ctx.send(f"Volume: {round(volumes.get(ctx.guild.id, 0.5) * 100)}%")
    if not 0 <= level <= 100:
        return await ctx.send("Volume must be between 0 and 100.")
    volumes[ctx.guild.id] = level / 100
    if ctx.voice_client and isinstance(ctx.voice_client.source, discord.PCMVolumeTransformer):
        ctx.voice_client.source.volume = level / 100  # change the song that's playing now
    await ctx.send(f"Volume set to {level}%.")


@bot.event
async def on_command_error(ctx, error):
    await ctx.send(f"Error: {error}")


if __name__ == "__main__":
    if os.path.exists(".env"):  # KEY=value lines; .env wins over stale terminal variables
        for line in open(".env", encoding="utf-8"):
            k, sep, v = line.strip().partition("=")
            if sep and not k.startswith("#"):
                os.environ[k.strip()] = v.strip().strip('"')
    AUTO_DELETE_CHANNELS.update(int(c) for c in os.environ.get("TARGET_CHANNEL_IDS", "").split(",") if c.strip())
    bot.run(os.environ["DISCORD_TOKEN"])
