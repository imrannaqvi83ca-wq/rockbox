# AI Agent Handoff & Context — Rockbox iPod 6G (`multi-artist-support`)

Snapshot updated from git history and working tree on `2026-12-20`.
Read [AGENTS.md](../AGENTS.md) first for the short summary and rules.

---

## 1. Repository State

| Field | Value |
| --- | --- |
| Repository path | `/home/imran/work/rockbox` |
| Current branch | `multi-artist-support` |
| Upstream tracking | `origin/multi-artist-support` (up to date at `a460811794`) |
| Base upstream commit | `d9a4405886` (`h264_player: discard button events queued while the movie loads`) |
| Uncommitted files | `apps/tagcache.c`, `apps/tagcache.h`, `apps/tagtree.c`, `AGENTS.md`, `docs/AGENT_HANDOFF.md` |
| Untracked files | None |
| iPod mount | Not mounted at snapshot time |

### Uncommitted Code Changes

| File | Insertions | Deletions | Purpose |
| --- | ---: | ---: | --- |
| `apps/tagcache.c` | 8 | 0 | Adds generation tracking for tagcache scan/commit invalidation |
| `apps/tagcache.h` | 1 | 0 | Exposes the tagcache generation getter |
| `apps/tagtree.c` | 153 | 41 | Reuses the deduplicated album-pair list across menu visits |

`AGENTS.md` and this handoff are also updated to preserve the current project
state for future agents.

### Ignored Build Directories & Tools

`build-database/`, `build-ipod6g/`, `build-ipod6g-sim/`, and host tools under
`tools/` (`bmp2rb`, `codepages`, `convbdf`, `iaudio_bl_flash.{c,h}`, `mkboot`,
`rdf2binary`, `scramble`, `uclpack`).

---

## 2. Commit History on `multi-artist-support`

### `03835d1261` — `multi-artist and [Shuffle all tracks] in artist` (2026-12-18 16:44 -0700)

27 files changed, +1176 / -98:

- `AGENTS.md`: initial agent context document (updated alongside this file).
- `apps/tagcache.h`: adds `tag_artistlist` after `tag_lastoffset` (tag ID `23`,
  stored in `database_23.tcd`).
- `apps/tagcache.c` (+704 / -93): full multi-artist parsing, indexing, and
  filtering (details in Section 3.1).
- `apps/tagnavi.config`: changes Artist browsing/search routes from
  `canonicalartist` to `artist` (`custom_artist`, `search -> Artist`,
  `search -> Artists between Years`, `main -> Artist`).
- `apps/tagtree.c` (+13): adds `[Shuffle all tracks]` when
  `level == 1 && csi->tagorder[0] == tag_artist`, using `TABLE_ALLSUBENTRIES`
  and `ONPLAY_CUSTOMACTION_SHUFFLE_SONGS`.
- `apps/lang/english.lang` (+14): adds `LANG_TAGNAVI_SHUFFLE_ALL_TRACKS`.
- `manual/rockbox_interface/tagcache.tex` (+14): adds `Multiple Artists`
  subsection.
- `wps/WPSLIST` (+25), `wps/iRB_Classic.ipod6g.{wps,sbs,fms}`,
  `wps/iRB_Classic/*.bmp`, `backdrops/iRB_Classic.bmp`: adds the `iRB_Classic`
  theme (from `anirudhra/rockbox_themes`, CC BY-SA 3.0; keep attribution).

### `62808c6761` — `scroll bar on right and shuffle album songs` (2026-12-18 17:17 -0700)

4 files changed, +42 / -7:

- `apps/tagtree.c` (+30 / -4):
  - Adds `TABLE_ALBUM_SHUFFLE` to `enum table`.
  - In `retrieve_entries()`, adds `[Shuffle all tracks]` when
    `c->currtable == TABLE_NAVIBROWSE && tag == tag_title && level > 0 && csi->tagorder[level - 1] == tag_album && !csi->hide_special`.
  - Wires `TABLE_ALBUM_SHUFFLE` through `retrieve_entries()`, `tagtree_load()`,
    `tagtree_enter()`, `goto_allsubentries()`, `tagtree_get_title()`, and
    `tagtree_get_attr()`.
- `manual/rockbox_interface/tagcache.tex`: notes album-level
  `[Shuffle all tracks]` and clarifies that rebuilding the database is for
  multiple-artist browsing.
