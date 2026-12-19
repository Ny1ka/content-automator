#!/usr/bin/env bash
# Install the spike plugin into Resolve's plugin root (needs admin; the folder is system-wide).
# Copies Blackmagic's WorkflowIntegration.node from the SDK sample (not redistributed in this repo).
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)/com.contentautomator.hello"
SDK="/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Workflow Integrations/Examples/SamplePlugin/WorkflowIntegration.node"
DEST="/Library/Application Support/Blackmagic Design/DaVinci Resolve/Workflow Integration Plugins/com.contentautomator.hello"
sudo mkdir -p "$DEST"
sudo cp "$SRC"/{manifest.xml,package.json,main.js,preload.js,index.html,renderer.js} "$DEST"/
sudo cp "$SDK" "$DEST"/
echo "Installed to $DEST. Restart Resolve, then Workspace > Workflow Integrations > Content Automator (spike)."
