#!/usr/bin/env python3
"""Apply brand/brand.config.json and brand assets to the Flutter Android fork.

Keeps diffs small and upstream-merge-friendly:
- Never renames `name: omi` in app/pubspec.yaml.
- Never changes `namespace "com.friend.ios"` or Kotlin/Pigeon packages.
- Refuses to change `applicationId` once `lockPackageId` is true.
- Updates `OmiPalette` tokens in app/lib/ui/omi_tokens.dart (passes color_token_guard_test.dart).
- Strips h.omi.me / try.omi.me intent-filters when `stripOmiDeepLinks` is true.
- Syncs generated launcher icons into flavor dirs (`src/prod/res/` & `src/dev/res/`),
  which otherwise override `src/main/res/` mipmaps in Gradle builds.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import struct
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

try:
    from PIL import Image  # type: ignore
except ImportError:
    Image = None

HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
PKG_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "brand" / "brand.config.json"

BUILD_GRADLE = ROOT / "app" / "android" / "app" / "build.gradle"
FLAVORS_DART = ROOT / "app" / "lib" / "flavors.dart"
TOKENS_DART = ROOT / "app" / "lib" / "ui" / "omi_tokens.dart"
INSTALL_XML = ROOT / "app" / "android" / "app" / "src" / "main" / "res" / "values" / "install.xml"
STYLES_V31 = ROOT / "app" / "android" / "app" / "src" / "main" / "res" / "values-v31" / "styles.xml"
STYLES_NIGHT_V31 = ROOT / "app" / "android" / "app" / "src" / "main" / "res" / "values-night-v31" / "styles.xml"
MAIN_MANIFEST = ROOT / "app" / "android" / "app" / "src" / "main" / "AndroidManifest.xml"
PUBSPEC_YAML = ROOT / "app" / "pubspec.yaml"

RES_MAIN = ROOT / "app" / "android" / "app" / "src" / "main" / "res"
RES_PROD = ROOT / "app" / "android" / "app" / "src" / "prod" / "res"
RES_DEV = ROOT / "app" / "android" / "app" / "src" / "dev" / "res"
ASSETS_IMAGES = ROOT / "app" / "assets" / "images"

MIPMAP_DENSITIES = ("mipmap-mdpi", "mipmap-hdpi", "mipmap-xhdpi", "mipmap-xxhdpi", "mipmap-xxxhdpi")
ADAPTIVE_ICON_XML = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
    '  <background android:drawable="@mipmap/ic_launcher_background"/>\n'
    '  <foreground android:drawable="@mipmap/ic_launcher_foreground"/>\n'
    '  <monochrome android:drawable="@mipmap/ic_launcher_monochrome"/>\n'
    '</adaptive-icon>'
)


def read_png_size(path: Path) -> Optional[Tuple[int, int]]:
    try:
        with path.open("rb") as f:
            header = f.read(24)
        if len(header) >= 24 and header[:8] == b"\x89PNG\r\n\x1a\n" and header[12:16] == b"IHDR":
            w, h = struct.unpack(">II", header[16:24])
            return int(w), int(h)
    except OSError:
        return None
    return None


def hex_to_dart(hex_color: str) -> str:
    return f"Color(0xFF{hex_color[1:].upper()})"


def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    return int(hex_color[1:3], 16), int(hex_color[3:5], 16), int(hex_color[5:7], 16)


def load_and_validate_config(config_path: Path) -> Dict:
    if not config_path.exists():
        raise SystemExit(f"ERROR: Config file not found: {config_path}")
    cfg = json.loads(config_path.read_text(encoding="utf-8"))

    required_str = ("appName", "androidPackageId", "iconPath", "logoInAppPath")
    for key in required_str:
        val = cfg.get(key)
        if not isinstance(val, str) or not val.strip():
            raise SystemExit(f"ERROR: Missing or empty required field '{key}' in {config_path}")

    if not PKG_RE.match(cfg["androidPackageId"]):
        raise SystemExit(
            f"ERROR: Invalid androidPackageId '{cfg['androidPackageId']}'. "
            "Use lowercase reverse-domain notation (e.g., com.company.app)."
        )

    dev_pkg = cfg.get("androidDevPackageId") or f"{cfg['androidPackageId']}.dev"
    if not PKG_RE.match(dev_pkg):
        raise SystemExit(f"ERROR: Invalid androidDevPackageId '{dev_pkg}'.")
    cfg["androidDevPackageId"] = dev_pkg

    cfg.setdefault("devAppName", f"{cfg['appName']} Dev")
    slug = cfg.get("appSlug") or re.sub(r"[^a-z0-9]+", "-", cfg["appName"].lower()).strip("-") or "app"
    if not SLUG_RE.match(slug):
        raise SystemExit(f"ERROR: Invalid appSlug '{slug}'. Use lowercase letters, digits, '-' or '_'.")
    cfg["appSlug"] = slug

    colors = cfg.get("colors", {})
    for key, val in colors.items():
        if key.endswith("Hex") and (not isinstance(val, str) or not HEX_RE.match(val)):
            raise SystemExit(f"ERROR: Color '{key}' must be #RRGGBB, got {val!r}")

    icon_file = ROOT / cfg["iconPath"]
    logo_file = ROOT / cfg["logoInAppPath"]
    if not icon_file.exists():
        raise SystemExit(f"ERROR: Icon file not found: {icon_file}")
    if not logo_file.exists():
        raise SystemExit(f"ERROR: In-app logo file not found: {logo_file}")

    icon_size = read_png_size(icon_file)
    if icon_size is None:
        print(f"WARNING: {cfg['iconPath']} is not a PNG (recommended: 1024x1024 PNG).")
    else:
        w, h = icon_size
        if w != h:
            print(f"WARNING: {cfg['iconPath']} is {w}x{h} (expected square 1024x1024).")
        elif w < 1024:
            print(f"WARNING: {cfg['iconPath']} is {w}x{h} (recommended >= 1024x1024).")

    return cfg


def extract_flavor_application_id(gradle_text: str, flavor: str) -> Optional[str]:
    pattern = re.compile(
        rf"(\b{re.escape(flavor)}\s*\{{[^{{}}]*?applicationId\s+\")([^\"]+)(\")",
        re.DOTALL,
    )
    match = pattern.search(gradle_text)
    return match.group(2) if match else None


def patch_build_gradle(text: str, cfg: Dict) -> str:
    prod_id = cfg["androidPackageId"]
    dev_id = cfg["androidDevPackageId"]
    prod_name = cfg["appName"].replace('"', '\\"')
    dev_name = cfg["devAppName"].replace('"', '\\"')
    locked = bool(cfg.get("lockPackageId", False))

    current_prod_id = extract_flavor_application_id(text, "prod")
    if locked and current_prod_id and current_prod_id != prod_id:
        raise SystemExit(
            f"ERROR: lockPackageId is true! Refusing to change prod applicationId "
            f"from '{current_prod_id}' to '{prod_id}'. Changing package ID breaks "
            "over-the-top installs and Firebase Auth."
        )

    def update_flavor(src: str, flavor: str, new_id: str, new_name: str) -> str:
        pat = re.compile(rf"(\b{re.escape(flavor)}\s*\{{)([^{{}}]*?)(\}})", re.DOTALL)

        def repl(m: re.Match[str]) -> str:
            head, body, tail = m.group(1), m.group(2), m.group(3)
            if not locked:
                body, n_id = re.subn(
                    r'(applicationId\s+")[^"]+(")',
                    rf"\g<1>{new_id}\g<2>",
                    body,
                    count=1,
                )
                if n_id != 1:
                    raise SystemExit(f"ERROR: Could not find applicationId in productFlavors.{flavor}")
            body, n_name = re.subn(
                r'(resValue\s+"string",\s*"app_name",\s*")[^"]+(")',
                rf"\g<1>{new_name}\g<2>",
                body,
                count=1,
            )
            if n_name != 1:
                raise SystemExit(f"ERROR: Could not find app_name resValue in productFlavors.{flavor}")
            return head + body + tail

        updated, count = pat.subn(repl, src, count=1)
        if count != 1:
            raise SystemExit(f"ERROR: Could not find productFlavors.{flavor} block in {BUILD_GRADLE}")
        return updated

    text = update_flavor(text, "prod", prod_id, prod_name)
    text = update_flavor(text, "dev", dev_id, dev_name)
    return text


def patch_flavors_dart(text: str, cfg: Dict) -> str:
    prod_name = cfg["appName"].replace("'", "\\'")
    dev_name = cfg["devAppName"].replace("'", "\\'")
    text, n1 = re.subn(
        r"(case Environment\.prod:\s*return ')([^']*)(';)",
        rf"\g<1>{prod_name}\g<3>",
        text,
        count=1,
    )
    text, n2 = re.subn(
        r"(case Environment\.dev:\s*return ')([^']*)(';)",
        rf"\g<1>{dev_name}\g<3>",
        text,
        count=1,
    )
    if n1 != 1 or n2 != 1:
        raise SystemExit(f"ERROR: Could not update F.title in {FLAVORS_DART}")
    return text


def patch_omi_tokens(text: str, colors: Dict) -> str:
    def update_palette(src: str, palette_name: str, field_map: Dict[str, str]) -> str:
        pat = re.compile(
            rf"(static const {re.escape(palette_name)} = OmiPalette\()(.*?)(\n\s*\);)",
            re.DOTALL,
        )

        def repl(m: re.Match[str]) -> str:
            head, body, tail = m.group(1), m.group(2), m.group(3)
            for field, hex_val in field_map.items():
                if not hex_val:
                    continue
                dart_col = hex_to_dart(hex_val)
                body, n = re.subn(
                    rf"(\b{re.escape(field)}:\s*)Color\(0x[0-9A-Fa-f]{{8}}\)",
                    rf"\g<1>{dart_col}",
                    body,
                    count=1,
                )
                if n != 1:
                    raise SystemExit(f"ERROR: Could not update OmiPalette.{palette_name}.{field}")
            return head + body + tail

        updated, count = pat.subn(repl, src, count=1)
        if count != 1:
            raise SystemExit(f"ERROR: Could not find OmiPalette.{palette_name} in {TOKENS_DART}")
        return updated

    dark_fields = {
        "surface0": colors.get("surface0DarkHex"),
        "accent": colors.get("accentDarkHex"),
        "onAccent": colors.get("onAccentDarkHex"),
        "live": colors.get("accentDarkHex"),
    }
    light_fields = {
        "surface0": colors.get("surface0LightHex"),
        "accent": colors.get("accentLightHex"),
        "onAccent": colors.get("onAccentLightHex"),
        "live": colors.get("accentLightHex"),
    }
    text = update_palette(text, "dark", dark_fields)
    text = update_palette(text, "light", light_fields)
    return text


def patch_install_xml(text: str, app_name: str) -> str:
    safe_name = app_name.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    updated = re.sub(
        r'(<string name="incomplete_install">)(.*?)(</string>)',
        lambda m: (
            m.group(1)
            + f"Part of {safe_name} is missing. Reinstall {safe_name} from the latest release. "
            "Uninstalling may erase recordings saved on this phone."
            + m.group(3)
        ),
        text,
        count=1,
        flags=re.DOTALL,
    )
    return updated


def patch_splash_bg(text: str, hex_color: Optional[str]) -> str:
    if not hex_color:
        return text
    return re.sub(
        r'(<item name="android:windowSplashScreenBackground">)(#[0-9A-Fa-f]{6,8})(</item>)',
        rf"\g<1>{hex_color.upper()}\g<3>",
        text,
        count=1,
    )


def strip_omi_deep_links(text: str) -> Tuple[str, int]:
    removed = 0
    pattern = re.compile(r"[ \t]*<intent-filter\b[^>]*>.*?</intent-filter>\r?\n?", re.DOTALL)

    def repl(m: re.Match[str]) -> str:
        nonlocal removed
        block = m.group(0)
        if 'android:host="h.omi.me"' in block or 'android:host="try.omi.me"' in block:
            removed += 1
            return ""
        return block

    updated = pattern.sub(repl, text)
    return updated, removed


def patch_pubspec_launcher_icons(text: str, colors: Dict) -> str:
    bg_hex = (colors.get("iconBackgroundHex") or "#FFFFFF").upper()
    block = (
        "flutter_launcher_icons:\n"
        "  android: true\n"
        "  ios: true\n"
        "  remove_alpha_ios: true\n"
        "  web:\n"
        "    generate: true\n"
        '  image_path: "assets/images/app_launcher_icon.png"\n'
        f'  adaptive_icon_background: "{bg_hex}"\n'
        '  adaptive_icon_foreground: "assets/images/app_launcher_icon.png"\n'
    )
    updated, count = re.subn(
        r"^flutter_launcher_icons:\r?\n(?:[ \t]+.*\r?\n)*",
        block,
        text,
        count=1,
        flags=re.MULTILINE,
    )
    if count != 1:
        raise SystemExit(f"ERROR: Could not locate flutter_launcher_icons block in {PUBSPEC_YAML}")
    return updated


def knock_out_uniform_bg(img: "Image.Image") -> "Image.Image":
    """Convert opaque solid near-white corner background into clean alpha."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    pixels = rgba.load()
    corners = [pixels[0, 0], pixels[w - 1, 0], pixels[0, h - 1], pixels[w - 1, h - 1]]
    if any(c[3] < 245 for c in corners):
        return rgba  # Already transparent
    avg_r = sum(c[0] for c in corners) / 4
    avg_g = sum(c[1] for c in corners) / 4
    avg_b = sum(c[2] for c in corners) / 4
    # Only auto-knock-out near-white uniform backgrounds
    if min(avg_r, avg_g, avg_b) < 235:
        return rgba
    for y in range(h):
        for x in range(w):
            r, g, b, a = pixels[x, y]
            dist = max(abs(r - avg_r), abs(g - avg_g), abs(b - avg_b))
            if dist <= 18:
                pixels[x, y] = (r, g, b, 0)
            elif dist <= 52:
                alpha = int(round((dist - 18) / (52 - 18) * a))
                pixels[x, y] = (r, g, b, alpha)
    return rgba


