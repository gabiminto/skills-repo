---
name: macos-craft
description: Design, build, style, review, profile, and ship crafted native macOS apps with SwiftUI and AppKit that pair a Two-Tone Dithered Mac Studio aesthetic (full-bleed Paper and Ash tonal sheets with zero floating SaaS card stacks, ONE unified native inspector, Bone and Ink edge-dithered primary buttons, bundled Funnel Display, Inter, Geist Mono, and Departure Mono typography, corner-anchored Metal and Canvas Bayer blobs, solid meters, SwiftUI 6 spring and numeric motion, custom icons) with macOS 27 Golden Gate conventions (edge-to-edge sidebar, uniform toolbar, menus, shortcuts, windows, drag-and-drop, pasteboard, state restoration, accessibility), MV + @Observable architecture, Sparkle/DMG shipping, and xctrace Instruments profiling. Use whenever designing, building, polishing, refactoring, debugging, profiling, or shipping a native macOS app, menu-bar utility, document editor, or Settings window.
---

# macOS Craft

Build macOS apps that feel both **unmistakably native on macOS 27 Golden Gate** and **visually cohesive with your `frontend-craft` studio aesthetic** — Linear / Screen Studio edge-to-edge architecture (full-bleed Paper/Ash center sheet, **ONE** unified native `.inspector`, edge-to-edge sidebar, uniform toolbar, zero floating SaaS card stacks) paired with your bundled SIL OFL typography (`Funnel Display`, `Inter`, `Geist Mono`, `Departure Mono`), **Bone/Ink** edge-dithered primary buttons, corner-anchored Bayer dithertones, clean solid meters, and SwiftUI 6 motion.

Works alongside `write-swift` (Swift language idioms) and `draw-icons` (custom product glyphs & layered macOS app icons). Keep `SKILL.md` focused on workflow and load deep guides from `references/` on demand.

## Core Principles

1. **Edge-to-edge macOS 27 architecture (zero web card stacks, ONE right inspector):** Never stack 3–4 floating rounded SaaS cards in a centered `ScrollView` and never place a custom right config panel beside a native `.inspector`. Put content directly on one full-bleed Paper (`#FAF7F0`) / Ash (`#101214`) sheet divided by `1px` hairlines, keep the macOS 27 edge-to-edge sidebar (`.listStyle(.sidebar)`) with muted secondary unselected icons, and put all toggles/config/metadata in **one** unified `.inspector(isPresented:)` on the recessed ground (`#F2EDE4` / `#16191D`).
2. **Bundled `frontend-craft` typography + Bone/Ink primary buttons:** Use your bundled SIL OFL stack (**Funnel Display** for titles & section headings, **Inter** for body/labels/controls, **Geist Mono** + `.monospacedDigit()` for telemetry/paths, **Departure Mono** for quiet `11pt` tags) rather than default system fonts inside the canvas. Use **Bone `#ECE7DC` / Ink `#16181A`** edge-dithered primary buttons so they never clash with macOS's system accent.
3. **Corner-anchored Bayer dithertones & restrained Liquid Glass:** Anchor ambient Bayer blobs **directly on the literal outer corner vertex `(0.99w, 0.99h)`** (never pulled inward leaving a pale corner gap), rendered natively via SwiftUI `Canvas` or GPU Metal shaders. Keep Liquid Glass on native outer chrome/toolbars/popovers with solid opaque inner sheets and `accessibilityReduceTransparency` fallbacks.
4. **SwiftUI-first, AppKit surgically, MV + `@Observable`:** Default to SwiftUI (`WindowGroup`, `DocumentGroup`, `NavigationSplitView`, `Table`, `Settings`, `.inspector`) with bounded-context `@Observable` stores, computed properties over `@State`+`.onChange` mirrors, native `UndoManager`, and surgical AppKit bridges (`NSPanel`, `NSStatusItem`, Carbon hotkeys, Tahoe/27 Settings) when needed.

## End-to-End Workflow

### 1. Classify the Mac Shape & Apply Studio Theme Tokens
Before laying out screens:
- Identify the app's Mac shape: **document-based** (`NSDocument` / `DocumentGroup`), **shoebox/library** (sidebar + list + detail), **utility / menu-bar** (`MenuBarExtra` or `NSStatusItem`), **workspace** (center sheet + single `.inspector`), or **hybrid**.
- Load `references/visual-craft.md` to establish the **Two-Tone Dithered Mac Studio** tokens (Paper/Ash full-bleed sheet + inspector ground, Bone/Ink edge-dithered primary buttons, Funnel Display / Inter / Geist Mono / Departure Mono typography, SF Symbols + `draw-icons`).

