#!/bin/sh
# Runs REA with the portable runtimes in Tools/runtimes (Node 24.23.0 for REA, Temurin JDK 25 for Ghidra 12.2).
# usage: rea.sh <rea command> [options]
T="/d/SteamLibrary/steamapps/common/Fallout 4/Tools"
export GHIDRA_INSTALL_DIR="D:/SteamLibrary/steamapps/common/Fallout 4/Tools/Ghidra/ghidra_12.2_PUBLIC"
export JAVA_HOME="D:/SteamLibrary/steamapps/common/Fallout 4/Tools/runtimes/jdk-25.0.5.1+2"
export PATH="$T/runtimes/jdk-25.0.5.1+2/bin:$T/runtimes/node-v24.23.0-win-x64:$PATH"
exec "$T/runtimes/node-v24.23.0-win-x64/node.exe" "$T/rea/node_modules/rea-agents/scripts/rea.mjs" "$@"
