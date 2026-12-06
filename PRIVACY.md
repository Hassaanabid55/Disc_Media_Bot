# Privacy Policy

Last updated: December 7, 2026

This policy covers the Discord bot **Disc-Media-Bot** ("the bot").

## What the bot reads

- **Commands you send** (`/play`, `/skip`, `/queue`, `/volume`, `/stop`, or the `!` versions), including the song name or link you give to `/play`.
- **Messages in auto-delete channels.** If a server owner turns on auto-delete for a channel, the bot sees each new message there only to delete it after a few seconds. It does not read, copy or keep what the messages say.
- **Server, channel and voice channel IDs**, which it needs to join your voice channel and reply in the right place.

## What the bot stores

The bot saves each server's settings to a file: the server ID, the IDs of the channels chosen for free game alerts and auto-delete, the alert schedule, and which Epic giveaways were already posted there. It saves no user data and no message content. While the bot is running, it keeps each server's song queue and volume setting in memory. These are lost when you use `/stop` or when the bot restarts.

The bot's console may print the title of a song that fails to play, to help fix errors. These logs are not shared.

## Who else gets data

- **YouTube:** the bot sends your `/play` search words or link to YouTube to find and stream the song.
- **Spotify:** when you give a Spotify track link, the bot sends that link to Spotify to get the song's name.
- **Epic Games:** the bot checks Epic's public free-games list every hour. It sends no user data to Epic.
- **Discord:** all messages and audio go through Discord, under [Discord's Privacy Policy](https://discord.com/privacy).

The bot does not sell or share data with anyone else, and does not use it for ads or tracking.

## Removing your data

Use `/stop` to clear your server's queue. Turn off free game alerts with `/epicchannel` and auto-delete with `/autodelete`. To have your server's settings deleted completely, open an issue on GitHub (link below).

## Changes and contact

This policy may be updated. The date at the top shows the latest version. For questions, open an issue on the bot's GitHub repository: https://github.com/Hassaanabid55/Disc_Media_Bot/issues