- `wps/WPSLIST`: adds `scrollbar: right` to `iRB_Classic`.
- `wps/wpsbuild.pl`: adds `$scrollbar` parsing via
  `check_res_feature($l, "Scrollbar")` and emits `scrollbar: $scrollbar` into
  generated `.cfg` files.

### Later commits

- `e1ace8a7db` — `favorities lists`: persistent Favourite Artists and
  Favourite Albums menus and the tagcache alignment fix described below.
- `763d67895e` — `Same album name from different album artists`: separates
  album entries that share a title but have different album artists.
- `c44b3034ff` — `syncing commands`: incremental music sync tool and related
  tests/installer support.
- `a460811794` — `improvements in database navigation`: scans album/artist
  pairs using tag seeks returned during the existing tagcache iteration,
  avoiding per-track master-index rereads. This was an installed performance
  improvement before the current RAM-cache change.

---

## 3. Technical Architecture & Invariants

### 3.1 Multi-Artist Tagcache (`apps/tagcache.c`, `apps/tagcache.h`)

- **Format magic**: `TAGCACHE_MAGIC` bumped `0x54434810` -> `0x54434811`.
  Always rebuild the database after tagcache format changes.
- **Extra tag**: `tag_artistlist` (tag index `23`, persisted as
  `database_23.tcd`). Individual artist names are separated by
  `ARTIST_LIST_SEPARATOR` (`'\x1f'`).
- **Separator parsing** (`artist_separator_length()`):
  - Single-character separators: `/`, `,`, `;`, `&`.
  - Word separators (must be preceded by whitespace unless at `start`):
    - `and` (case-insensitive, only when `pos != start`, followed by an ASCII
      `< 0x80` character that is neither alphanumeric nor `_`).
    - `feat` / `feat.` (case-insensitive, followed by non-alnum / non-`_`).
    - `ft` / `ft.` (case-insensitive, followed by non-alnum / non-`_`).
- **Deduplication & trimming** (`append_artist()`): trims leading/trailing
  whitespace and deduplicates case-insensitively (`strncasecmp`). The first
  artist becomes `primary`.
- **Indexing & filtering**:
  - `build_artist_list()` populates `tag_artistlist` and primary artist.
  - `count_new_artist_values()` and `insert_artist_values()` add each artist
    name into the artist index table during build/update.
  - `matches_filters()` + `artist_list_contains()` + `read_tag_seek()` handle
    filtering by `tag_artist` against the `tag_artistlist` record rather than
    only comparing a single `tag_seek[tag_artist]`.

### 3.2 Favourite Artists & Favourite Albums (committed in `e1ace8a7db`)

- **New language IDs** (`apps/lang/english.lang`):
  - `LANG_TAGNAVI_FAVOURITE_ARTISTS` (`"Favourite Artists"`)
  - `LANG_TAGNAVI_FAVOURITE_ALBUMS` (`"Favourite Albums"`)
  - `LANG_TAGNAVI_ADD_FAVOURITE_ARTIST` (`"[Add to favourite artist]"`)
  - `LANG_TAGNAVI_REMOVE_FAVOURITE_ARTIST` (`"[Remove from favourite artist]"`)
  - `LANG_TAGNAVI_ADD_FAVOURITE_ALBUM` (`"[Add to favourite album]"`)
  - `LANG_TAGNAVI_REMOVE_FAVOURITE_ALBUM` (`"[Remove from favourite album]"`)
- **Backing files**:
  - `TAGTREE_FAVOURITE_ARTISTS`: `ROCKBOX_DIR "/favourite_artists.txt"`
  - `TAGTREE_FAVOURITE_ALBUMS`: `ROCKBOX_DIR "/favourite_albums.txt"`
  - One exact artist/album name per line; newlines (`\n`/`\r`) rejected.
  - Persists across database reinitialization.
- **Atomic file updates**:
  - `favourite_recover(path)` restores `path.bak -> path` if `path` is missing,
    or deletes stale `path.bak` if both exist.
  - `favourite_toggle(tag, name)` writes to `path.tmp` (removing `name` if
    present or appending it if absent), renames `path -> path.bak`, renames
    `path.tmp -> path`, and removes `path.bak`. On write/rename errors it cleans
    up or restores from backup and splashes `LANG_FAILED`.
- **New tables & search instructions**:
  - `TABLE_FAVOURITE_ARTISTS` -> `favourite_artist_search` (`artist -> album -> title`)
  - `TABLE_FAVOURITE_ALBUMS` -> `favourite_album_search` (`album -> title`)
  - `TABLE_FAVOURITE_TOGGLE` -> invokes `favourite_toggle()` and returns
    `GO_TO_FILEBROWSER`.
  - Both menu entries are appended at the end of `load_root()` (with
    `menu->itemcount + 2 > c->cache.max_entries` bounds check).