def make_dark_mode_logo(rgba: "Image.Image") -> "Image.Image":
    """Turn low-saturation dark ink into crisp white while preserving saturated brand hues."""
    out = rgba.copy()
    pixels = out.load()
    for y in range(out.height):
        for x in range(out.width):
            r, g, b, a = pixels[x, y]
            if a == 0:
                continue
            chroma = max(r, g, b) - min(r, g, b)
            # Keep orange (#EB8923, chroma=200) and other brand hues untouched;
            # brighten dark neutral text/dot (e.g., #010101-#777777, chroma<45).
            if chroma < 45 and max(r, g, b) < 120:
                v = min(255, (255 - max(r, g, b)) + 120)
                pixels[x, y] = (v, v, v, a)
    return out


def fit_on_canvas(img: "Image.Image", canvas_w: int, canvas_h: int, fill_ratio: float = 0.88) -> "Image.Image":
    max_w = max(1, int(round(canvas_w * fill_ratio)))
    max_h = max(1, int(round(canvas_h * fill_ratio)))
    scale = min(max_w / img.width, max_h / img.height)
    new_w = max(1, int(round(img.width * scale)))
    new_h = max(1, int(round(img.height * scale)))
    resized = img.resize((new_w, new_h), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    ox = (canvas_w - new_w) // 2
    oy = (canvas_h - new_h) // 2
    canvas.paste(resized, (ox, oy), resized)
    return canvas


def make_monochrome_mask(img: "Image.Image", canvas_size: int) -> "Image.Image":
    """Generate a solid-white silhouette masked by artwork alpha for Android 13 themed icons."""
    rgba = fit_on_canvas(img, canvas_size, canvas_size, fill_ratio=0.90)
    alpha = rgba.split()[3]
    mono = Image.new("RGBA", (canvas_size, canvas_size), (255, 255, 255, 0))
    mono.putalpha(alpha)
    return mono


def write_text_if_changed(path: Path, content: str, dry_run: bool, changed: List[str]) -> None:
    if not path.exists():
        print(f"SKIP (missing): {path.relative_to(ROOT)}")
        return
    old = path.read_text(encoding="utf-8")
    if old == content:
        return
    changed.append(str(path.relative_to(ROOT)))
    if not dry_run:
        path.write_text(content, encoding="utf-8")


def sync_adaptive_and_flavor_icons(
    cfg: Dict, dry_run: bool, changed: List[str], require_pillow: bool = False
) -> None:
    icon_src = ROOT / cfg["iconPath"]
    bg_rgb = hex_to_rgb(cfg.get("colors", {}).get("iconBackgroundHex", "#FFFFFF"))

    # Copy flutter_launcher_icons output from src/main/res/mipmap-* to src/prod & src/dev
    for density in MIPMAP_DENSITIES:
        src_launcher = RES_MAIN / density / "ic_launcher.png"
        if not src_launcher.exists():
            continue
        for flavor_res in (RES_PROD, RES_DEV):
            dst = flavor_res / density / "ic_launcher.png"
            if dst.parent.exists():
                changed.append(str(dst.relative_to(ROOT)))
                if not dry_run:
                    shutil.copy2(src_launcher, dst)

    # flutter_launcher_icons overwrites mipmap-anydpi-v26/ic_launcher.xml and drops <monochrome>.
    adaptive_xml = RES_MAIN / "mipmap-anydpi-v26" / "ic_launcher.xml"
    if adaptive_xml.parent.exists():
        if not adaptive_xml.exists():
            changed.append(str(adaptive_xml.relative_to(ROOT)))
            if not dry_run:
                adaptive_xml.write_text(ADAPTIVE_ICON_XML, encoding="utf-8")
        else:
            write_text_if_changed(adaptive_xml, ADAPTIVE_ICON_XML, dry_run, changed)

    if Image is None:
        if require_pillow:
            raise SystemExit("ERROR: Pillow is required (--require-pillow). Install with: pip install pillow")
        print("NOTE: Pillow not installed; skipping adaptive foreground/background/monochrome PNG regeneration.")
        return

    raw_icon = Image.open(icon_src)
    fg_art = knock_out_uniform_bg(raw_icon)
    for density in MIPMAP_DENSITIES:
        d_dir = RES_MAIN / density
        if not d_dir.exists():
            continue
        ref = d_dir / "ic_launcher_foreground.png"
        size = read_png_size(ref)[0] if ref.exists() and read_png_size(ref) else 108
        if ref.exists():
            changed.append(str(ref.relative_to(ROOT)))
            if not dry_run:
                # brand/icon.png already pads artwork inside 66% safe zone
                fit_on_canvas(fg_art, size, size, fill_ratio=1.0).save(ref, format="PNG")
        bg_path = d_dir / "ic_launcher_background.png"
        if bg_path.exists():
            changed.append(str(bg_path.relative_to(ROOT)))
            if not dry_run:
                Image.new("RGBA", (size, size), (*bg_rgb, 255)).save(bg_path, format="PNG")
        mono_path = d_dir / "ic_launcher_monochrome.png"
        if mono_path.exists():
            changed.append(str(mono_path.relative_to(ROOT)))
            if not dry_run:
                make_monochrome_mask(fg_art, size).save(mono_path, format="PNG")

    # Refresh any drawable-*/ic_launcher_foreground.png created by flutter_launcher_icons
    for fg_drawable in sorted(RES_MAIN.glob("drawable-*/ic_launcher_foreground.png")):
        sz = read_png_size(fg_drawable)
        if not sz:
            continue
        changed.append(str(fg_drawable.relative_to(ROOT)))
        if not dry_run:
            fit_on_canvas(fg_art, sz[0], sz[1], fill_ratio=1.0).save(fg_drawable, format="PNG")


def apply_brand_assets(cfg: Dict, dry_run: bool, require_pillow: bool, changed: List[str]) -> None:
    icon_src = ROOT / cfg["iconPath"]
    logo_src = ROOT / cfg["logoInAppPath"]

    launcher_dst = ASSETS_IMAGES / "app_launcher_icon.png"
    changed.append(str(launcher_dst.relative_to(ROOT)))
    if not dry_run:
        shutil.copy2(icon_src, launcher_dst)

    if Image is None:
        if require_pillow:
            raise SystemExit("ERROR: Pillow is required (--require-pillow). Install with: pip install pillow")
        print("NOTE: Pillow not installed; copying raw logo_in_app.png without background knockout/resizing.")
        for name in ("herologo.png", "logo_transparent.png", "splash_icon.png"):
            dst = ASSETS_IMAGES / name
            changed.append(str(dst.relative_to(ROOT)))
            if not dry_run:
                shutil.copy2(logo_src, dst)
        return

    raw_logo = Image.open(logo_src)
    clean_logo = knock_out_uniform_bg(raw_logo)
    dark_logo = make_dark_mode_logo(clean_logo)

    # In-app logos default to dark_logo (white text + intact brand hues) so dark-mode
    # surfaces remain legible; tinted usages read alpha only and stay identical.
    targets = [
        (ASSETS_IMAGES / "herologo.png", 260, 260, 0.90),
        (ASSETS_IMAGES / "logo_transparent.png", 500, 500, 0.90),
        (ASSETS_IMAGES / "splash_icon.png", 500, 500, 0.85),
    ]
    for dst, w, h, ratio in targets:
        changed.append(str(dst.relative_to(ROOT)))
        if not dry_run:
            fit_on_canvas(dark_logo, w, h, fill_ratio=ratio).save(dst, format="PNG")

    # Update Android 12 & legacy splash drawables matching exact existing dimensions.
    # Night drawables receive dark_logo; light drawables retain clean_logo.
    seen_splash = set()
    for pattern in ("drawable-*/splash_icon.png", "drawable-night-*/splash_icon.png",
                    "drawable-*/android12splash.png", "drawable-night-*/android12splash.png"):
        for splash_dst in sorted(RES_MAIN.glob(pattern)):
            if splash_dst in seen_splash:
                continue
            seen_splash.add(splash_dst)
            sz = read_png_size(splash_dst)
            if not sz:
                continue
            ratio = 0.62 if "android12splash" in splash_dst.name else 0.82
            src_img = dark_logo if "drawable-night-" in splash_dst.parent.name else clean_logo
            changed.append(str(splash_dst.relative_to(ROOT)))
            if not dry_run:
                fit_on_canvas(src_img, sz[0], sz[1], fill_ratio=ratio).save(splash_dst, format="PNG")


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply brand config to the Android Flutter app.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="Path to brand.config.json")
    parser.add_argument("--dry-run", action="store_true", help="Validate and print changes without writing files")
    parser.add_argument("--check", action="store_true", help="Validate brand.config.json and assets only")
    parser.add_argument("--sync-icons-only", action="store_true",
                        help="Run after flutter_launcher_icons to sync adaptive and flavor mipmaps")
    parser.add_argument("--require-pillow", action="store_true",
                        help="Fail if Pillow is not installed (recommended in CI)")
    args = parser.parse_args()

    cfg = load_and_validate_config(args.config)
    colors = cfg.get("colors", {})
    changed: List[str] = []

    if args.check:
        gradle_text = BUILD_GRADLE.read_text(encoding="utf-8")
        current_prod_id = extract_flavor_application_id(gradle_text, "prod")
        if cfg.get("lockPackageId") and current_prod_id and current_prod_id != cfg["androidPackageId"]:
            raise SystemExit(
                f"ERROR: lockPackageId is true and androidPackageId ({cfg['androidPackageId']}) "
                f"differs from build.gradle ({current_prod_id})."
            )
        print(f"OK: {cfg['appName']} ({cfg['androidPackageId']}), lockPackageId={cfg.get('lockPackageId', False)}")
        return 0

    if args.sync_icons_only:
        sync_adaptive_and_flavor_icons(cfg, args.dry_run, changed, require_pillow=args.require_pillow)
        mode = "DRY-RUN" if args.dry_run else "SYNCED"
        print(f"{mode}: {len(changed)} icon asset(s).")
        return 0

    write_text_if_changed(BUILD_GRADLE, patch_build_gradle(BUILD_GRADLE.read_text(encoding="utf-8"), cfg), args.dry_run, changed)
    write_text_if_changed(FLAVORS_DART, patch_flavors_dart(FLAVORS_DART.read_text(encoding="utf-8"), cfg), args.dry_run, changed)
    write_text_if_changed(TOKENS_DART, patch_omi_tokens(TOKENS_DART.read_text(encoding="utf-8"), colors), args.dry_run, changed)
    if INSTALL_XML.exists():
        write_text_if_changed(INSTALL_XML, patch_install_xml(INSTALL_XML.read_text(encoding="utf-8"), cfg["appName"]), args.dry_run, changed)
    if STYLES_V31.exists():
        write_text_if_changed(STYLES_V31, patch_splash_bg(STYLES_V31.read_text(encoding="utf-8"), colors.get("splashBackgroundLightHex")), args.dry_run, changed)
    if STYLES_NIGHT_V31.exists():
        write_text_if_changed(STYLES_NIGHT_V31, patch_splash_bg(STYLES_NIGHT_V31.read_text(encoding="utf-8"), colors.get("splashBackgroundDarkHex")), args.dry_run, changed)
    if cfg.get("stripOmiDeepLinks", True) and MAIN_MANIFEST.exists():
        manifest_text, removed = strip_omi_deep_links(MAIN_MANIFEST.read_text(encoding="utf-8"))
        if removed:
            print(f"Stripped {removed} omi.me intent-filter block(s) from AndroidManifest.xml")
        write_text_if_changed(MAIN_MANIFEST, manifest_text, args.dry_run, changed)
    write_text_if_changed(PUBSPEC_YAML, patch_pubspec_launcher_icons(PUBSPEC_YAML.read_text(encoding="utf-8"), colors), args.dry_run, changed)

    apply_brand_assets(cfg, args.dry_run, args.require_pillow, changed)

    mode = "DRY-RUN" if args.dry_run else "APPLIED"
    print(f"{mode}: brand '{cfg['appName']}' ({cfg['androidPackageId']}), updated {len(changed)} file(s):")
    for item in changed[:40]:
        print(f"  - {item}")
    if len(changed) > 40:
        print(f"  ... and {len(changed) - 40} more")
    return 0


if __name__ == "__main__":
    sys.exit(main())
