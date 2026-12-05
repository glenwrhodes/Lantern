LANTERN {version}
A text adventure engine for the terminal, with one short adventure:
The Keeper's Light.

Copyright (c) 2026 Tiny Moosh Games Inc.
https://github.com/glenwrhodes/Lantern


PLAYING
-------
Double-click lantern.exe. The game opens in a terminal window. Press Enter
on the title screen and type commands at the > prompt.

You can also start it from a terminal in this folder:

    .\lantern.exe             the full-screen game
    .\lantern.exe --plain     plain text, no full-screen interface
    .\lantern.exe --help      all options

Windows may say "Windows protected your PC", because the program isn't
code-signed. Click "More info", then "Run anyway".

Keep the files together: lantern.exe needs the _internal and adventures
folders next to it. You don't need Python or anything else installed.


COMMANDS
--------
    LOOK (L)                 EXAMINE LANTERN (X LANTERN)
    TAKE KEY                 DROP KEY            INVENTORY (I)
    OPEN DOOR                UNLOCK DOOR WITH KEY
    READ BOOK                LIGHT LANTERN       WAIT (Z)
    NORTH, SOUTH, EAST, WEST, UP, DOWN, IN, OUT (or N S E W U D)
    SAVE [name]   RESTORE [name]   RESTART   AGAIN (G)   QUIT

Type HELP in the game for more. Up/Down recall earlier commands,
PgUp/PgDn scroll, Ctrl+Q quits.


SAVED GAMES
-----------
Saves go in %APPDATA%\Lantern\saves. To keep them somewhere else, start
the game with --save-dir FOLDER, or set the LANTERN_SAVE_DIR environment
variable.


WRITE YOUR OWN ADVENTURE
------------------------
adventures\keepers_light.toml is the whole story as a text file. Copy it,
change it, and play your version with:

    .\lantern.exe my_story.toml

If the file has mistakes, Lantern lists all of them, with where each one is.
The full file format is described at https://github.com/glenwrhodes/Lantern


LICENCE
-------
See LICENSE.txt, which also lists the third-party software included in
this download and their licences.
