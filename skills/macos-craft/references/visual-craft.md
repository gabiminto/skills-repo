# Visual Craft, Two-Tone Dithered Mac Studio Theme & Motion

Make every native macOS app feel like it came from the same design studio as `frontend-craft` — pairing **native Mac outer chrome** (restrained Tahoe Liquid Glass, native traffic lights, unified toolbars, SF Pro controls) with your signature **Two-Tone Dithered Mac Studio** inner aesthetic (100% solid opaque Ash/Paper tonal surfaces, bundled SIL OFL display/mono typography, Metal/Canvas ordered-Bayer corner accents, directional edge-dithered primary buttons, clean solid meters, and spring physics).

## 1. Default Aesthetic: Two-Tone Dithered Mac Studio

Unless a project explicitly requests a different brand look, use this unified theme across all macOS apps:

### Chrome vs. Content Boundary
- **Outer Mac Chrome (Restrained Tahoe Liquid Glass):** Apply macOS 26 Tahoe Liquid Glass tastefully to window toolbars, sidebars, popovers, and Settings chrome (`#available(macOS 26, *)`), with solid semantic fallbacks on macOS 14–15 and when `@Environment(\.accessibilityReduceTransparency)` is enabled.
- **Inner Content & Cards (100% Solid Opaque Tonal Surfaces):** Keep the main canvas, panes, panels, and cards **100% solid and opaque** — never stack glass-on-glass and never let background textures bleed through readable surfaces. Separate regions with generous `8pt` grid spacing and tonal surface steps rather than heavy `1pt` borders around every box. Use soft radii (`10–14pt`) and whisper-quiet row dividers (`opacity 0.08`).

### Signature Two-Tone Matte Palettes (Light & Dark)
Define 4–6 semantic `Color` tokens in an Asset Catalog (or `ShapeStyle` palette) with Light/Dark pairs and verified contrast (`>= 4.5:1` body, `>= 3:1` large/bold text & controls):
- **Ash (Dark default):** Ground `#101214`, Elevated Surface `#171A1E`, Inset Surface `#20242A`, Ink `#ECE7DC`, Muted Ink `#9A9892`, Accent `#E86A2C` (amber).
- **Paper (Light default):** Ground `#F2EDE4`, Elevated Surface `#FAF7F0`, Inset Surface `#EBE5D9`, Ink `#16181A`, Muted Ink `#646669`, Accent `#C93B1D` (vermilion).
- **Optional alternate pairs:** Forest (`#243B2E` + bone `#EAE5D9` + chartreuse `#D7F25A`) or Blueprint (`#0E1826` + ice `#EAEEF5` + sky `#56C2FF`).
- Mind **surface temperature** (warm blacks `#141312` ≠ cool slate `#101214` ≠ pure `#000000`). If the user wants strict system-accent adaptation, keep the solid Ash/Paper neutrals and bind `accent` to `Color.accentColor`.

## 2. Typography Role Split (Native Chrome + Bundled Studio Faces)

Your repo's `./install.sh` installs the curated SIL OFL font stack into `~/Library/Fonts` (bundle used fonts in the `.app`'s `Contents/Resources/Fonts` + `ATSApplicationFontsPath` when shipping):
- **Standard Mac Controls & Menus:** Stay **SF Pro** (`Font.body`, `.callout`, `.subheadline`) so menus, toolbar items, pop-up buttons, and Settings preserve native Mac muscle memory and Dynamic Type.
- **Display & Identity Moments (window titles, section headers, empty states, welcome sheets):**
  - **Funnel Display** (default primary display face): tight negative tracking (`tracking(-0.07 * fontSize)`, range `-0.08` to `-0.06`).
  - **Redaction** (grades `0, 10, 20, 35, 50` — avoid `70`/`100` unless intentional unreadability is required): secondary editorial face with **Diegetic Grade-Shift** — couple grade dynamically in *both* directions (sharper and more degraded) to real app state (sync health, progress, focus, signal integrity), never a manual font-grade toggle.
  - **Bagnard:** optional carved serif display alternative.
- **Telemetry, Shortcuts, Timestamps, & Status Bars:**
  - **Geist Mono** with `.monospacedDigit()` (`tabular-nums`) for live numbers, durations, quotas, and code.
  - **Departure Mono** at crisp `11pt` increments for quiet lo-fi status metadata and telemetry tags.
  - **Geist Pixel:** micro-accents and pixel-grid status indicators.
