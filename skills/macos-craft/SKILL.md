---
name: macos-craft
description: Design, build, style, review, profile, and ship crafted native macOS apps with SwiftUI and AppKit that pair a Two-Tone Dithered Mac Studio aesthetic (100% solid opaque Ash/Paper tonal surfaces with zero card borders, Bone/Ink edge-dithered primary buttons that never clash with macOS accents, untouched Tahoe Liquid Glass sidebar and toolbar chrome, Funnel Display + SF Pro + Geist Mono typography, native Metal/Canvas corner Bayer blobs, solid meters, spring motion, custom icons) with genuine Mac conventions (menus, shortcuts, windows, drag-and-drop, pasteboard, state restoration, accessibility), MV + @Observable architecture, Sparkle/DMG shipping, and xctrace Instruments profiling. Use whenever designing, building, polishing, refactoring, debugging, profiling, or shipping a native macOS app, menu-bar utility, document editor, or Settings window.
---

# macOS Craft

Build macOS apps that feel both **unmistakably native** and **visually cohesive with your `frontend-craft` studio aesthetic** — untouched native Mac chrome on the outside (real Tahoe Liquid Glass sidebar & unified toolbar, menus, windows, shortcuts, one unified accent), and your **Two-Tone Dithered Mac Studio** theme on the inside (100% solid opaque Ash/Paper tonal steps with zero `1px` card borders, Bone/Ink edge-dithered primary buttons, Funnel Display + SF Pro + Geist Mono typography, native Metal/Canvas bottom-corner Bayer blobs, clean solid meters, and spring physics).

Works alongside `write-swift` (Swift language idioms) and `draw-icons` (custom product glyphs & layered macOS app icons). Keep `SKILL.md` focused on workflow and load deep guides from `references/` on demand.

## Core Principles

1. **Harmonize studio aesthetic with native Mac chrome (never Frankenstein):** Keep `NavigationSplitView` + `.listStyle(.sidebar)` + `.windowToolbarStyle(.unified)` natively translucent/Liquid Glass with muted secondary icons on unselected rows — never paint a flat gray slab over the sidebar, never duplicate titles in toolbar + canvas, and never let hardcoded orange buttons clash with macOS's system accent (use **Bone `#ECE7DC` / Ink `#16181A`** edge-dithered primary buttons + one unified accent).
2. **Pure tonal surfaces — zero web clichés on the canvas:** Keep inner detail surfaces 100% solid opaque (Ash Dark `#101214`/`#171A1E`/`#20242A`, Paper Light `#F2EDE4`/`#FAF7F0`/`#EBE5D9`) separated by whitespace and tonal steps — **no `1px` card borders, no dashed-border web dropzones, no uppercase monospace eyebrows, no fake dark web footer bars** cutting across bottom-corner Bayer blobs, and no decorative `Redaction` badges. Always provide solid fallbacks for macOS 14–15 and `@Environment(\.accessibilityReduceTransparency)`.
3. **SwiftUI-first, AppKit without hesitation for system surfaces:** Default to SwiftUI (`WindowGroup`, `DocumentGroup`, `NavigationSplitView`, `Table`, `Settings`). Drop to AppKit surgically for verified SwiftUI gaps (focus rings, emphasized selection, source-side drag feedback, precise toolbars) and macOS system surfaces (`NSPanel`, `NSStatusItem` + `NSPopover`, Dock activation policy, Carbon global hotkeys, `NSAlert` suppression).
4. **MV + `@Observable` architecture:** Put domain state in bounded-context `@Observable` stores injected via `.environment(store)`. Derive computed properties by default instead of mirroring state in `@State` + `.onChange`. Treat `UndoManager` as a system responsibility.

## End-to-End Workflow

### 1. Classify the Mac Shape & Apply Studio Theme Tokens
Before laying out screens:
- Identify the app's Mac shape: **document-based** (`NSDocument` / `DocumentGroup`), **shoebox/library** (sidebar + list + detail), **utility / menu-bar** (`MenuBarExtra` or `NSStatusItem`), **workspace** (multi-pane + inspectors), or **hybrid**.
- Load `references/visual-craft.md` to establish the **Two-Tone Dithered Mac Studio** tokens (Ash Dark / Paper Light solid opaque surfaces, Bone/Ink edge-dithered primary buttons, one unified accent, SF Pro chrome + Funnel Display title + Geist Mono telemetry, SF Symbols + `draw-icons`).

