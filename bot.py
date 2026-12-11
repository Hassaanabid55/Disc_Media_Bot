import asyncio
import json
import os
import random
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Literal
import urllib.parse
import urllib.request

import discord
import yt_dlp
from discord import app_commands
from discord.ext import commands, tasks

YDL = yt_dlp.YoutubeDL({
    "format": "bestaudio/best", "noplaylist": True, "default_search": "ytsearch", "quiet": True,
    # shortcut: YouTube 403s stream links from yt-dlp's default clients (tested 2026-12); if songs go silent again, re-test clients.
    "extractor_args": {"youtube": {"player_client": ["visionos", "tv_simply"]}},
})
FFMPEG = {"before_options": "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5", "options": "-vn"}

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents, help_command=None,  # our /help replaces the prefix-only default
                   allowed_mentions=discord.AllowedMentions.none())  # never ping anyone, even if a song title says @everyone
queues = {}  # guild id -> [(title, stream_url)], songs asked for one by one; they play before the playlist
playlists = {}  # guild id -> {url, songs, upcoming, checked}: the Spotify playlist on shuffle, until another is given
volumes = {}  # guild id -> 0.0-1.0, kept across songs
USER_DELETE_DELAY, BOT_DELETE_DELAY = 1, 5  # seconds, for auto-delete channels
EPIC_URL = "https://store-site-backend-static-ipv4.ak.epicgames.com/freeGamesPromotions?locale=en-US&country=US&allowCountries=US"
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
# Per-server settings, changed with the settings commands. Keys are guild ids as strings (JSON keys).
# epic_channel, epic_mode (new/daily/weekly), epic_day, epic_time (HH:MM UTC), epic_posted, epic_last, delete_channels
SETTINGS_FILE = "settings.json"
SETTINGS = json.load(open(SETTINGS_FILE, encoding="utf-8")) if os.path.exists(SETTINGS_FILE) else {}
epic_cache = {"at": 0, "games": []}


def guild_settings(guild_id):
    return SETTINGS.setdefault(str(guild_id), {"epic_mode": "new", "epic_day": "thursday", "epic_time": "17:00", "epic_posted": [], "delete_channels": []})


def save_settings():
    with open(SETTINGS_FILE + ".tmp", "w", encoding="utf-8") as f:
        json.dump(SETTINGS, f, indent=1)
    os.replace(SETTINGS_FILE + ".tmp", SETTINGS_FILE)  # a crash mid-write can't wipe the settings


SPOTIFY_LIST = re.compile(r"open\.spotify\.com/(?:intl-[\w-]+/)?(playlist|album)/(\w+)")


