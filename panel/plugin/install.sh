#!/usr/bin/env bash
# Install the packaged panel into Resolve's Workflow Integration Plugins folder (system-wide, needs admin).
# Copies Blackmagic's WorkflowIntegration.node from the installed SDK sample (it is not redistributed here).
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
SDK="/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Workflow Integrations/Examples/SamplePlugin/WorkflowIntegration.node"
DEST="/Library/Application Support/Blackmagic Design/DaVinci Resolve/Workflow Integration Plugins/com.contentautomator.panel"
[ -f "$SDK" ] || { echo "WorkflowIntegration.node not found at: $SDK (install Resolve Studio's developer files)"; exit 1; }
sudo mkdir -p "$DEST"
sudo rsync -a --delete --exclude install.sh "$SRC"/ "$DEST"/
sudo cp "$SDK" "$DEST"/
echo "Installed to $DEST. Restart Resolve, then Workspace > Workflow Integrations > Content Automator."