- **Special entries in `retrieve_entries()`**:
  - Artist album list (`tag == tag_album && level > 0 && csi->tagorder[level - 1] == tag_artist`):
    shows `[Add to favourite artist]` / `[Remove from favourite artist]`.
  - Album track list (`TABLE_NAVIBROWSE`, `tag == tag_title`, `level > 0`,
    `csi->tagorder[level - 1] == tag_album`, `!csi->hide_special`, and album
    name != `LANG_TAGNAVI_UNTAGGED`): shows add/remove favourite album at index
    0 and `[Shuffle all tracks]` (`TABLE_ALBUM_SHUFFLE`) at index 1.
- **Name tracking & seek lookup**:
  - `static char current_name[MAX_TAGS + 1][SEARCHSTR_SIZE]` tracks the exact
    selected artist/album name per depth level (cleared in `initialize_tagtree()`).
  - `tagtree_find_artist_seek(name, &seek)` resolves an artist name back to its
    current `result_seek` when entering from `TABLE_FAVOURITE_ARTISTS` or loading
    favourite artists.
  - `retrieve_favourite_entries()` pins `tagtree_handle` and locks the tree
    cache while reading the text file and checking each entry against the live
    database; entries absent from the database (and `[Untagged]` albums) are
    omitted from the displayed list without deleting them from the file.
- **Null guard in `tagtree_get_attr()`**: checks `entry == NULL` before
  dereferencing `tagtree_get_entry()` and marks both `TABLE_ALBUM_SHUFFLE` and
  `TABLE_FAVOURITE_TOGGLE` as `ATTR_DIRECTORY`.

### 3.3 Album/Album-Artist Browser Performance

- The custom album browser keeps distinct `(album_seek, albumartist_seek)`
  entries, so albums with the same title but different album artists remain
  separate.
- The committed `a460811794` change collects required tag seeks during the
  existing sequential track scan and retrieves labels only for the unique
  pairs. This avoids rereading the master index for each track.
- Current uncommitted code in `apps/tagtree.c` caches the deduplicated pair
  list in RAM for subsequent menu visits. A tagcache generation counter in
  `apps/tagcache.c/.h` invalidates that cache on scans/commits; tagtree unload
  frees it. The initial open still builds the list, and labels are still read
  when the cached list is used.
- Last simulator measurement from `/home/imran/music-sync`: 11,918 active
  tracks, 1,534 distinct albums, and 1,657 album/album-artist pairs. This was
  a simulator cache measurement, not a live iPod read.

---

## 4. Build & Device State

- `build-ipod6g/rockbox.ipod` and `build-ipod6g/rockbox.zip` were rebuilt on
  `2026-12-20 16:47` with the uncommitted pair-list RAM cache. Firmware build,
  ZIP integrity, embedded firmware match, and `git diff --check` passed.
- This latest build has **not** been installed on the iPod. The currently
  installed version is the preceding build containing the committed
  one-pass/tag-seek optimization. The user reported 3–4 second album-menu
  loading on that preceding version; the RAM-cache improvement has not yet
  been measured on the device.
- At last check the iPod was not mounted. When it is connected and installation
  is requested, run `install-rockbox-changes.sh`, then compare first-open and
  repeat-open album-menu times.
- The build reports missing BDF source-font files; the installer uses the
  precompiled theme fonts from the simulator.

### Simulator Disk (`build-ipod6g-sim/simdisk/`)

- `Music` -> symlink to `/home/imran/music-sync` (**external library, do not modify**).
- Last inspected `.rockbox/database_idx.tcd`: magic `0x54434811`, `11982`
  entries, updated `2026-12-19 00:24`. This simulator state may be stale.
- `.rockbox/config.cfg`: created by `03835d1261M-261219`; selects
  `iRB_Classic`, `statusbar: off`, `scrollbar: right`, `show icons: off`,
  `tagcache_ram: on`, `tagcache_autoupdate: on`,
  `font: /.rockbox/fonts/20-SFCompactText-SemiBold.fnt`.
- `.rockbox/tagnavi_user.config`: overrides stock `tagnavi.config`.
  - Root menu `"Music"` uses `"Artist" -> artist -> album -> title`.
  - Submenu `"Playback History"` (`runtime`) also contains unrelated
    score-based entries named `"Favourite artists"` and `"Favourite albums"`
    (`playcount > "3" & autoscore > "85"`). Do not confuse these with the new
    persistent `"Favourite Artists"` / `"Favourite Albums"` menus appended by
    `load_root()`.
