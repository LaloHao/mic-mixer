#!/bin/sh
# Links the PipeWire config and the app launcher.
set -e
dir=$(cd "$(dirname "$0")" && pwd)
mkdir -p ~/.config/pipewire/pipewire.conf.d ~/.local/share/applications
ln -sf "$dir/pipewire/60-mic-mixer.conf" ~/.config/pipewire/pipewire.conf.d/60-mic-mixer.conf
ln -sf "$dir/mic-mixer.desktop" ~/.local/share/applications/mic-mixer.desktop
echo "Done. Restart PipeWire to create the devices:"
echo "  systemctl --user restart pipewire pipewire-pulse wireplumber"
