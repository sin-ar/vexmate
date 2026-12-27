<p align="center"><img src="installer/vexmate.png" width="128" alt="Vexmate icon"></p>

# Vexmate

A screen chess coach for practice games against bots.

- Reads the board from your screen
- Hints from Stockfish, or human-like hints from Maia 3
- Three panel shapes and 40 extra looks

## Install

1. Download `VexmateSetup.exe` from the [Releases](../../releases) page.
2. Run it and press **INSTALL**. Internet is needed only this once.
3. Start Vexmate from the desktop shortcut.

## Fair play

**We do not accept cheating with Vexmate.** It is for practice and study only, such as games against bots or reviewing on your own.

Do not use it in:

- online tournaments or arenas
- rated or casual games against another person
- over-the-board events, exams, lessons or any contest where outside help is not allowed

Cheating is unfair to your opponent, breaks the rules of chess sites and events, and can get your account banned.

## Build the installer

With [NSIS](https://nsis.sourceforge.io) installed: `makensis installer/setup.nsi`

## License

AGPL-3.0, see [LICENSE](LICENSE). Other projects used are listed in [THIRD_PARTY_NOTICES.txt](THIRD_PARTY_NOTICES.txt).

## Errors

**The bot can't see the screen or the board**
1. Make sure the whole board is visible and nothing covers it.
2. Press **Reload** in the menu.
3. If it still fails, change the board style or colors, then press **Reload** again.

**Still not working?**
Take a screenshot and open an Issue on this page.
