# Agent Context: Rockbox iPod 6G

This checkout is being customized and tested for the iPod 6G/Classic (`ipod6g`).
The active user goals are multi-artist database browsing, an artist-level
shuffle-all action, and the iRB_Classic theme as the simulator default.

## Changes to preserve

- `apps/tagcache.c` and `apps/tagcache.h` add multi-artist parsing, indexing,
  and filtering. Separators include `/`, comma, semicolon, `&`, standalone
  case-insensitive `and`, and `feat`/`ft` with an optional period. Duplicate
  artist names are ignored. The tagcache format magic is `0x54434811`;
  rebuild the database after tagcache format changes.
- `apps/tagnavi.config` routes Artist browsing and search through `artist`
  rather than `canonicalartist`, so secondary artists appear in the browser.
- `apps/tagtree.c` adds `[Shuffle all tracks]` to an artist's child listing.
  It uses `TABLE_ALLSUBENTRIES` and the shuffle custom action to play all tracks
  matching that artist. The English label is in `apps/lang/english.lang`.
- `manual/rockbox_interface/tagcache.tex` documents the separators, database
  rebuild requirement, and artist shuffle option.

These are intentional, currently uncommitted changes. Inspect `git status`
before editing and do not revert unrelated or existing worktree changes.

## Simulator setup

- Simulator build and disk: `build-ipod6g-sim/` and
  `build-ipod6g-sim/simdisk/`.
- The simulator disk's `Music` entry links to the user's external music
  library. Do not modify or remove that library.
- The iRB_Classic theme source is in `wps/iRB_Classic.ipod6g.wps`,
  `wps/iRB_Classic.ipod6g.sbs`, `wps/iRB_Classic.ipod6g.fms`,
  `wps/iRB_Classic/`, and
  `backdrops/iRB_Classic.bmp`; `wps/WPSLIST` registers it for build packaging.
  The customized WPS and background match the versions copied from the iPod.
- The simulator disk under `build-ipod6g-sim/simdisk/.rockbox/` still has local
  theme settings and font assets; `config.cfg` selects the theme. The custom
  Ubuntu, Inter, Noto Sans, and SF font sources are not included in the source
  tree because their source/license files are unavailable here. The simulator
  has the compiled `.fnt` files locally; a clean WPS packaging run generates
  the theme skins/assets but reports missing font-source warnings, so those
  fonts must be installed separately for the exact typography.
- The theme comes from `anirudhra/rockbox_themes` and is CC BY-SA 3.0. Preserve
  its attribution/license notices if moving or modifying those assets; the
  source WPS/SBS/FMS files retain the original attribution.
- The attached iPod was treated as read-only. Its custom menu file
  `tagnavi_user.config`, edited `wps/iRB_Classic.wps`, and customized
  `wps/iRB_Classic/iRB_Classic_bg.bmp` were copied into the simulator. The user
  menu file is loaded in place of stock `tagnavi.config`; it retains the
  multi-artist `Artist -> artist` route. Other compared theme files matched, so
  the simulator's existing config and FMS setting were preserved.
- Start the simulator from `build-ipod6g-sim/` with `./rockboxui`. Check whether
  an instance is already running before launching another.

## Build and verification

From the repository root:

```sh
make -C build-ipod6g -j2
make -C build-ipod6g-sim -j2
make -C build-database -j2
```

The host database tool is `build-database/database.ipod6g`; run it from a DAP
root containing `.rockbox` to build or refresh that root's database. The latest
verification built the firmware, simulator, and database tool; tested `and`
splitting and word boundaries with a temporary tagged track; and confirmed in
the simulator that `[Shuffle all tracks]` starts a four-track shuffled playlist
and that iRB_Classic loads on the menu and Now Playing screens.

The current simulator library previously indexed 421 audio tracks; the
additional `.txt` file in the music tree is not an audio track.
