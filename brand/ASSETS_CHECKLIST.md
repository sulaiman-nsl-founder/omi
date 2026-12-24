# Brand Assets Checklist

Keep every rebrand change inside `brand/` so `scripts/apply_brand.py` and `.github/workflows/build-android.yml` remain a single-source-of-truth pipeline.

## Required Files

- [x] `brand/brand.config.json` — App display name (`br2` / `br2 Dev`), unlocked placeholder package IDs (`com.example.br2`), deep-link stripping flag, monochrome UI tokens (`#FFFFFF`/`#000000`), and `#EB8923` reserved for launcher icon & splash accents.
- [x] `brand/icon.png` — **1024×1024 PNG** square launcher icon. Artwork is centered inside the inner **66% safe zone** (675×425 px inside 1024×1024) on a solid `#FFFFFF` background so Android adaptive masks (circle, squircle, rounded square) never clip the crescent or text.
- [x] `brand/logo_in_app.png` — In-app logo copied directly from `E:\note-taker-tools\asset\br2.png` (500×315 RGB PNG, white `#FEFEFE` background). `scripts/apply_brand.py` automatically generates a white-text dark-mode variant (preserving `#EB8923` orange) for `herologo.png`, `logo_transparent.png`, `splash_icon.png`, and `drawable-night-*` splash assets.

## Recommended Upgrades Before Public Release

- [ ] **Higher-resolution square mark for `brand/icon.png`** — Current source `br2.png` is 500×315 wide wordmark ("Cavin INFOTECH"). At small home-screen sizes, a wide wordmark looks tiny; consider replacing `brand/icon.png` with a square symbol/monogram mark at ≥1024×1024 centered inside the inner 66% safe zone.
- [ ] **Transparent PNG for `brand/logo_in_app.png`** — `stripe_connect_setup.dart`, `apple_health_detail_page.dart`, and `upgrade_alert.dart` tint `herologo.png` / `splash_icon.png` via Flutter's `color:` property. `scripts/apply_brand.py` automatically knocks out uniform near-white backgrounds when Pillow is installed (as in CI), but supplying a clean transparent-background PNG gives the sharpest anti-aliased edges.
- [ ] **Update `androidPackageId` & lock it** — Replace placeholder `com.example.br2` with your final reverse-domain package ID, create your Firebase project + Android app + keystore, and flip `"lockPackageId": true` permanently.
