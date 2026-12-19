# Agent Context: Rockbox iPod 6G

This checkout is customized and tested for the iPod 6G/Classic (`ipod6g`).
Branch `multi-artist-support` tracks `origin/multi-artist-support` on top of
upstream commit `d9a4405886`.

For full history, architecture notes, edge cases, and build timestamps, read
[docs/AGENT_HANDOFF.md](docs/AGENT_HANDOFF.md).

## Committed changes on `multi-artist-support`

- `03835d1261` (`multi-artist and [Shuffle all tracks] in artist`):
  - `apps/tagcache.c` and `apps/tagcache.h`: multi-artist parsing, indexing
    (`tag_artistlist` / `database_23.tcd`, separator `'\x1f'`), and filtering.
    Tagcache magic bumped to `0x54434811`; database must be rebuilt.
  - `apps/tagnavi.config`: routes Artist browsing/search through `artist`
    instead of `canonicalartist`.
  - `apps/tagtree.c` and `apps/lang/english.lang`: adds
    `[Shuffle all tracks]` in an artist's child listing using
    `TABLE_ALLSUBENTRIES` and `ONPLAY_CUSTOMACTION_SHUFFLE_SONGS`.
  - `manual/rockbox_interface/tagcache.tex`: documents multi-artist rules,
    rebuild requirement, and artist shuffle.
  - `wps/iRB_Classic.ipod6g.{wps,sbs,fms}`, `wps/iRB_Classic/*`,
    `backdrops/iRB_Classic.bmp`, and `wps/WPSLIST`: adds the `iRB_Classic`
    theme (CC BY-SA 3.0 from `anirudhra/rockbox_themes`; keep attribution).
- `62808c6761` (`scroll bar on right and shuffle album songs`):
  - `apps/tagtree.c`: adds `TABLE_ALBUM_SHUFFLE` so album track lists also
    include `[Shuffle all tracks]`.
  - `manual/rockbox_interface/tagcache.tex`: documents album shuffle.
  - `wps/WPSLIST` and `wps/wpsbuild.pl`: adds `Scrollbar` support and sets
    `scrollbar: right` for `iRB_Classic`.

## Uncommitted work in progress (do not revert)

The following uncommitted edits implement persistent **Favourite Artists** and
**Favourite Albums**:

- `apps/tagcache.c`: pads `tag_artistlist` (`database_23.tcd`) entries to
  `TAGFILE_ENTRY_CHUNK_LENGTH` (8 bytes) in `build_index()` and rejects
  misaligned non-filename tags in `do_load_ramcache()` (falling back to disk
  lookups on older unaligned databases). Fixes mixed-up artist album lists
  caused by RAM cache offset drift when `tagcache_ram: on`.
- `apps/lang/english.lang`: adds 6 `LANG_TAGNAVI_*FAVOURITE*` strings.
- `apps/tagtree.c`: adds `TABLE_FAVOURITE_ARTISTS`, `TABLE_FAVOURITE_ALBUMS`,
  `TABLE_FAVOURITE_TOGGLE`, file persistence in
  `/.rockbox/favourite_artists.txt` and `/.rockbox/favourite_albums.txt` with
  atomic `.tmp`/`.bak` replacement and recovery, `current_name[]`,
  `tagtree_find_artist_seek()`, add/remove toggles in artist album lists and
  non-`[Untagged]` album track lists, and two root Database menu entries
  appended in `load_root()`.
- `manual/rockbox_interface/tagcache.tex`: documents the favourite menus and
  backing files.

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

- `build-ipod6g/rockbox.ipod`, `build-ipod6g-sim/rockboxui`, and
  `build-database/database.ipod6g` were all rebuilt on `2026-12-19` with the
  `apps/tagcache.c` `tag_artistlist` alignment fix.
- `simdisk/.rockbox/database_idx.tcd` has magic `0x54434811` (11982 entries,
  updated `2026-12-19 00:24`), but its `database_23.tcd` is unaligned from
  before the fix — rebuild the database with `Initialize Now` or
  `build-database/database.ipod6g` to re-enable RAM cache safely.
- `simdisk/.rockbox/favourite_artists.txt` and `favourite_albums.txt` do not
  exist yet; favourites still need simulator testing before committing.