- **Body Copy:** **SF Pro** (default on macOS) or **Inter** / **Buenard** (editorial serif) for long-form reading panes.

## 3. Native Ordered-Bayer Dithering (SwiftUI `Canvas` / Metal)

Never fake dithering with `WKWebView` or muddy full-surface overlays. Build it natively with SwiftUI `Canvas` or a Metal `.colorEffect` (`ShaderLibrary`) at 120Hz ProMotion efficiency:
- **Ambient Corner Bayer Blobs (empty states & outer canvas margins only):**
  - Confine to compact, gently drifting 3-lobe Gaussian metaball blobs tucked into the outer bottom corners, strictly behind 100% solid opaque content surfaces.
  - Use `2pt` cells, low-contrast ink blend (`~0.14–0.15`), a non-zero 4×4 Bayer threshold offset (`+ 0.03125` so `BAYER4[0][0] == 0` never lights up a rectangular box), and a field cutoff floor (`max(0, field - 0.18)`) inside a generous frame so the blob decays to literal `0` with zero square or circular clipping.
  - Throttle drift via `TimelineView(.periodic(from: .now, by: 1.0 / 15.0))` and freeze completely when `@Environment(\.accessibilityReduceMotion)` is true.
- **Primary CTA Button (`DitheredPrimaryButtonStyle`):**
  - Compact Mac height (`24–28pt`), 100% solid matte fill, razor-sharp label (`opacity(1)` always), native keyboard focus ring, and `Return` default-action support.
  - Apply a subtle bottom-edge halftone dot fade (masked along the lower ~35% edge in ground color) that brightens cleanly on hover without coating the label.
- **Meters, Progress Bars, & Gauges (NO bar dithers):**
  - Crisp `6pt` rounded solid semantic bars, `.monospacedDigit()` readouts, monochrome template brand marks, longer-window ceiling ordered above shorter windows, and dimmed/muted dependent bars when the parent ceiling hits `0%`.

## 4. Iconography (`SF Symbols` + `draw-icons`)

- **Standard Mac Chrome:** Use **SF Symbols** matched to adjacent text weight and scale (`.symbolRenderingMode(.hierarchical)` or `.monochrome`).
- **Custom Product Glyphs & App Icons:** Use **`draw-icons`** for bespoke product icons, monochrome status marks, and layered macOS app icons — export as template PDF/SVG or custom SF Symbol sets so they tint automatically in Light, Dark, and High Contrast modes. Never use emoji as UI icons.

## 5. Spring-Physics Motion & Micro-Interactions

- **Springs over rigid easing:** Use `.spring(duration: 0.25, bounce: 0.15)` or `.snappy` / `.smooth` so interrupted pointer/keyboard actions retarget cleanly.
- **Timing budgets:** Hover/press/tap `<= 150–250ms`; inspector/panel reveals `250–400ms`; confirmations `700–900ms`. Keep frequent everyday actions (row selection, typing, toggles) nearly instant.
- **One orchestrated moment per screen:** Invest in one signature transition (`matchedGeometryEffect` selection indicator, smooth inspector reveal, or `.symbolEffect(.bounce)`) rather than animating every element.
- **Accessibility:** Swap spatial springs for subtle opacity crossfades (or instant updates) under `accessibilityReduceMotion`.

## 6. Anti-AI-Slop & Five-Dimension Craft Gate (`>= 7/10` Each)

Reject purple-blue gradients, neon glow cards, rainbow badges, rounded cards with colored left stripes, `01 / 02 / 03` filler markers, boxy `1px` borders around every panel, and emoji icons. Before finishing any view, **remove one unnecessary accessory** (divider, border, badge, or label) and verify all 5 dimensions hit `>= 7/10`:
1. **Studio Consistency:** Ash/Paper solid tonal surfaces, restrained Liquid Glass chrome, bundled typography, and corner-only Bayer accents feel cohesive with `frontend-craft`.
2. **Visual Hierarchy:** Primary content leads; chrome and metadata recede quietly.
3. **Detail Execution:** Alignment, optical margins, icon weights, contrast ratios, and hover/focus rings are exact.
4. **Native Mac Fit:** Menus, shortcuts, `22–28pt` controls, window resizing, and system accessibility work seamlessly.
5. **Signature Craft:** At least one memorable detail (diegetic Redaction shift, tactile edge-dithered CTA, subtle corner Bayer field, or signature inspector) makes the app unmistakably yours.

*(Alternate schools — Editorial, Functional Precision, Informational — remain available only when a project explicitly requests a different brand look.)*
