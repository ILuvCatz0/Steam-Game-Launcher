#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later

import sys
import os

# Allow running directly from source: python3 -m steamlauncher
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from steamlauncher.application import SteamLauncherApp

def main():
    app = SteamLauncherApp()
    return app.run(sys.argv)

if __name__ == "__main__":
    sys.exit(main())