- `.rockbox/favourite_artists.txt` and `.rockbox/favourite_albums.txt` did
  **not** exist at the last simulator inspection (`2026-12-19`).

---

## 5. Known Observations, Fixed Bugs & Edge Cases

### Fixed (committed in `e1ace8a7db`)

- **Mixed-up artist album lists when `tagcache_ram: on`** (e.g., `Abida Parveen`
  displaying Adnan Sami's albums `KISI DIN`, `Press Play`, `Tera Chehra`):
  - **Root cause**: `tag_artistlist` (`database_23.tcd`) is not in
    `TAGCACHE_SORTED_TAGS`, so `build_index()` wrote entries without padding
    `fe.tag_length` to `TAGFILE_ENTRY_CHUNK_LENGTH` (8 bytes). In
    `do_load_ramcache()`, `TC_ALIGN_PTR(p, struct tagfile_entry, &rc)` inserted
    1..3 bytes of padding between unaligned entries while `idx->tag_seek[23]`
    still held raw file offsets — drifting by `16,446` bytes by the end of the
    simulator's `database_23.tcd`. `retrieve()` then read completely shifted
    artist lists from RAM cache.
  - **Fix**:
    1. `build_index()` now pads non-`tag_filename` non-sorted tag entries to
       `TAGFILE_ENTRY_CHUNK_LENGTH` (matching `tempbuf_sort()`).
    2. `do_load_ramcache()` now checks
       `(char *)fe - tcramcache.hdr->tags[tag] != pos` for `tag != tag_filename`
       and aborts RAM cache loading cleanly (falling back to accurate disk
       lookups) if an older unaligned `database_23.tcd` is encountered.
  - **Database state**: the iPod database was rebuilt after installing the
    fix, per the user's report. The simulator cache inspected on `2026-12-19`
    predates that rebuild and should be regenerated before relying on its RAM
    cache.

### Open observations (not verified since the feature was committed)

1. **`retrieve_entries()` offset guard for `show_favourite_artist`**
   (`apps/tagtree.c` around line 2170):
   `if (show_favourite_artist && offset <= (3 + show_album_sorted_offset))`
   assumes `show_shuffle_all` is also true. When browsing a path like
   `Genre -> Artist -> Album` (`level == 2`, `csi->tagorder[0] != tag_artist`),
   `show_shuffle_all` is `false`, so only 4 special entries exist (indices
   0..3), yet `offset == 4` would still satisfy `offset <= 4` and emit the
   favourite toggle. Consider computing the entry's actual index or tracking a
   `special_idx` counter.
2. **Favourite flow end-to-end status**: no persistent `favourite_*.txt` files
   existed at the last simulator inspection. Verify add/remove/browse/persist
   behavior if this feature is next tested (including whether
   `GO_TO_FILEBROWSER` on `TABLE_FAVOURITE_TOGGLE` refreshes the label and
   selection cleanly).
3. **Performance of `favourite_load_line()`**: for each favourite artist,
   `tagtree_find_artist_seek()` performs a linear scan over `tag_artist`. That
   is fine for normal-sized lists, though worth keeping in mind if lists grow
   large.
4. **Custom theme font sources**: Ubuntu, Inter, Noto Sans, and SF font
   sources are not in the repository; compiled `.fnt` files are only in
   `build-ipod6g-sim/simdisk/.rockbox/fonts/`.

---

## 6. Common Commands

From `/home/imran/work/rockbox`:

```sh
# Inspect repo state
git status
git log -n 5 --oneline --decorate
git diff

# Build targets
make -C build-ipod6g -j2
make -C build-ipod6g-sim -j2
make -C build-database -j2

# Check if simulator is running before launching
pgrep -af rockboxui

# Launch simulator
(cd build-ipod6g-sim && ./rockboxui)
```

---

## 7. Suggested Next Steps to Resume Session

1. When the iPod is mounted and the user wants installation, install the latest
   build and compare first-open versus repeat-open album-menu load times.
2. Decide whether to fix the `show_favourite_artist` offset condition in
   `apps/tagtree.c` (Observation #1 above).
3. If testing Favourite Artists / Favourite Albums, verify add/remove/browse
   and persistence in the simulator or device, including `[Untagged]` handling.
4. Keep source changes uncommitted unless the user asks for a commit.
