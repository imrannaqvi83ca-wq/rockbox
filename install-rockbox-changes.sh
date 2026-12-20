#!/usr/bin/env bash
set -euo pipefail

ipod_mount=/media/imran/IPOD
mount_path_set=false
force_build=false
while [[ $# -gt 0 ]]; do
    case "$1" in
        --build)
            force_build=true
            ;;
        -h|--help)
            printf 'Usage: %s [--build] [iPod-mount-path]\n' "$0"
            printf 'Build only if the package is missing/invalid, unless --build is given.\n'
            exit 0
            ;;
        -*)
            printf 'Unknown option: %s\nUsage: %s [--build] [iPod-mount-path]\n' \
                "$1" "$0" >&2
            exit 2
            ;;
        *)
            if [[ "$mount_path_set" == true ]]; then
                printf 'Usage: %s [--build] [iPod-mount-path]\n' "$0" >&2
                exit 2
            fi
            ipod_mount="$1"
            mount_path_set=true
            ;;
    esac
    shift
done

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
build_dir="$repo_root/build-ipod6g"
sim_rockbox="$repo_root/build-ipod6g-sim/simdisk/.rockbox"
package="$build_dir/rockbox.zip"
source_favourites="$sim_rockbox/favourite_artists.txt"
backup_root="${ROCKBOX_CONFIG_BACKUP_DIR:-$HOME/rockbox-ipod-config-backups}"
target_dir="$ipod_mount/.rockbox"
font_files=(
    14-Ubuntu-B.fnt
    16-Inter-SemiBold.fnt
    16-NotoSans-Bold.fnt
    20-SFCompactText-SemiBold.fnt
    22-SF-Compact-Display-Semibold.fnt
)
required_package_members=(
    .rockbox/themes/iRB_Classic.cfg
    .rockbox/wps/iRB_Classic.wps
    .rockbox/wps/iRB_Classic.sbs
    .rockbox/wps/iRB_Classic.fms
    .rockbox/wps/iRB_Classic/iRB_Classic_bg.bmp
    .rockbox/backdrops/iRB_Classic.bmp
)

package_is_valid()
{
    [[ -f "$package" ]] || return 1
    unzip -tq "$package" >/dev/null || return 1

    local package_members
    package_members="$(unzip -Z1 "$package")" || return 1
    local member
    for member in "${required_package_members[@]}"; do
        grep -Fqx "$member" <<< "$package_members" || return 1
    done
}

if ! mountpoint -q -- "$ipod_mount"; then
    printf 'Error: %s is not a mounted filesystem\n' "$ipod_mount" >&2
    exit 1
fi
if [[ ! -d "$target_dir" ]]; then
    printf 'Error: %s does not contain a .rockbox directory\n' "$ipod_mount" >&2
    exit 1
fi
if [[ ! -f "$source_favourites" ]]; then
    printf 'Error: simulator favourites file is missing: %s\n' "$source_favourites" >&2
    exit 1
fi
for font in "${font_files[@]}"; do
    if [[ ! -f "$sim_rockbox/fonts/$font" ]]; then
        printf 'Error: required theme font is missing: %s\n' "$sim_rockbox/fonts/$font" >&2
        exit 1
    fi
done

if [[ "$force_build" == true ]] || ! package_is_valid; then
    printf '%s\n' \
        'Building the iPod package.' \
        'Absent BDF font sources may be reported; precompiled theme fonts will be copied from the simulator.'
    make -C "$build_dir" zip
fi
if ! package_is_valid; then
    printf 'Error: iPod package is missing, invalid, or lacks required theme files: %s\n' \
        "$package" >&2
    exit 1
fi

stamp="$(date +%Y%m%d-%H%M%S)-$$"
mkdir -p -- "$backup_root"
backup_root="$(cd -- "$backup_root" && pwd -P)"
config_archive="$backup_root/rockbox-config-$stamp.tar"
(
    cd -- "$ipod_mount"
    # Save Rockbox settings, theme configs, tag navigation, ignore lists and favourites.
    find .rockbox -type f \
        \( -name '*.cfg' -o -name '*.cfg.*' -o -name '*.config' \
           -o -name '*.ignore' -o -name 'favourite_*.txt' \
           -o -name '.playlist_control*' \) -print0 |
        tar --null --files-from=- -cpf "$config_archive"
)
config_count="$(tar -tf "$config_archive" | wc -l | tr -d '[:space:]')"
if [[ "$config_count" -eq 0 ]]; then
    printf 'Error: no Rockbox config files were found to back up\n' >&2
    exit 1
fi

if [[ -f "$target_dir/rockbox.ipod" ]]; then
    cp -p -- "$target_dir/rockbox.ipod" \
        "$target_dir/.rockbox.ipod.backup-$stamp"
fi

restore_configs=true
restore_device_configs()
{
    if [[ "$restore_configs" == true ]]; then
        tar -xpf "$config_archive" -C "$ipod_mount"
        restore_configs=false
    fi
}
trap restore_device_configs EXIT

unzip -oq "$package" -d "$ipod_mount"
restore_device_configs

# Restore the generated theme config and simulator favourites after user configs.
unzip -oq "$package" '.rockbox/themes/iRB_Classic.cfg' -d "$ipod_mount"
config_file="$target_dir/config.cfg"
if grep -Eq '^[[:space:]]*scrollbar[[:space:]]*:' "$config_file"; then
    sed -i -E 's/^[[:space:]]*scrollbar[[:space:]]*:.*/scrollbar: right/' \
        "$config_file"
else
    printf '\nscrollbar: right\n' >> "$config_file"
fi
mkdir -p -- "$target_dir/fonts"
for font in "${font_files[@]}"; do
    install -m 0644 -- "$sim_rockbox/fonts/$font" "$target_dir/fonts/$font"
done
install -m 0644 -- "$source_favourites" "$target_dir/favourite_artists.txt"
sync
printf 'Installed Rockbox package and iRB_Classic assets to %s\n' "$target_dir"
printf 'Set the navigation scrollbar to the right in %s\n' "$config_file"
printf 'Backed up and restored %s config files; archive: %s\n' \
    "$config_count" "$config_archive"
