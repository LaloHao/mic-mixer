# Mic Mixer

A virtual microphone that mixes your real microphone with your computer's
audio, plus a small app to control it. For Linux with PipeWire.

![Mic Mixer](docs/share-apps.png)

## Problem

You're presenting in a video call and want the others to hear a video or a
demo playing on your computer. Many call apps can't do it: Google Meet in
Firefox, for example, has no "share audio" option, so the others only hear
your microphone.

## Solution

Give the call app a microphone that already contains both: your voice and the
audio you choose to share.

```
real microphone ──────────┐
                          ├─► internal mix ─► "Mic + Shared Audio"  (your microphone in the call)
apps → "Shared Audio" ────┤
                          └─► your speakers (you keep hearing it)
```

It works with any app that lets you pick a microphone: Meet, Zoom, Discord,
OBS, recorders.

Only the apps you choose are shared, not the whole system. Sharing everything
would also send the other people's voices back to them, and they would hear an
echo.

## Usage

1. In the call app, pick **Mic + Shared Audio** as the microphone.
2. Open **Mic Mixer** (KDE launcher, or `./mic_mixer.py`).
3. Check the app whose audio you want to share.

Play the video in a different app or browser than the call. Checking the
call's own browser shares all of its audio, including the other people's
voices.

## The app

| Control | What it does |
|---|---|
| Microphone | Which real microphone goes into the mix. The choice is saved and re-applied whenever the app is open. |
| Volume / Mute microphone | Your voice's level in the mix. Muting it here doesn't affect other apps using the microphone. |
| Only the checked apps | Checked apps play through "Shared Audio" and go into the mix. |
| Whole system | Shares everything going to your speakers. Only use it if the call doesn't play through those speakers, otherwise there will be an echo. |
| Volume / Mute shared audio | Level of the shared audio in the mix. |
| Use as default microphone | For apps that don't let you pick a microphone. |

![Whole system mode](docs/whole-system.png)

Every control takes effect immediately; nothing needs a PipeWire restart. New
apps show up in the list as soon as they play audio. The devices live in
PipeWire and keep working while the app is closed; the app only changes
connections (`pw-metadata target.object`) and volumes (`wpctl`) live.

Restarting PipeWire is only needed after installing or editing
`60-mic-mixer.conf`, because PipeWire reads it at startup.

## Install

Requires PipeWire with WirePlumber (`pw-dump`, `pw-metadata`, `wpctl`) and
PyQt6 (`sudo apt install python3-pyqt6`).

1. Set your microphone in `pipewire/60-mic-mixer.conf`: replace the
   `target.object` of `micmixer.mic-in` with your mic's name, from:

   ```sh
   wpctl status
   wpctl inspect <mic id> | grep node.name
   ```

2. Install and restart PipeWire:

   ```sh
   ./install.sh
   systemctl --user restart pipewire pipewire-pulse wireplumber
   ```

3. Restart the apps that were using audio. Chromium-based apps (Chrome,
   Electron apps like Slack or VS Code) don't reconnect after a PipeWire
   restart and stop detecting the microphone until you reopen them.

`install.sh` symlinks the config into `~/.config/pipewire/pipewire.conf.d/`
and the launcher into `~/.local/share/applications/`.

## Notes

- **Why an internal mix:** WirePlumber doesn't link playback streams into an
  `Audio/Source/Virtual` node; it sends them to the speakers instead. So the
  mix is an internal sink, and a loopback exposes its monitor as a real
  `Audio/Source`.
- **Saved microphone:** the app stores your choice in
  `~/.config/mic-mixer/settings.json`. PipeWire forgets live changes when it
  restarts (reboot, logout), so after that the mix uses the config's
  microphone until you open the app, which re-applies the saved one. To use
  another microphone even without opening the app, change `target.object` in
  the config.
- **Unplugged microphone:** the mix falls back to your default microphone and
  goes back to the chosen one when you plug it in again. All the microphone
  nodes share one `node.link-group`, and WirePlumber never links nodes of the
  same group, so the fallback can't pick the mix itself even when it's the
  default microphone (that would be a feedback loop). `node.dont-fallback` is
  not an option: with it, unplugging the mic makes PipeWire destroy the whole
  loopback until the next restart.
- **WirePlumber remembers** which sink each app was sent to, so an app you
  checked may keep playing through "Shared Audio" next time. Uncheck it to
  send it back to your speakers.