### 2. Design the Command Model First
Menus and shortcuts come before screen polish:
- Include standard **App, File, Edit, View, Window, Help** menus (omit File only if non-document).
- Every primary action reachable by mouse must exist in the menu bar or a contextual menu with a standard shortcut (`Cmd+N/O/W/S/Z/F/,`, `⌥⌘I` for the single Inspector, `Esc` to cancel, `Return` for default action, `Delete` to remove, `Space` for Quick Look).
- Update menu titles and enabled states dynamically; never ship a hamburger menu or iOS bottom tab bar.

### 3. Map Native Affordances & Substrate
For each major view, define selection model, keyboard traversal (`Tab`, arrows, `Cmd+Click`, `Shift+Click`), multi-UTType copy/paste, drag-and-drop (in, out, and to/from Finder), context menu, and persisted state. Check `references/appkit-patterns.md` before building menu-bar popovers, floating panels, global hotkeys, or custom Settings windows.

### 4. Structure State & Views Cleanly
Follow `references/architecture.md`:
- Use `@Observable` stores via `.environment(store)`; avoid boilerplate ViewModels (sole documented exception: Sparkle's `ObservableObject` bridge).
- Derive collections with computed properties first; only cache on the model after measuring a real bottleneck.
- Pass whole dependency-free value structs to child views unless a field mutates at high frequency; prefer key-path bindings (`$model.flag`) over closure bindings (`Binding(get:set:)`).
- Keep `@Entry` defaults for reference types `nil`.

### 5. Craft Edge-to-Edge Sheets, Single Inspector, Dither Accents, & SwiftUI 6 Motion
- Keep windows freely resizable with sensible minimums, native traffic lights untouched, macOS 27 edge-to-edge sidebar, uniform toolbar, zero duplicated titles, and primary actions pinned cleanly at top-right or in `.toolbar` (never fake web footer bars).
- Put options, toggles, and metadata in the single native `.inspector`; keep the center sheet free of floating card stacks, dashed dropzones, and uppercase monospace eyebrows.
- Render corner-anchored Bayer blobs and Bone/Ink primary button edge dithers natively via SwiftUI `Canvas` or Metal shaders, keep meters clean `6pt` solid bars, and wire native SwiftUI 6 motion (`.contentTransition(.numericText())`, `.symbolEffect`, `KeyframeAnimator`, `.snappy` springs; optional `Pow` / `Inferno` Metal shaders) with `accessibilityReduceMotion` fallbacks.
- Use SF Symbols (muted secondary on unselected sidebar rows) for standard chrome and `draw-icons` for custom glyphs or layered app icons.

### 6. Persist Meaningful State & Progressive Disclosure
Remember window size/position, sidebar/inspector state, column visibility, sort order, disclosure states, and preferences (never transient alert positions). Start with calm defaults and reveal power via the single Inspector, Option-key alternates, contextual menus, and customizable toolbars.

### 7. Verify Visual Craft, Native QA, Profile, & Ship
- **Visual Craft Review:** Run the 5-Dimension Craft Gate in `references/visual-craft.md` (Studio Cohesion, macOS 27 Chrome Harmony, Hierarchy, Detail Execution, Motion & Behaviour >= 7/10; remove one unnecessary accessory).
- **Native QA & Accessibility:** Run the checklist in `references/hig-and-qa.md` (VoiceOver labels, Full Keyboard Access, `Reduce Motion`, `Reduce Transparency`, `Bold Text`, `Increase Contrast`, multi-display, relaunch restoration, and *"I wonder if this works"* tests).
- **Performance Profiling:** When diagnosing hangs, hitches, or SwiftUI update storms, use the bundled stdlib Python `xctrace` scripts (`scripts/record_trace.py` and `scripts/analyze_trace.py`) documented in `references/shipping-and-profiling.md`.
- **Direct Distribution:** For shipping outside the Mac App Store (Sparkle auto-update, `create-dmg`, notarization, EdDSA `appcast.xml`), follow `references/shipping-and-profiling.md`.

## On-Demand References

| When working on... | Load |
| :--- | :--- |
| Two-Tone Dithered Mac Studio theme, macOS 27 edge-to-edge sheet + single inspector, bundled typography, corner-anchored Bayer blobs, SwiftUI 6 motion | `references/visual-craft.md` |
| State ownership, MV stores, SwiftUI overrides, `UndoManager`, TextKit 2→1, subprocesses | `references/architecture.md` |
| SwiftUI-vs-AppKit gap map, `NSPanel`, `NSStatusItem`, Dock policy, screen Y-axis flip, hotkeys, Settings | `references/appkit-patterns.md` |
| macOS HIG density, Liquid Glass fallbacks, accessibility env keys, *"I wonder if this works"* QA rubric | `references/hig-and-qa.md` |
| Sparkle auto-update, notarized DMG release pipeline, `xctrace` Instruments recording & 5-lane analysis | `references/shipping-and-profiling.md` |
