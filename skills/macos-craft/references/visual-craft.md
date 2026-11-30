# Visual Craft, Two-Tone Dithered Mac Studio Theme & Motion

Make every native macOS app feel like it came from the same design studio as `frontend-craft` — pairing **untouched native Mac outer chrome** (real Tahoe Liquid Glass sidebar & unified titlebar, native traffic lights, SF Pro controls) with your signature **Two-Tone Dithered Mac Studio** inner aesthetic (100% solid opaque Ash/Paper tonal steps with zero border clutter, Bone/Ink edge-dithered primary buttons that never clash with macOS's system accent, subtle bottom-corner Bayer blobs, clean solid meters, and spring physics).

## 1. Chrome vs. Content Boundary (Never Fight macOS Chrome)

- **Untouched Native Sidebar & Toolbar:** Let `NavigationSplitView` + `.listStyle(.sidebar)` + `.windowToolbarStyle(.unified)` render real macOS vibrancy / Tahoe Liquid Glass. **Never** paint a custom solid slab background over the sidebar, **never** draw a harsh manual `1px` divider beside it, and keep unselected sidebar icons muted secondary (`.foregroundStyle(.secondary)` — never bright accent-colored icons on every unselected row).
- **Zero Duplicated Titles:** Never repeat the view title in the sidebar, the toolbar, *and* a giant hero heading on the canvas. If a view has a Funnel Display canvas header, hide or quiet the toolbar title (`.navigationTitle("")` or compact subtitle); otherwise let the native toolbar carry the title cleanly.
- **No Fake Web Footer Bars:** Put primary window actions (`Run`, `Export`, `Save`) in the native `.toolbar` (`ToolbarItem(placement: .primaryAction)`) or cleanly inline inside the canvas — never build a dark web-style sticky footer strip that cuts across the bottom-corner Bayer blobs.
- **100% Solid Opaque Inner Surfaces:** Keep the main detail canvas and elevated sections **100% solid and opaque** — never stack glass-on-glass and never let background Bayer dots bleed through readable content. Always provide solid fallbacks on macOS 14–15 and when `@Environment(\.accessibilityReduceTransparency)` is true.

## 2. Signature Two-Tone Matte Palettes & Unified Accent Rule

Define 4–6 semantic `Color` tokens (Light + Dark) with verified contrast (`>= 4.5:1` body, `>= 3:1` large/bold text & controls):
- **Ash (Dark default):** Ground `#101214`, Elevated Surface `#171A1E`, Inset Surface `#20242A`, Ink `#ECE7DC`, Muted Ink `#9A9892`.
- **Paper (Light default):** Ground `#F2EDE4`, Elevated Surface `#FAF7F0`, Inset Surface `#EBE5D9`, Ink `#16181A`, Muted Ink `#646669`.
- **Bone/Ink Primary Buttons (Zero Accent Clashes):** Primary CTA buttons use **Bone (`#ECE7DC`) with dark ink text (`#101214`)** in Dark Mode and **Ink (`#16181A`) with paper text (`#FAF7F0`)** in Light Mode — never a bright hardcoded orange/purple button that fights the user's green/blue macOS sidebar pill and checkboxes.
- **One Unified Accent:** Let macOS's `Color.accentColor` (or a single root `.tint(...)` applied consistently across the entire window) handle active selection pills and native toggles. Never mix two or three competing accent hues in the same window.

## 3. Pure Tonal Surfaces — Zero Web Clichés on Mac

- **Tonal steps over `1px` borders:** Separate sections with generous `8pt` grid spacing and solid tonal steps (`Ground` → `Elevated Surface` → `Inset Surface`) with soft radii (`12–14pt`). **Never wrap every card in a `1px` stroke border.** Use whisper-quiet dividers (`opacity 0.08`) only between repeated list/table rows.
- **No dashed-border web dropzones:** Build file dropzones as a clean solid elevated tonal surface (`#171A1E` / `#FAF7F0`) with calm centered SF Symbol + concise copy + Bone/Ink CTA button, lighting up softly on `.onDrop(isTargeted:)` (subtle tonal lift + accent hairline only while dragging over) — never a `StrokeStyle(dash:)` web rectangle.
- **Sentence-case section headings:** Use calm, native Sentence-case headings (`Canonical database`, `Matching tiers`) in SF Pro medium/semibold — **never** uppercase tracked-out monospace web eyebrows (`LISTENBRAINZ / MUSICBRAINZ CANONICAL DB`).

## 4. Tight Typography Discipline (No 4-Font Soup)

Your repo's `./install.sh` installs the curated SIL OFL font stack into `~/Library/Fonts` (bundle used fonts in `Contents/Resources/Fonts` + `ATSApplicationFontsPath` when shipping):
- **SF Pro (default workhorse):** All menus, toolbar items, controls, checkboxes, form labels, and Sentence-case section headings stay **SF Pro** so the app feels unmistakably Mac.
- **Funnel Display (main view title only):** Tight negative tracking (`-0.07 * fontSize`, range `-0.08` to `-0.06`) for the primary screen title or empty-state hero.
- **Geist Mono (`.monospacedDigit()`):** Quiet technical monospace for file paths, live counters, timestamps, keyboard shortcuts, and telemetry.
- **Redaction (strictly opt-in & diegetic):** Never drop `Redaction` onto a utility status badge (`STANDBY`) just for decoration. Use `Redaction` (grades `0–50` only) **exclusively** when its degradation grade dynamically shifts in both directions in response to real underlying state (integrity, sync health, focus, progress).

## 5. Native Ordered-Bayer Dithering (SwiftUI `Canvas` / Metal)

Build dithering natively via SwiftUI `Canvas` or a Metal `.colorEffect` (`ShaderLibrary`) — never `WKWebView`:
- **Ambient Corner Bayer Blobs (outer canvas corners only):**
  - Compact, gently drifting 3-lobe Gaussian metaball blobs tucked into the bottom outer corners of the detail canvas, strictly behind 100% solid opaque content surfaces with no footer bar slicing across them.
  - `2pt` cells, low-contrast ink blend (`~0.14–0.15`), non-zero 4×4 Bayer threshold offset (`+ 0.03125` so `BAYER4[0][0] == 0` never lights up a rectangle), and field cutoff floor (`max(0, field - 0.18)`) inside a generous frame so the blob decays to literal `0` with zero square/circular clipping.
  - Throttle drift via `TimelineView(.periodic(from: .now, by: 1.0 / 15.0))` and freeze completely on `@Environment(\.accessibilityReduceMotion)`.
- **Primary CTA Button (`DitheredPrimaryButtonStyle`):**
  - Compact Mac height (`26–30pt`), solid **Bone/Ink** fill, razor-sharp label (`opacity(1)` always), native focus ring, and subtle bottom-edge halftone dot fade (lower ~35% edge in ground color) that brightens cleanly on hover without coating the text.
- **Meters, Progress Bars, & Gauges (NO bar dithers):**
  - Crisp `6pt` rounded solid semantic bars, `.monospacedDigit()` readouts, monochrome template brand marks, longer-window ceiling above shorter windows, and muted dependent bars when the parent ceiling hits `0%`.

## 6. Iconography & Spring-Physics Motion

- **SF Symbols first, `draw-icons` for custom brand glyphs:** Use **SF Symbols** matched to adjacent text weight/scale for standard Mac chrome (monochrome/secondary on unselected sidebar items). Use **`draw-icons`** for custom product glyphs and layered macOS app icons. Never use emoji as UI icons.
- **Springs over rigid easing:** Use `.spring(duration: 0.25, bounce: 0.15)` or `.snappy` / `.smooth` (`<= 250ms` taps, `250–400ms` reveals, `.contentTransition(.numericText())`, `.symbolEffect`). Swap spatial springs for subtle opacity crossfades under `accessibilityReduceMotion`.

## 7. Anti-Slop & Five-Dimension Craft Gate (`>= 7/10` Each)

Reject competing accent colors, `1px` borders around every card, dashed web dropzones, uppercase monospace eyebrows, fake web footer bars, duplicated titles, purple-blue gradients, rainbow badges, and emoji icons. Before finishing any screen, **remove one unnecessary accessory** and verify all 5 dimensions hit `>= 7/10`:
1. **Studio Cohesion:** Ash/Paper solid tonal surfaces, Bone/Ink edge-dithered primary buttons, and clean bottom-corner Bayer blobs match `frontend-craft` without fighting macOS.
2. **Native Chrome Harmony:** Sidebar vibrancy/Liquid Glass, unified toolbar, and single unified accent feel 100% Mac.
3. **Visual Hierarchy:** Primary content leads; calm Sentence-case headings and generous spacing replace borders and eyebrows.
4. **Detail Execution:** Alignment, optical margins, icon weights, contrast ratios, and hover/focus rings are exact.
5. **Native Mac Behaviour:** Menus, shortcuts, whole-window drag-and-drop, resizing, and accessibility work seamlessly.
