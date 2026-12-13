from datetime import date
import json
from pathlib import Path
import platform
import random
import re
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request

from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageStat

if platform.system() == "Windows":
    import ctypes

CACHE_DIR = Path("cache")
CACHE_DIR.mkdir(exist_ok=True)
LYRICS_CACHE_DIR = CACHE_DIR / "lyrics"
LYRICS_CACHE_DIR.mkdir(exist_ok=True)

STATE_FILE = Path("state.json")
FALLBACK_COVER = Path(r"images\kanye-west.jpg")

DEFAULT_SONGS = [
    {
        "song_name": "I Wonder",
        "artist_name": "Kanye West",
        "path": r"images\kanye-west.jpg",
    },
    {
        "song_name": "Money",
        "artist_name": "Pink Floyd",
        "path": r"images\pink-floyd.jpg",
    },
]

DENSE_CHAR_LIST = " .'`^\",:;Il!i><~+_-?][}{1)(|\\/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$"
CURATED_CHAR_LIST = " .:-=+*#%@&$BWM"

WALLPAPER_WIDTH = 1920
WALLPAPER_HEIGHT = 1080


def load_monospace_font(size):
    """Tries common system monospace fonts first, then falls back to Pillow's built-in font."""
    candidates = [
        r"C:\Windows\Fonts\consola.ttf",
        r"C:\Windows\Fonts\lucon.ttf",
        "/System/Library/Fonts/Menlo.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    ]
    for font_path in candidates:
        if Path(font_path).exists():
            try:
                return ImageFont.truetype(font_path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _sanitize_lyric_stream(raw_text, fallback_phrase):
    """Cleans lyric text into a smooth, continuous character stream for rendering."""
    if not raw_text or not raw_text.strip():
        cleaned = fallback_phrase
    else:
        # Remove bracketed section headers like [Chorus] or [Verse 1]
        cleaned = re.sub(r"\[[^\]]*\]", " ", raw_text)
        # Replace newlines/tabs with a subtle separator so lines don't run into each other
        cleaned = re.sub(r"[\r\n\t]+", " · ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if len(cleaned) < 12:
            cleaned = f"{cleaned} • {fallback_phrase}" if cleaned else fallback_phrase

    # Ensure the stream loops cleanly with a bullet divider
    stream = f"{cleaned} • "
    while len(stream) < 4000:
        stream += stream
    return stream


def fetch_lyrics_text(song_name, artist_name):
    """Fetches plain lyrics from LRCLIB with local caching and title/artist fallback."""
    fallback_phrase = f"{song_name.upper()} • {artist_name.upper()}"
    cache_key = re.sub(r"[^a-z0-9]+", "_", f"{artist_name}_{song_name}".lower()).strip("_") or "track"
    cache_file = LYRICS_CACHE_DIR / f"{cache_key}.txt"

    if cache_file.exists():
        cached = cache_file.read_text(encoding="utf-8", errors="ignore").strip()
        if cached:
            return _sanitize_lyric_stream(cached, fallback_phrase)

    headers = {"User-Agent": "ASCIIAlbumCover/1.1 (https://github.com/r0n3l34020/ascii-cover-art-wallpaper)"}

    # 1. Exact lookup on LRCLIB
    exact_params = urllib.parse.urlencode({
        "artist_name": artist_name,
        "track_name": song_name,
    })
    exact_url = f"https://lrclib.net/api/get?{exact_params}"

    raw_lyrics = ""
    try:
        req = urllib.request.Request(exact_url, headers=headers)
        with urllib.request.urlopen(req, timeout=8) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="ignore"))
            if not payload.get("instrumental"):
                raw_lyrics = payload.get("plainLyrics") or ""
                if not raw_lyrics and payload.get("syncedLyrics"):
                    raw_lyrics = re.sub(r"\[\d{2}:\d{2}(?:\.\d{1,3})?\]", "", payload["syncedLyrics"])
    except Exception:
        raw_lyrics = ""

    # 2. Fallback search if exact match missed
    if not raw_lyrics:
        search_params = urllib.parse.urlencode({"q": f"{song_name} {artist_name}"})
        search_url = f"https://lrclib.net/api/search?{search_params}"
        try:
            req = urllib.request.Request(search_url, headers=headers)
            with urllib.request.urlopen(req, timeout=8) as resp:
                items = json.loads(resp.read().decode("utf-8", errors="ignore"))
                if isinstance(items, list) and items:
                    for item in items:
                        if not item.get("instrumental") and item.get("plainLyrics"):
                            raw_lyrics = item["plainLyrics"]
                            break
        except Exception:
            raw_lyrics = ""

    if raw_lyrics.strip():
        try:
            cache_file.write_text(raw_lyrics.strip(), encoding="utf-8")
        except OSError:
            pass

    return _sanitize_lyric_stream(raw_lyrics, fallback_phrase)


def fetch_itunes_cover(song_name, artist_name, local_path, headers):
    """Searches the iTunes Store API for high-res cover art when a feed lacks one."""
    query = urllib.parse.urlencode({
        "term": f"{song_name} {artist_name}",
        "entity": "song",
        "limit": 1,
    })
    domain = ".".join(["itunes", "apple", "com"])
    itunes_url = f"https://{domain}/search?{query}"

    try:
        req = urllib.request.Request(itunes_url, headers=headers)
        with urllib.request.urlopen(req, timeout=8) as resp:
            results = json.loads(resp.read().decode().strip()).get("results", [])
            if results:
                art_url = results[0].get("artworkUrl100", "").replace("100x100bb", "600x600bb")
                if art_url:
                    img_req = urllib.request.Request(art_url, headers=headers)
                    with urllib.request.urlopen(img_req, timeout=8) as img_resp:
                        local_path.write_bytes(img_resp.read())
                    return True
    except Exception as e:
        print(f"iTunes cover lookup failed for {song_name}: {e}")
    return False


def search_song_directly(song_query, artist_query=""):
    """Looks up a song/artist manually, downloads its cover to cache, and returns a song dict."""
    headers = {"User-Agent": "ASCIIAlbumCover/1.1"}
    search_term = f"{song_query} {artist_query}".strip()
    query = urllib.parse.urlencode({
        "term": search_term,
        "entity": "song",
        "limit": 10,
    })
    domain = ".".join(["itunes", "apple", "com"])
    itunes_url = f"https://{domain}/search?{query}"

    try:
        req = urllib.request.Request(itunes_url, headers=headers)
        with urllib.request.urlopen(req, timeout=8) as resp:
            results = json.loads(resp.read().decode().strip()).get("results", [])
            if not results:
                print(f"No official results found for '{search_term}'.")
                return None

            best_hit = None
            target_song = song_query.lower().strip()
            target_artist = artist_query.lower().strip()

            for item in results:
                track_name = item.get("trackName", "").lower()
                artist_name = item.get("artistName", "").lower()
                if target_song in track_name and ((not target_artist) or (target_artist in artist_name)):
                    best_hit = item
                    break

            if not best_hit:
                best_hit = results[0]

            official_song = best_hit.get("trackName", song_query)
            official_artist = best_hit.get("artistName", "Unknown Artist")
            art_url = best_hit.get("artworkUrl100", "").replace("100x100bb", "600x600bb")

            local_path = CACHE_DIR / "search_cover.jpg"
            downloaded = False

            if art_url:
                img_req = urllib.request.Request(art_url, headers=headers)
                with urllib.request.urlopen(img_req, timeout=8) as img_resp:
                    local_path.write_bytes(img_resp.read())
                downloaded = True

            return {
                "song_name": official_song,
                "artist_name": official_artist,
                "path": str(local_path) if downloaded else str(FALLBACK_COVER),
            }
    except Exception as e:
        print(f"Search failed: {e}")
        return None


def fetch_weekly_tracks(username, limit=7):
    """Fetches weekly top tracks (or recent tracks fallback) from Libre.fm and caches covers."""
    headers = {"User-Agent": f"ASCIIAlbumCover/1.1 (user:{username})"}

    def query_librefm(method, extra_params=None):
        query_dict = {
            "method": method,
            "user": username,
            "limit": limit,
            "api_key": "ascii_cover",
            "format": "json",
        }
        if extra_params:
            query_dict.update(extra_params)
        params = urllib.parse.urlencode(query_dict)

        api_endpoints = [
            "/".join(["https://libre.fm", "2.0", ""]) + f"?{params}",
            "/".join(["http://libre.fm", "2.0", ""]) + f"?{params}",
        ]

        for full_url in api_endpoints:
            try:
                req = urllib.request.Request(full_url, headers=headers)
                with urllib.request.urlopen(req, timeout=10) as response:
                    return json.loads(response.read().decode().strip())
            except Exception:
                continue
        return None

    data = query_librefm("user.gettoptracks", {"period": "7day"})
    raw_tracks = data.get("toptracks", {}).get("track", []) if data else []

    if not raw_tracks:
        print("No 7-day top tracks yet—fetching your recent tracks instead...")
        data = query_librefm("user.getrecenttracks")
        raw_tracks = data.get("recenttracks", {}).get("track", []) if data else []

    if not raw_tracks:
        print("No scrobbles found on Libre.fm yet. Using backup songs.")
        return DEFAULT_SONGS

    if isinstance(raw_tracks, dict):
        raw_tracks = [raw_tracks]

    tracks = []
    seen_songs = set()

    for item in raw_tracks:
        song_name = item.get("name", "Unknown Track")
        artist_data = item.get("artist", {})
        if isinstance(artist_data, dict):
            artist_name = artist_data.get("name") or artist_data.get("#text") or "Unknown Artist"
        else:
            artist_name = str(artist_data)

        song_key = (song_name.lower(), artist_name.lower())
        if song_key in seen_songs:
            continue
        seen_songs.add(song_key)

        images = item.get("image", [])
        image_url = images[-1].get("#text", "") if images else ""
        local_path = CACHE_DIR / f"track_{len(tracks)}.jpg"

        downloaded = False
        if image_url:
            try:
                cover_req = urllib.request.Request(image_url, headers=headers)
                with urllib.request.urlopen(cover_req, timeout=8) as img_resp:
                    local_path.write_bytes(img_resp.read())
                downloaded = True
            except Exception:
                pass

        if not downloaded:
            downloaded = fetch_itunes_cover(song_name, artist_name, local_path, headers)

        tracks.append({
            "song_name": song_name,
            "artist_name": artist_name,
            "path": str(local_path) if downloaded else str(FALLBACK_COVER),
        })

        if len(tracks) >= limit:
            break

    return tracks


def get_todays_song(username, force_refresh=False):
    """Loads or refreshes the 7-day track rotation from state.json and picks today's track."""
    today = date.today()
    needs_refresh = force_refresh or not STATE_FILE.exists()
    state = {}

    if not needs_refresh:
        try:
            state = json.loads(STATE_FILE.read_text())
            week_start = date.fromisoformat(state["week_start"])
            day_offset = (today - week_start).days
            if day_offset >= 7 or not state.get("tracks"):
                needs_refresh = True
        except (json.JSONDecodeError, KeyError, ValueError):
            needs_refresh = True

    if needs_refresh:
        print("Fetching fresh weekly tracks from Libre.fm...")
        state = {
            "week_start": today.isoformat(),
            "tracks": fetch_weekly_tracks(username),
            "used_tracks": [],
        }
        day_offset = 0

    tracks = state["tracks"]
    idx = day_offset % len(tracks)

    while idx in state["used_tracks"] and len(state["used_tracks"]) < len(tracks):
        idx = (idx + 1) % len(tracks)

    if idx not in state["used_tracks"]:
        state["used_tracks"].append(idx)

    STATE_FILE.write_text(json.dumps(state, indent=2))
    return tracks[idx]


def _prepare_enhanced_cover(image_path, max_cols=None, char_aspect_ratio=0.55):
    """Resizes cover art to target character cells and applies adaptive contrast/brightness."""
    safe_path = Path(image_path) if Path(image_path).exists() else FALLBACK_COVER

    with Image.open(safe_path) as cover_art:
        org_width, org_height = cover_art.size
        if max_cols is None:
            terminal_width = shutil.get_terminal_size((80, 20)).columns
            target_width = max(20, min(120, terminal_width - 2))
        else:
            target_width = max(20, max_cols)

        aspect_ratio = org_height / max(1, org_width)
        target_height = max(1, int(target_width * aspect_ratio * char_aspect_ratio))
        shrink = cover_art.resize((target_width, target_height), Image.Resampling.LANCZOS)

    temp_gray = shrink.convert("L")
    stats = ImageStat.Stat(temp_gray)
    avg_brightness = stats.mean[0]
    contrast_spread = stats.stddev[0]

    if contrast_spread < 45:
        contrast_factor = 1.6
    elif contrast_spread > 75:
        contrast_factor = 1.1
    else:
        contrast_factor = 1.35

    if avg_brightness < 85:
        brightness_factor = 1.3
    elif avg_brightness > 170:
        brightness_factor = 0.9
    else:
        brightness_factor = 1.05

    enhanced = ImageEnhance.Contrast(shrink).enhance(contrast_factor)
    enhanced = ImageEnhance.Brightness(enhanced).enhance(brightness_factor)
    return enhanced.convert("RGB"), enhanced.convert("L"), avg_brightness, contrast_spread


def generate_ascii_grid(image_path, max_cols=None, char_aspect_ratio=0.55, clean_mode=None):
    """
    Converts an image into a 2D grid of (char, (r, g, b)) cells and ANSI terminal lines.
    Returning structured cells lets the image renderer draw exact RGB colors per character.
    """
    rgb_image, gray_scale, avg_brightness, contrast_spread = _prepare_enhanced_cover(
        image_path, max_cols=max_cols, char_aspect_ratio=char_aspect_ratio
    )

    if clean_mode is None:
        clean_mode = not (avg_brightness < 95 or contrast_spread < 50)

    if clean_mode:
        char_list = CURATED_CHAR_LIST
        jitter_limit = 0
    else:
        char_list = DENSE_CHAR_LIST
        jitter_limit = 4 if contrast_spread < 50 else 0

    width, height = gray_scale.size
    grid = []
    ansi_lines = []

    for y in range(height):
        row_cells = []
        ansi_row = ""
        for x in range(width):
            brightness = gray_scale.getpixel((x, y))
            r, g, b = rgb_image.getpixel((x, y))
            if jitter_limit > 0:
                brightness = max(0, min(255, brightness + random.randint(-jitter_limit, jitter_limit)))
            normalized = brightness / 255
            index = int(normalized * (len(char_list) - 1))
            ch = char_list[index]
            row_cells.append((ch, (r, g, b)))
            ansi_row += f"\033[38;2;{r};{g};{b}m{ch}"
        ansi_row += "\033[0m"
        grid.append(row_cells)
        ansi_lines.append(ansi_row)

    return grid, "\n".join(ansi_lines)


def generate_lyric_grid(image_path, lyrics_text, max_cols=None, char_aspect_ratio=0.55, clean_mode=None):
    """
    Renders cover art using the song's lyrics as the character stream, modulating
    visibility and color brightness by each pixel's luminance so the cover art stays clear.
    """
    rgb_image, gray_scale, avg_brightness, contrast_spread = _prepare_enhanced_cover(
        image_path, max_cols=max_cols, char_aspect_ratio=char_aspect_ratio
    )

    if clean_mode is None:
        clean_mode = not (avg_brightness < 95 or contrast_spread < 50)

    stream = lyrics_text if lyrics_text else "LYRICS • "
    stream_len = len(stream)
    cursor = 0

    # In clean_mode, very dark shadows drop out to spaces so the subject pops crisply.
    # In detailed mode, shadow thresholds are lower so subtle shapes stay visible.
    shadow_cutoff = 24 if clean_mode else 12

    width, height = gray_scale.size
    grid = []
    ansi_lines = []

    for y in range(height):
        row_cells = []
        ansi_row = ""
        for x in range(width):
            brightness = gray_scale.getpixel((x, y))
            r, g, b = rgb_image.getpixel((x, y))

            raw_ch = stream[cursor % stream_len]
            cursor += 1

            # Replace spaces with a subtle dot in bright zones so highlights don't leave blank holes
            if raw_ch == " ":
                ch = "·" if brightness > 140 else " "
            else:
                ch = raw_ch

            if brightness < shadow_cutoff or ch == " ":
                row_cells.append((" ", (0, 0, 0)))
                ansi_row += "\033[38;2;0;0;0m "
            else:
                # Boost vividness slightly for bright lyrics and temper dark midtones gently
                luma_boost = min(1.35, max(0.55, 0.55 + (brightness / 255.0) * 0.75))
                cr = min(255, int(r * luma_boost))
                cg = min(255, int(g * luma_boost))
                cb = min(255, int(b * luma_boost))
                row_cells.append((ch, (cr, cg, cb)))
                ansi_row += f"\033[38;2;{cr};{cg};{cb}m{ch}"

        ansi_row += "\033[0m"
        grid.append(row_cells)
        ansi_lines.append(ansi_row)

    return grid, "\n".join(ansi_lines)


def cleanup_old_wallpapers(keep_path=None):
    """Temporary helper: deletes previously generated wallpaper files before writing a new one."""
    keep_resolved = Path(keep_path).resolve() if keep_path else None
    for old_file in CACHE_DIR.glob("daily_wallpaper_*.png"):
        try:
            if keep_resolved and old_file.resolve() == keep_resolved:
                continue
            old_file.unlink()
        except OSError:
            pass


def make_vertical_label(text, font, fill_rgb, max_height):
    """Draws text horizontally on a transparent strip, rotates it 90 deg, and caps height."""
    if not text:
        return None

    draw_dummy = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    bbox = draw_dummy.textbbox((0, 0), text, font=font)
    text_w = max(1, bbox[2] - bbox[0])
    text_h = max(1, bbox[3] - bbox[1])

    strip = Image.new("RGBA", (text_w + 16, text_h + 16), (0, 0, 0, 0))
    strip_draw = ImageDraw.Draw(strip)
    strip_draw.text((8 - bbox[0], 8 - bbox[1]), text, font=font, fill=(*fill_rgb, 235))

    rotated = strip.rotate(90, expand=True)

    if rotated.height > max_height:
        scale = max_height / rotated.height
        new_w = max(1, int(rotated.width * scale))
        rotated = rotated.resize((new_w, max_height), Image.Resampling.LANCZOS)

    return rotated


def render_wallpaper(
    song,
    output_path,
    width=WALLPAPER_WIDTH,
    height=WALLPAPER_HEIGHT,
    clean_mode=None,
    render_mode="ascii",
    lyrics_text=None,
):
    """Renders cover-proportioned ASCII or Lyric art centered on a black background with vertical side text."""
    canvas = Image.new("RGBA", (width, height), (0, 0, 0, 255))

    side_margin_w = int(width * 0.16)
    top_bottom_margin = int(height * 0.12)
    usable_w = max(120, width - (2 * side_margin_w))
    usable_h = max(120, height - (2 * top_bottom_margin))

    font_size = 14
    ascii_font = load_monospace_font(font_size)
    probe = ImageDraw.Draw(canvas)
    bbox = probe.textbbox((0, 0), "M", font=ascii_font)
    cell_w = max(6, bbox[2] - bbox[0])
    cell_h = max(10, int((bbox[3] - bbox[1]) * 1.15))

    safe_path = Path(song["path"]) if Path(song["path"]).exists() else FALLBACK_COVER
    with Image.open(safe_path) as cover_art:
        org_w, org_h = cover_art.size
        cover_ratio = org_h / max(1, org_w)
        stats = ImageStat.Stat(cover_art.convert("L"))
        detail_spread = stats.stddev[0]

    detail_boost = max(0.88, min(1.12, 0.85 + (detail_spread / 180.0)))
    max_box_px = int(min(usable_w, usable_h) * detail_boost)
    max_box_px = max(160, min(max_box_px, usable_w, usable_h))

    if cover_ratio >= 1.0:
        target_vis_h = max_box_px
        target_vis_w = max(80, int(target_vis_h / cover_ratio))
    else:
        target_vis_w = max_box_px
        target_vis_h = max(80, int(target_vis_w * cover_ratio))

    cols = max(24, target_vis_w // cell_w)
    rows = max(12, target_vis_h // cell_h)

    if rows * cell_h > usable_h:
        fit_scale = usable_h / max(1, rows * cell_h)
        cols = max(20, int(cols * fit_scale))
        rows = max(10, int(rows * fit_scale))

    with Image.open(safe_path) as cover_art:
        resized_cover = cover_art.resize((cols, rows), Image.Resampling.LANCZOS)
        temp_path = CACHE_DIR / "_temp_cover_fit.png"
        resized_cover.save(temp_path)

    try:
        if render_mode == "lyrics":
            resolved_lyrics = lyrics_text or fetch_lyrics_text(song["song_name"], song["artist_name"])
            grid, _ = generate_lyric_grid(
                temp_path,
                lyrics_text=resolved_lyrics,
                max_cols=cols,
                char_aspect_ratio=1.0,
                clean_mode=clean_mode,
            )
        else:
            grid, _ = generate_ascii_grid(
                temp_path,
                max_cols=cols,
                char_aspect_ratio=1.0,
                clean_mode=clean_mode,
            )
    finally:
        if temp_path.exists():
            temp_path.unlink()

    trimmed_grid = [row[:cols] for row in grid[:rows]]
    actual_rows = len(trimmed_grid)
    actual_cols = len(trimmed_grid[0]) if actual_rows else 0

    art_w = actual_cols * cell_w
    art_h = actual_rows * cell_h
    start_x = (width - art_w) // 2
    start_y = (height - art_h) // 2

    art_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(art_layer)

    for y_idx, row_cells in enumerate(trimmed_grid):
        py = start_y + y_idx * cell_h
        for x_idx, (ch, (r, g, b)) in enumerate(row_cells):
            if ch != " ":
                px = start_x + x_idx * cell_w
                draw.text((px, py), ch, font=ascii_font, fill=(r, g, b, 255))

    canvas = Image.alpha_composite(canvas, art_layer)

    title_font = load_monospace_font(28)
    artist_font = load_monospace_font(20)
    right_space_x = start_x + art_w + 28

    if width - right_space_x >= 60:
        max_label_h = max(60, art_h)
        title_strip = make_vertical_label(song["song_name"], title_font, (245, 245, 245), max_label_h)
        artist_strip = make_vertical_label(song["artist_name"], artist_font, (195, 195, 205), max_label_h)

        if title_strip and artist_strip:
            title_x = right_space_x
            artist_x = min(width - artist_strip.width - 16, title_x + title_strip.width + 14)
            title_y = start_y + max(0, (art_h - title_strip.height) // 2)
            artist_y = start_y + max(0, (art_h - artist_strip.height) // 2)
            canvas.alpha_composite(title_strip, (title_x, title_y))
            canvas.alpha_composite(artist_strip, (artist_x, artist_y))

    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out_file, format="PNG")
    return out_file


def set_desktop_wallpaper(image_path):
    """Applies the saved image as the desktop wallpaper on supported OSes."""
    abs_path = str(Path(image_path).resolve())
    system_name = platform.system()

    if system_name == "Windows":
        spi_setdeskwallpaper = 20
        spif_updateinifile = 0x01
        spif_sendchange = 0x02
        ok = ctypes.windll.user32.SystemParametersInfoW(
            spi_setdeskwallpaper,
            0,
            abs_path,
            spif_updateinifile | spif_sendchange,
        )
        if not ok:
            raise OSError(f"Windows rejected wallpaper update for: {abs_path}")
        return True

    print(f"Automatic wallpaper setting is currently implemented for Windows; saved image at: {abs_path}")
    return False


def display_song(song, clean_mode=None, make_wallpaper=True, apply_wallpaper=True, render_mode="ascii"):
    """Prints colored ASCII or Lyric art in the terminal and optionally updates the wallpaper."""
    lyrics_text = None
    if render_mode == "lyrics":
        lyrics_text = fetch_lyrics_text(song["song_name"], song["artist_name"])
        _, ansi_art = generate_lyric_grid(song["path"], lyrics_text=lyrics_text, clean_mode=clean_mode)
        mode_label = "LYRICS MODE"
    else:
        _, ansi_art = generate_ascii_grid(song["path"], clean_mode=clean_mode)
        mode_label = "ASCII MODE"

    print(ansi_art)
    print(f"\n{song['song_name']} - {song['artist_name']} [{mode_label}]")
    print("=" * 60)

    if make_wallpaper:
        wall_path = CACHE_DIR / "daily_wallpaper_0.png"
        cleanup_old_wallpapers(keep_path=wall_path)
        saved = render_wallpaper(
            song,
            wall_path,
            clean_mode=clean_mode,
            render_mode=render_mode,
            lyrics_text=lyrics_text,
        )
        print(f"Wallpaper rendered to: {saved}")
        if apply_wallpaper:
            try:
                set_desktop_wallpaper(saved)
                print("Desktop wallpaper updated.")
            except Exception as e:
                print(f"Could not apply desktop wallpaper automatically: {e}")


def prompt_render_mode(default_mode="ascii"):
    """Asks the user whether to render classic ASCII art or Lyrics art."""
    prompt = "Render style: [1] Classic ASCII, [2] Lyrics Art (default: 1): " if default_mode == "ascii" else "Render style: [1] Classic ASCII, [2] Lyrics Art (default: 2): "
    pick = input(prompt).strip().lower()
    if pick in ("2", "l", "lyrics"):
        return "lyrics"
    if pick in ("1", "a", "ascii"):
        return "ascii"
    return default_mode


def run_scheduled_mode(username="r0n3l", apply_wallpaper=True, render_mode="ascii"):
    """Non-interactive daily mode built for Task Scheduler / cron."""
    todays_song = get_todays_song(username, force_refresh=False)
    display_song(todays_song, make_wallpaper=True, apply_wallpaper=apply_wallpaper, render_mode=render_mode)


if __name__ == "__main__":
    LIBREFM_USER = "r0n3l"

    # Flags:
    #   --auto-wallpaper : runs today's song non-interactively and sets wallpaper
    #   --no-set         : generates the PNG wallpaper in cache/ without changing your live desktop
    #   --lyrics         : defaults to Lyrics Mode
    args = set(sys.argv[1:])
    cli_mode = "lyrics" if "--lyrics" in args else "ascii"

    if "--auto-wallpaper" in args:
        run_scheduled_mode(LIBREFM_USER, apply_wallpaper="--no-set" not in args, render_mode=cli_mode)
        sys.exit(0)

    while True:
        print("\n=== ASCII & Lyric Album Cover Generator ===")
        print("1. Today's Pick from My Weekly Top Played (Libre.fm)")
        print("2. Search for Any Song")
        print("Q. Quit")

        choice = input("\nChoose an option (1, 2, or Q): ").strip().lower()

        if choice in ("q", "quit"):
            print("Goodbye!")
            break

        elif choice == "1":
            refresh_ask = input("Force refresh weekly list from Libre.fm? (y/N, or 'b' to go back): ").strip().lower()
            if refresh_ask in ("b", "back"):
                continue

            selected_mode = prompt_render_mode(default_mode=cli_mode)
            todays_song = get_todays_song(LIBREFM_USER, force_refresh=(refresh_ask == "y"))
            display_song(
                todays_song,
                make_wallpaper=True,
                apply_wallpaper="--no-set" not in args,
                render_mode=selected_mode,
            )

        elif choice == "2":
            while True:
                song_query = input("\nEnter song title (or 'b' to go back to menu): ").strip()
                if song_query.lower() in ("b", "back"):
                    break
                if not song_query:
                    print("Song title cannot be empty.")
                    continue

                artist_query = input("Enter artist name (optional, Enter to skip, or 'b' to retype song): ").strip()
                if artist_query.lower() in ("b", "back"):
                    continue

                selected_mode = prompt_render_mode(default_mode=cli_mode)
                confirm = input(
                    f"Search for '{song_query}' by '{artist_query or 'Any Artist'}' in {selected_mode.upper()} mode? (Y/n, or 'b' to retype): "
                ).strip().lower()
                if confirm in ("n", "no", "b", "back"):
                    continue

                print(f"\nSearching for '{song_query}'...")
                found_song = search_song_directly(song_query, artist_query)
                if found_song:
                    display_song(
                        found_song,
                        make_wallpaper=True,
                        apply_wallpaper="--no-set" not in args,
                        render_mode=selected_mode,
                    )
                    break
                else:
                    retry = input("Try searching again? (Y/n): ").strip().lower()
                    if retry in ("n", "no"):
                        break
        else:
            print("Invalid choice. Please enter 1, 2, or Q.")