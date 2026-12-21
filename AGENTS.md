# Agent Context: Rockbox iPod 6G

This checkout is customized and tested for the iPod 6G/Classic (`ipod6g`).
Branch `multi-artist-support` tracks `origin/multi-artist-support` on top of
upstream commit `d9a4405886`.

For full history, architecture notes, edge cases, and build timestamps, read
[docs/AGENT_HANDOFF.md](docs/AGENT_HANDOFF.md).

## Recent committed work

- `03835d1261`: multi-artist parsing/indexing and artist shuffle.
- `62808c6761`: album shuffle and right-side scrollbar theme support.
- `e1ace8a7db`: persistent Favourite Artists and Favourite Albums.
- `763d67895e`: keeps same-title albums distinct by album artist.
- `c44b3034ff`: incremental music sync script, tests, and installer tooling.
- `a460811794`: one-pass album/album-artist listing, using tag seeks returned
  during the existing scan, to address the database album-menu freeze.

See [docs/AGENT_HANDOFF.md](docs/AGENT_HANDOFF.md) for detailed history,
current behavior, and build/device state.

## Current uncommitted work (preserve)

`apps/tagcache.c`, `apps/tagcache.h`, and `apps/tagtree.c` contain an
additional album-menu performance improvement:

- The deduplicated album/album-artist pair list is retained in RAM across
  visits. A tagcache generation counter invalidates it on scans/commits, and
  tagtree unload releases it.
- The first open after boot still builds the list; subsequent opens reuse it.

The iPod build and `build-ipod6g/rockbox.zip` were rebuilt on
`2026-12-20 16:47`. This latest cached-list build has **not** been installed on
the iPod; the device is currently unmounted. Preserve these source edits and
generated build outputs.

Always inspect `git status` and `git diff` before editing, and preserve
existing worktree changes.

## Simulator and environment rules

- Simulator build: `build-ipod6g-sim/` (binary `./rockboxui`). Check whether
  it is already running before launching another.
- Simulator disk: `build-ipod6g-sim/simdisk/`.
- `build-ipod6g-sim/simdisk/Music` symlinks to `/home/imran/music-sync`. Do
  **not** modify or delete anything in that external library.
- `build-ipod6g-sim/simdisk/.rockbox/tagnavi_user.config` overrides stock
  `tagnavi.config`; it preserves `"Artist" -> artist -> album -> title` and
  also contains separate runtime `"Playback History"` score-based favourite
  entries (`playcount > "3" & autoscore > "85"`).
- `build-ipod6g-sim/simdisk/.rockbox/config.cfg` selects `iRB_Classic` with
  `scrollbar: right`, `statusbar: off`, and `20-SFCompactText-SemiBold.fnt`.
  Source/license files for Ubuntu, Inter, Noto Sans, and SF fonts are not in
  the repo; compiled `.fnt` files live locally in `simdisk/.rockbox/fonts/`.
- The attached iPod was treated as read-only when copying
  `tagnavi_user.config`, `iRB_Classic.wps`, and `iRB_Classic_bg.bmp`.

## Build and verification

From `/home/imran/work/rockbox`:

```sh
make -C build-ipod6g -j2
make -C build-ipod6g-sim -j2
make -C build-database -j2
```

- `build-ipod6g/rockbox.ipod` and `build-ipod6g/rockbox.zip` were rebuilt and
  verified on `2026-12-20 16:47` with the album-pair RAM cache. The zip embeds
  the matching firmware image and required iRB_Classic theme files.
- The build reports missing BDF source-font files; the installer copies the
  precompiled theme fonts from the simulator.
- `simdisk/.rockbox/database_idx.tcd` has magic `0x54434811` (11982 entries,
  updated `2026-12-19 00:24`), but its `database_23.tcd` is unaligned from
  before the fix — rebuild the database with `Initialize Now` or
  `build-database/database.ipod6g` to re-enable RAM cache safely.
- The last simulator tagcache measurement (built from `/home/imran/music-sync`)
  contained 11,918 active tracks, 1,534 distinct albums, and 1,657 distinct
  album/album-artist pairs.
