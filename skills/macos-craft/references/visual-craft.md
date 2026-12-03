# Visual Craft, Two-Tone Dithered Mac Studio Theme & Motion

Make every native macOS app feel like it came from the same design studio as `frontend-craft` — pairing **macOS 27 Golden Gate edge-to-edge architecture** (Linear / Screen Studio style: full-bleed center workspace sheet, ONE unified native `.inspector`, edge-to-edge sidebar, uniform toolbar) with your signature **Two-Tone Dithered Mac Studio** aesthetic (100% solid opaque Ash/Paper tonal planes, Bone/Ink edge-dithered primary buttons, your bundled SIL OFL font stack, corner-anchored Bayer dithertones, clean solid meters, and SwiftUI 6 spring physics).

## 1. Layout Architecture (macOS 27 Golden Gate — Zero Web Card Stacks)

- **Never stack centered SaaS cards:** Do NOT stack 3–4 floating rounded rectangles down a centered `maxWidth` `ScrollView`. That reads as a vibe-coded web dashboard, not a Mac app.
- **Full-Bleed Center Sheet + ONE Single Unified Native `.inspector`:**
  - **Left:** Native macOS 27 edge-to-edge `NavigationSplitView` sidebar (`.listStyle(.sidebar)`), uniform toolbar (`.windowToolbarStyle(.unified)`), and muted secondary icons on unselected rows.
  - **Center stage:** One uninterrupted, full-bleed Paper (`#FAF7F0`) or Ash (`#101214`) sheet separated into logical sections by **crisp `1px` horizontal hairlines** (`ink.opacity(0.09)`), with primary actions pinned cleanly in the top-right header or native `.toolbar`.
  - **Right (ONE Inspector max):** Put configuration, toggles, database/settings controls, and selected-item metadata inside SwiftUI's single native `.inspector(isPresented:)` on the recessed tonal ground (`#F2EDE4` / `#16191D`). **Never render a custom right-hand panel beside a native `.inspector`** (avoiding 4-column sidebar pileups).
- **Zero Duplicated Titles & Zero Web Clichés:** Never repeat a view title in sidebar + toolbar + canvas hero. Never use dashed-border web dropzones (use a full-stage drop target that subtly highlights on drag hover), `1px` borders around every card, uppercase tracked web eyebrows, or fake dark web footer bars slicing across bottom-corner Bayer blobs.
- **Restrained Liquid Glass & Solid Fallbacks:** Let macOS 26/27 Liquid Glass live on native outer chrome/toolbars/popovers while keeping center sheets and inspector planes 100% solid opaque, with full fallbacks for macOS 14–15 and `@Environment(\.accessibilityReduceTransparency)`.

## 2. Signature Two-Tone Matte Palettes & Unified Accent Rule

Define semantic `Color` tokens (Light + Dark) with verified contrast (`>= 4.5:1` body, `>= 3:1` large/bold text & controls):
- **Paper (Light default):** Center Sheet `#FAF7F0`, Inspector/Recessed Ground `#F2EDE4`, Elevated Fill `#FDFBF7`, Inset Well `#E8E2D5`, Ink `#16181A`, Muted Ink `#646669`.
- **Ash (Dark default):** Center Sheet `#101214`, Inspector/Recessed Ground `#16191D`, Elevated Fill `#1C2026`, Inset Well `#232830`, Ink `#ECE7DC`, Muted Ink `#9A9892`.
- **Bone/Ink Primary Buttons (Zero Accent Clashes):** Primary CTA buttons use **Bone (`#ECE7DC`) with Ash ink (`#101214`)** in Dark Mode and **Ink (`#16181A`) with Paper (`#FAF7F0`)** in Light Mode — never a bright hardcoded orange/purple button fighting macOS's system accent.
- **One Unified Accent:** Let macOS's `Color.accentColor` (or a single root `.tint(...)`) handle active selection and native toggles. When elevated card surfaces are genuinely needed (e.g., modal/overview tiles), ground them with a hue-matched warm umber contact shadow (`#30261A`, `y: 1`, `radius: 2`) + close ambient settle + `1pt` top specular rim rather than pure black shadows.

## 3. Bundled Typography System (Same Rules as `frontend-craft`)

Use your curated SIL OFL font stack bundled in `fonts/` (auto-installed into `~/Library/Fonts` by `./install.sh`; embed used fonts in `Contents/Resources/Fonts` + `ATSApplicationFontsPath` when shipping) instead of falling back to default system fonts:
- **Primary Display & Section Titles:** **Funnel Display** (`-0.07 * fontSize` tracking on main view titles, `-0.04` to `-0.06` on section titles).
- **Body Copy, Labels, Subtitles, & Controls:** **Inter** (`Regular`, `Medium`, `SemiBold`) — or **Buenard** when a readable serif body face is required. Keep standard macOS menu bar items native.
- **Numbers, Paths, Shortcuts, & Telemetry:** **Geist Mono** with `.monospacedDigit()` (`tabular-nums`) for live metrics, file paths, durations, and code; **Departure Mono** at crisp `11pt` increments for quiet status tags; **Geist Pixel** for micro-accents.
- **Redaction (strictly opt-in & diegetic):** Grades `0–50` only, exclusively when its degradation grade shifts dynamically in *both* directions in response to real underlying state — never as a static decorative badge (`STANDBY`).