### 2. Design the Command Model First
Menus and shortcuts come before screen polish:
- Include standard **App, File, Edit, View, Window, Help** menus (omit File only if non-document).
- Every primary action reachable by mouse must exist in the menu bar or a contextual menu with a standard shortcut (`Cmd+N/O/W/S/Z/F/,`, `Esc` to cancel, `Return` for default action, `Delete` to remove, `Space` for Quick Look).
- Update menu titles and enabled states dynamically; never ship a hamburger menu or iOS bottom tab bar.

### 3. Map Native Affordances & Substrate
For each major view, define selection model, keyboard traversal (`Tab`, arrows, `Cmd+Click`, `Shift+Click`), multi-UTType copy/paste, drag-and-drop (in, out, and to/from Finder), context menu, and persisted state. Check `references/appkit-patterns.md` before building menu-bar popovers, floating panels, global hotkeys, or custom Tahoe Settings windows.

### 4. Structure State & Views Cleanly
Follow `references/architecture.md`:
- Use `@Observable` stores via `.environment(store)`; avoid boilerplate ViewModels (sole documented exception: Sparkle's `ObservableObject` bridge).
- Derive collections with computed properties first; only cache on the model after measuring a real bottleneck.
- Pass whole dependency-free value structs to child views unless a field mutates at high frequency; prefer key-path bindings (`$model.flag`) over closure bindings (`Binding(get:set:)`).
- Keep `@Entry` defaults for reference types `nil` (avoid creating fresh instances on fallback reads).

### 5. Craft Windows, Tonal Surfaces, Dither Accents, & Spring Motion
- Keep windows freely resizable with sensible minimums, native traffic lights untouched, native translucent sidebar, unified titlebars (`.windowToolbarStyle(.unified)`), and primary actions in `.toolbar` (not fake web footer bars).
- Use compact Mac pointer controls (`22–28pt`), Sentence-case SF Pro headings, solid tonal surfaces with zero `1px` card borders or dashed dropzones, and **Bone/Ink** edge-dithered primary buttons.
- Render ambient bottom-corner Bayer blobs and primary button edge dithers natively via SwiftUI `Canvas` or Metal `.colorEffect` (never `WKWebView`), keep meters/progress bars clean solid fills, and use SwiftUI spring physics (`<= 250ms` taps, `250–400ms` reveals) with `accessibilityReduceMotion` fallbacks.
- Use SF Symbols (muted secondary on unselected sidebar rows) for standard Mac chrome and `draw-icons` for custom glyphs or layered app icons — never emoji or generic clip art.

### 6. Persist Meaningful State & Progressive Disclosure
Remember window size/position, sidebar/split widths, column visibility, sort order, disclosure states, and preferences (never transient alert positions). Start with calm defaults and reveal power via inspectors, Option-key alternates, contextual menus, and customizable toolbars.

### 7. Verify Visual Craft, Native QA, Profile, & Ship
- **Visual Craft Review:** Run the 5-Dimension Craft Gate in `references/visual-craft.md` (Studio Cohesion, Native Chrome Harmony, Hierarchy, Detail Execution, Native Mac Behaviour >= 7/10; remove one unnecessary accessory).
- **Native QA & Accessibility:** Run the checklist in `references/hig-and-qa.md` (VoiceOver labels, Full Keyboard Access, `Reduce Motion`, `Reduce Transparency`, `Bold Text`, `Increase Contrast`, multi-display, relaunch restoration, and *"I wonder if this works"* tests).
- **Performance Profiling:** When diagnosing hangs, hitches, or SwiftUI update storms, use the bundled stdlib Python `xctrace` scripts (`scripts/record_trace.py` and `scripts/analyze_trace.py`) documented in `references/shipping-and-profiling.md`.
- **Direct Distribution:** For shipping outside the Mac App Store (Sparkle auto-update, `create-dmg`, notarization, EdDSA `appcast.xml`), follow `references/shipping-and-profiling.md`.

## On-Demand References

| When working on... | Load |
| :--- | :--- |
| Two-Tone Dithered Mac Studio theme, Ash/Paper tokens, Bone/Ink buttons, native sidebar harmony, Metal/Canvas Bayer rules, spring motion | `references/visual-craft.md` |
| State ownership, MV stores, SwiftUI overrides, `UndoManager`, TextKit 2→1, subprocesses | `references/architecture.md` |
| SwiftUI-vs-AppKit gap map, `NSPanel`, `NSStatusItem`, Dock policy, screen Y-axis flip, hotkeys, Tahoe Settings | `references/appkit-patterns.md` |
| macOS HIG density, Liquid Glass fallbacks, accessibility env keys, *"I wonder if this works"* QA rubric | `references/hig-and-qa.md` |
| Sparkle auto-update, notarized DMG release pipeline, `xctrace` Instruments recording & 5-lane analysis | `references/shipping-and-profiling.md` |