def spotify_list(url):
    """Song names ("title - artists") of a Spotify playlist or album, read from its public embed page."""
    kind, spotify_id = SPOTIFY_LIST.search(url).groups()
    req = urllib.request.Request(f"https://open.spotify.com/embed/{kind}/{spotify_id}", headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        page = r.read().decode("utf-8")
    # shortcut: relies on Spotify's embed page layout (no API key needed); if playlists break, switch to the Spotify Web API.
    data = json.loads(re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', page).group(1))
    tracks = data["props"]["pageProps"]["state"]["data"]["entity"]["trackList"]
    return [f"{t['title']} - {t['subtitle']}".replace("\xa0", " ") for t in tracks]


def resolve(query):
    if re.search(r"open\.spotify\.com/(?:intl-[\w-]+/)?track/", query):
        # Spotify audio is DRM-locked, so look up the track name and play it from YouTube.
        with urllib.request.urlopen("https://open.spotify.com/oembed?url=" + urllib.parse.quote(query, safe="")) as r:
            query = json.load(r)["title"]
    info = YDL.extract_info(query, download=False)
    if "entries" in info:
        info = info["entries"][0]
    # shortcut: stream URLs expire after a few hours, so very long queues may fail; re-extract at play time if that matters.
    return info["title"], info["url"]


def refresh_playlist(pl):
    """Pick up songs added to or removed from the Spotify playlist since we last looked."""
    if time.time() - pl["checked"] < 60:
        return
    pl["checked"] = time.time()
    try:
        songs = spotify_list(pl["url"])
    except Exception as error:  # Spotify unreachable: keep playing what we have
        print(f"Playlist refresh failed: {error!r}")
        return
    pl["upcoming"] = [n for n in pl["upcoming"] if n in songs]
    for name in songs:
        if name not in pl["songs"]:
            pl["upcoming"].insert(random.randint(0, len(pl["upcoming"])), name)
    pl["songs"] = songs


def play_next(ctx, announce=True, tries=0):
    """Start the next song. Blocking (Spotify/YouTube lookups): call it from a thread, never the event loop."""
    if not ctx.voice_client or not ctx.voice_client.is_connected():
        return
    q, pl = queues.get(ctx.guild.id), playlists.get(ctx.guild.id)
    if q:
        title, url = q.pop(0)
    elif pl:
        refresh_playlist(pl)
        if not pl["upcoming"]:  # played them all: shuffle again
            pl["upcoming"] = random.sample(pl["songs"], len(pl["songs"]))
        if not pl["upcoming"]:
            return
        title, url = pl["upcoming"].pop(0), None
    else:
        return
    if url is None:
        try:
            title, url = resolve(title)
        except Exception as error:
            print(f"Couldn't find {title}: {error!r}")
            asyncio.run_coroutine_threadsafe(ctx.channel.send(f"Couldn't find **{title}**, skipping it."), bot.loop)
            if tries < 10:  # don't spin forever on a playlist YouTube can't find anything from
                return play_next(ctx, announce, tries + 1)
            return

    def after(error):
        if error:
            print(f"Playback error for {title}: {error!r}")
        play_next(ctx)

    source = discord.PCMVolumeTransformer(discord.FFmpegPCMAudio(url, **FFMPEG), volumes.get(ctx.guild.id, 0.5))
    ctx.voice_client.play(source, after=after)
    if announce:
        # channel.send, not ctx.send: a slash command's reply token expires after 15 minutes.
        asyncio.run_coroutine_threadsafe(ctx.channel.send(f"Now playing: **{title}**"), bot.loop)
    return title


def epic_free_games():
    with urllib.request.urlopen(EPIC_URL, timeout=30) as r:
        elements = json.load(r)["data"]["Catalog"]["searchStore"]["elements"]
    games = []
    for e in elements:
        offers = [o for g in (e.get("promotions") or {}).get("promotionalOffers", []) for o in g["promotionalOffers"]]
        # a 0% "discount" setting is how Epic marks a free giveaway; real sales have e.g. 70
        offer = next((o for o in offers if o["discountSetting"]["discountPercentage"] == 0), None)
        if not offer:
            continue
        slug = next((m["pageSlug"] for m in (e.get("offerMappings") or []) + ((e.get("catalogNs") or {}).get("mappings") or []) if m.get("pageSlug")), None)
        image = next((i["url"] for i in e["keyImages"] if i["type"] in ("OfferImageWide", "DieselStoreFrontWide")), None)
        games.append({
            "key": e["id"] + offer["startDate"],  # same game can be free again in a later week
            "title": e["title"],
            "url": f"https://store.epicgames.com/en-US/p/{slug}" if slug else "https://store.epicgames.com/en-US/free-games",
            "image": image,
            "ends": int(datetime.fromisoformat(offer["endDate"].replace("Z", "+00:00")).timestamp()),
        })
    return games


async def current_free_games():
    if time.time() - epic_cache["at"] > 1800:  # ask Epic at most every 30 minutes
        epic_cache["games"] = await asyncio.to_thread(epic_free_games)
        epic_cache["at"] = time.time()
    return epic_cache["games"]


def game_embed(g):
    embed = discord.Embed(title=g["title"], url=g["url"], description=f"Free on Epic Games until <t:{g['ends']}:F>", color=0x2A2A2A)
    if g["image"]:
        embed.set_image(url=g["image"])
    return embed


def last_slot(gs, now):
    """The most recent scheduled time at or before now, for daily/weekly mode."""
    h, m = map(int, gs["epic_time"].split(":"))
    slot = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if gs["epic_mode"] == "weekly":
        slot -= timedelta(days=(slot.weekday() - DAYS.index(gs["epic_day"])) % 7)
    if slot > now:
        slot -= timedelta(days=7 if gs["epic_mode"] == "weekly" else 1)
    return slot


@tasks.loop(minutes=1)
async def epic_check():
    now = datetime.now(timezone.utc)
    due = [(gid, gs) for gid, gs in SETTINGS.items() if gs.get("epic_channel") and (
        gs["epic_mode"] == "new" or gs.get("epic_last", "") < last_slot(gs, now).isoformat())]
    if not due:
        return
    try:
        games = await current_free_games()
    except Exception as error:  # Epic down or changed: the next minute tries again (after the cache window)
        epic_cache["at"] = time.time()
        print(f"Epic free games check failed: {error!r}")
        return
    for gid, gs in due:
        # "new" posts each giveaway once; daily/weekly post everything that's free at the scheduled time
        to_post = [g for g in games if g["key"] not in gs["epic_posted"]] if gs["epic_mode"] == "new" else games
        channel = bot.get_channel(gs["epic_channel"])
        if channel and to_post:
            try:
                await channel.send("🎮 **Free on Epic Games!**", embeds=[game_embed(g) for g in to_post[:10]])
            except discord.HTTPException as error:  # e.g. no permission there; don't stop other servers
                print(f"Epic post to {gs['epic_channel']} failed: {error!r}")
        gs["epic_posted"] = sorted(set(gs["epic_posted"]) | {g["key"] for g in to_post})
        gs["epic_last"] = now.isoformat()
    save_settings()


@epic_check.before_loop
async def epic_wait():
    await bot.wait_until_ready()  # get_channel needs the cache filled


@bot.event
async def setup_hook():
    await bot.tree.sync()  # registers the /slash versions of the commands
    epic_check.start()


@bot.listen()
async def on_ready():
    print(f"Logged in as {bot.user}")
    if os.environ.get("INVISIBLE", "").lower() in ("1", "true", "yes"):
        await bot.change_presence(status=discord.Status.invisible)


@bot.listen("on_message")  # listen, not event, so prefix commands still run
async def auto_delete(message):
    if message.guild and message.channel.id in SETTINGS.get(str(message.guild.id), {}).get("delete_channels", []):
        await message.delete(delay=BOT_DELETE_DELAY if message.author.bot else USER_DELETE_DELAY)


@bot.hybrid_command(help="Play a YouTube link, Spotify track/playlist/album link, or search YouTube")
async def play(ctx, *, query: str):
    if not ctx.author.voice:
        return await ctx.send("Join a voice or stage channel first.")
    await ctx.defer()  # YouTube lookup can take longer than the 3s slash-command limit
    if not ctx.voice_client:
        channel = ctx.author.voice.channel
        await channel.connect()
        if isinstance(channel, discord.StageChannel):
            await ctx.guild.me.edit(suppress=False)  # become a speaker (needs Mute Members permission)
    busy = ctx.voice_client.is_playing() or ctx.voice_client.is_paused()
    if SPOTIFY_LIST.search(query):
        songs = await asyncio.to_thread(spotify_list, query)
        if not songs:
            return await ctx.send("That playlist is empty.")
        # a new playlist replaces the old one; songs queued one by one stay
        playlists[ctx.guild.id] = {"url": query, "songs": songs, "upcoming": random.sample(songs, len(songs)), "checked": time.time()}
        if busy:
            return await ctx.send(f"Playlist set: {len(songs)} songs on shuffle, starting after the current song. Use /skip to start now.")
        note = f" (playlist on shuffle, {len(songs)} songs)"
    else:
        title, url = await asyncio.to_thread(resolve, query)
        queues.setdefault(ctx.guild.id, []).append((title, url))
        if busy:
            return await ctx.send(f"Queued: **{title}**")
        note = ""
    title = await asyncio.to_thread(play_next, ctx, False)
    await ctx.send(f"Now playing: **{title}**{note}" if title else "Couldn't find anything to play.")


@bot.hybrid_command(help="Skip the current song")
async def skip(ctx):
    if ctx.voice_client:
        ctx.voice_client.stop()  # triggers play_next via the after callback
    await ctx.send("Skipped.")


@bot.hybrid_command(help="Stop, clear the queue and leave")
async def stop(ctx):
    queues.pop(ctx.guild.id, None)
    playlists.pop(ctx.guild.id, None)
    if ctx.voice_client:
        await ctx.voice_client.disconnect()
    await ctx.send("Stopped.")


@bot.hybrid_command(help="Show the queue")
async def queue(ctx):
    pl = playlists.get(ctx.guild.id)
    upcoming = [t for t, _ in queues.get(ctx.guild.id, [])] + (pl["upcoming"] if pl else [])
    if not upcoming:
        return await ctx.send("Queue is empty.")
    lines = [f"{i}. {t}" for i, t in enumerate(upcoming[:20], 1)]
    if len(upcoming) > 20:  # Discord messages max out at 2000 characters
        lines.append(f"...and {len(upcoming) - 20} more")
    if pl:
        lines.append(f"Playlist on shuffle ({len(pl['songs'])} songs, repeats when done).")
    await ctx.send("\n".join(lines))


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


@bot.hybrid_command(help="Show the games that are free on Epic right now")
async def freegame(ctx):
    await ctx.defer()
    games = await current_free_games()
    if not games:
        return await ctx.send("No free games on Epic right now.")
    await ctx.send(embeds=[game_embed(g) for g in games[:10]])


def admin_command(**kwargs):
    """A server-only hybrid command for Manage Server members or the bot's owner (slash version hidden from others)."""
    def wrap(func):
        func = app_commands.default_permissions(manage_guild=True)(func)
        func = commands.check_any(commands.is_owner(), commands.has_permissions(manage_guild=True))(func)
        func = commands.guild_only()(func)
        return bot.hybrid_command(**kwargs)(func)
    return wrap


@admin_command(help="Set the channel for free Epic game alerts; leave it empty to turn alerts off")
async def epicchannel(ctx, channel: discord.TextChannel = None):
    gs = guild_settings(ctx.guild.id)
    if channel and channel.id in gs["delete_channels"]:
        return await ctx.send(f"{channel.mention} auto-deletes messages, so alerts there would vanish. Pick another channel.")
    gs["epic_channel"] = channel.id if channel else None
    save_settings()
    await ctx.send(f"Free game alerts will go to {channel.mention}." if channel else "Free game alerts turned off.")


@admin_command(usage="<new|daily|weekly> [HH:MM in UTC] [day]",
               help="When to alert: new (as soon as a game goes free), daily or weekly. Example: weekly 17:00 thursday")
async def epicschedule(ctx, mode: Literal["new", "daily", "weekly"], time_utc: str = "17:00",
                       day: Literal["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"] = "thursday"):
    try:
        time_utc = datetime.strptime(time_utc, "%H:%M").strftime("%H:%M")
    except ValueError:
        return await ctx.send("Time must be HH:MM in UTC, for example 17:00.")
    gs = guild_settings(ctx.guild.id)
    gs.update(epic_mode=mode, epic_time=time_utc, epic_day=day,
              epic_last=datetime.now(timezone.utc).isoformat())  # start from the next slot, not one in the past
    save_settings()
    await ctx.send(f"Free game alerts: {schedule_text(gs)}.")


@admin_command(help="Turn auto-delete on or off for a channel")
async def autodelete(ctx, channel: discord.TextChannel):
    gs = guild_settings(ctx.guild.id)
    if channel.id in gs["delete_channels"]:
        gs["delete_channels"].remove(channel.id)
        msg = f"Auto-delete turned off in {channel.mention}."
    elif channel.id == gs.get("epic_channel"):
        return await ctx.send(f"{channel.mention} gets the free game alerts, so auto-delete would remove them. Pick another channel.")
    else:
        gs["delete_channels"].append(channel.id)
        msg = f"Auto-delete turned on in {channel.mention}: messages there are deleted after a few seconds."
    save_settings()
    await ctx.send(msg)


def schedule_text(gs):
    if gs["epic_mode"] == "new":
        return "as soon as a new game goes free (checked every 30 minutes)"
    when = "every day" if gs["epic_mode"] == "daily" else f"every {gs['epic_day'].title()}"
    return f"{when} at {gs['epic_time']} UTC"


@admin_command(name="settings", help="Show this server's bot settings")
async def show_settings(ctx):
    gs = guild_settings(ctx.guild.id)
    channels = ", ".join(f"<#{c}>" for c in gs["delete_channels"]) or "none"
    alerts = f"<#{gs['epic_channel']}>" if gs.get("epic_channel") else "off"
    await ctx.send(
        f"**Free game alerts:** {alerts}\n"
        f"**Schedule:** {schedule_text(gs)}\n"
        f"**Auto-delete channels:** {channels}")


@bot.hybrid_command(name="help", help="Show all commands and how to use them")
async def show_help(ctx):
    lines = {False: [], True: []}
    for cmd in bot.all_commands.values():  # definition order
        admin = cmd.app_command.default_permissions is not None
        lines[admin].append(f"`/{cmd.name} {cmd.signature}`".replace(" `", "`") + f" — {cmd.help}")
    embed = discord.Embed(title="Commands", color=0x2A2A2A, description=(
        "\n".join(lines[False]) + "\n\n**Server settings** (need Manage Server)\n" + "\n".join(lines[True])))
    embed.set_footer(text="<like this> = required, [like this] = optional. Every command also works with ! instead of /.")
    await ctx.send(embed=embed)


@bot.event
async def on_command_error(ctx, error):
    await ctx.send(f"Error: {error}")


if __name__ == "__main__":
    if os.path.exists(".env"):  # KEY=value lines; .env wins over stale terminal variables
        for line in open(".env", encoding="utf-8"):
            k, sep, v = line.strip().partition("=")
            if sep and not k.startswith("#"):
                os.environ[k.strip()] = v.strip().strip('"')
    bot.run(os.environ["DISCORD_TOKEN"])