## 4. Native Ordered-Bayer Dithering (Corner-Anchored `Canvas` / Metal)

Build dithering natively via SwiftUI `Canvas` or GPU Metal `.colorEffect` (`ShaderLibrary` / Inferno-style `.metal` files) — never `WKWebView`:
- **Ambient Corner Bayer Blobs (anchored directly ON the literal corner vertex):**
  - Place the primary Gaussian lobe **directly on the outer corner vertex `(0.99w, 0.99h)`** (tiny gentle drift `±0.02`) with two secondary lobes feathering along the bottom edge `(0.72w, 0.99h)` and side edge `(0.99w, 0.70h)` — **never pulled inward to `(0.78w, 0.80h)`**, which leaves an awkward pale gap in the corner.
  - `2pt` cells, low-contrast ink blend (`~0.14–0.15`), non-zero 4×4 Bayer threshold offset (`+ 0.03125`), and field cutoff floor (`max(0, field - 0.18)`) so the blob decays to literal `0` with zero square/circular clipping.
  - Throttle drift at 15fps (`TimelineView`) and freeze completely under `@Environment(\.accessibilityReduceMotion)`.
- **Primary CTA Button (`DitheredPrimaryButtonStyle`):**
  - Compact Mac height (`28pt`), solid **Bone/Ink** fill, razor-sharp **Inter SemiBold** label (`opacity(1)`), native focus ring, and subtle bottom-edge 35% Bayer halftone fade in ground color that brightens cleanly on hover.
- **Meters, Progress Bars, & Gauges (NO bar dithers):**
  - Crisp `6pt` rounded solid semantic bars, `.monospacedDigit()` readouts, longer-window ceiling above shorter windows, and muted dependent bars when the parent ceiling hits `0%`.

## 5. Iconography & SwiftUI 6 Motion

- **SF Symbols + `draw-icons`:** Use **SF Symbols** (muted `.secondary` on unselected sidebar rows) for standard Mac chrome, and **`draw-icons`** for custom product glyphs and layered macOS app icons. Never use emoji as UI icons.
- **Native SwiftUI 6 Motion First:**
  - `.contentTransition(.numericText())` + `.snappy(duration: 0.30)` on live counters, progress bytes, and percentages so toggling options in the inspector visibly rolls numbers on the center sheet.
  - **Zero layout jitter:** Reserve stable frames for `AsyncImage`, dynamic status pills, and loading placeholders, and always apply `.monospacedDigit()` to live counters/timers so adjacent buttons and labels never shift horizontally or jump mid-click.
  - `.symbolEffect(.bounce)` on drag-over / completion and `.symbolEffect(.pulse)` on active runs.
  - `KeyframeAnimator` for tactile error micro-shakes (`-6 → 6 → -3 → 3 → 0`) and `.spring(duration: 0.22, bounce: 0.15)` on press/reveal transitions.
  - Optional SPM escape hatches: **[EmergeTools/Pow](https://github.com/EmergeTools/Pow)** for playful Change Effects / transitions, **[twostraws/Inferno](https://github.com/twostraws/Inferno)**-style Metal shaders for 120Hz GPU dithering/grain, and **Rive/Lottie** only for custom illustrated assets.
  - Always respect `@Environment(\.accessibilityReduceMotion)` (swap spatial motion for clean opacity crossfades or instant updates).

## 6. Anti-Slop & Five-Dimension Craft Gate (`>= 7/10` Each)

Reject floating SaaS card stacks, duplicate right sidebars, competing accent colors, dashed web dropzones, uppercase monospace eyebrows, fake web footer bars, duplicated titles, purple-blue gradients, and emoji icons. Before finishing any screen, **remove one unnecessary accessory** and verify all 5 dimensions hit `>= 7/10`:
1. **Studio Cohesion:** Paper/Ash full-bleed sheet, Bone/Ink edge-dithered primary buttons, bundled Funnel Display / Inter / Geist Mono typography, and corner-anchored Bayer blobs match `frontend-craft`.
2. **macOS 27 Chrome Harmony:** Edge-to-edge sidebar, single unified `.inspector`, uniform toolbar, and one unified accent feel 100% Mac.
3. **Visual Hierarchy:** Content owns the center sheet; options live cleanly in the right inspector.
4. **Detail Execution:** Alignment, optical margins, corner-flush dithering, contrast ratios, and hover/focus states are exact.
5. **Motion & Behaviour:** Rolling numeric telemetry, tactile symbol feedback, menus, shortcuts, whole-window drag-and-drop, and accessibility work seamlessly.
