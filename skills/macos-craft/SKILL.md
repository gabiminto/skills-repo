---
name: macos-craft
description: Design, build, style, review, profile, and ship crafted native macOS apps with SwiftUI and AppKit that pair a Two-Tone Dithered Mac Studio aesthetic (100% solid opaque Ash/Paper tonal surfaces, restrained Tahoe Liquid Glass chrome, bundled Funnel Display/Redaction/Geist Mono/Departure Mono typography, native Metal/Canvas corner Bayer blobs, edge-dithered primary buttons, solid meters, spring motion, custom icons) with genuine Mac conventions (menus, shortcuts, windows, drag-and-drop, pasteboard, state restoration, accessibility), MV + @Observable architecture, Sparkle/DMG shipping, and xctrace Instruments profiling. Use whenever designing, building, polishing, refactoring, debugging, profiling, or shipping a native macOS app, menu-bar utility, document editor, or Settings window.
---

# macOS Craft

Build macOS apps that feel both **unmistakably native** and **visually cohesive with your `frontend-craft` studio aesthetic** — native Mac chrome on the outside (menus, windows, shortcuts, restrained Tahoe Liquid Glass), and your **Two-Tone Dithered Mac Studio** theme on the inside (100% solid opaque Ash/Paper tonal surfaces, bundled display + mono typography, native Metal/Canvas corner Bayer accents, clean solid meters, and spring physics).

Works alongside `write-swift` (Swift language idioms) and `draw-icons` (custom product glyphs & layered macOS app icons). Keep `SKILL.md` focused on workflow and load deep guides from `references/` on demand.

## Core Principles

1. **Two-Tone Dithered Mac Studio + genuine Mac behaviour:** Pair solid opaque Ash (Dark) and Paper (Light) tonal surfaces, bundled typography (`Funnel Display` / `Redaction` / `Geist Mono` / `Departure Mono` with `SF Pro` on native chrome), whisper-subtle native Metal/Canvas corner Bayer blobs, and clean solid meters with every *"I hope this works"* Mac interaction (drag to Finder, `Cmd+Z`, `Space` for Quick Look, `Cmd+Click` multi-select, context menus, `Cmd+,` Settings). Never ship a dry gray utility or AI-slop gradients/emoji icons.
2. **Restrained Liquid Glass chrome, 100% solid opaque content:** Use macOS 26 Tahoe Liquid Glass tastefully on outer window chrome, toolbars, floating popovers, and sidebars — never glass-on-glass and never translucent reading/editing cards. Always provide solid fallbacks for macOS 14–15 and `@Environment(\.accessibilityReduceTransparency)`.
3. **SwiftUI-first, AppKit without hesitation for system surfaces:** Default to SwiftUI (`WindowGroup`, `DocumentGroup`, `NavigationSplitView`, `Table`, `Settings`). Drop to AppKit surgically for verified SwiftUI gaps (focus rings, emphasized selection, source-side drag feedback, precise toolbars) and macOS system surfaces (`NSPanel`, `NSStatusItem` + `NSPopover`, Dock activation policy, Carbon global hotkeys, `NSAlert` suppression).
4. **MV + `@Observable` architecture:** Put domain state in bounded-context `@Observable` stores injected via `.environment(store)`. Derive computed properties by default instead of mirroring state in `@State` + `.onChange`. Treat `UndoManager` as a system responsibility.

## End-to-End Workflow

### 1. Classify the Mac Shape & Apply Studio Theme Tokens
Before laying out screens:
- Identify the app's Mac shape: **document-based** (`NSDocument` / `DocumentGroup`), **shoebox/library** (sidebar + list + detail), **utility / menu-bar** (`MenuBarExtra` or `NSStatusItem`), **workspace** (multi-pane + inspectors), or **hybrid**.
- Load `references/visual-craft.md` to establish the **Two-Tone Dithered Mac Studio** tokens (Ash Dark / Paper Light solid opaque surfaces, single accent, SF Pro chrome + Funnel Display / Redaction / Geist Mono / Departure Mono roles, SF Symbols + `draw-icons`, and one signature craft detail) unless the project asks for another brand look.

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
- Keep windows freely resizable with sensible minimums, native traffic lights untouched, unified titlebars (`.windowToolbarStyle(.unified)`), and toolbar search (`.searchable(placement: .toolbar)`).
- Use compact Mac pointer controls (`22–28pt`, not iOS `44pt`), tonal surface hierarchy over heavy `1pt` borders, restrained Liquid Glass on outer chrome, and 100% solid opaque inner surfaces.
- Render any ambient corner Bayer blobs or bottom-edge primary button dithers natively via SwiftUI `Canvas` or Metal `.colorEffect` (never `WKWebView`), keep meters/progress bars clean solid fills, and use SwiftUI spring physics (`<= 250ms` taps, `250–400ms` reveals) with `accessibilityReduceMotion` fallbacks.
- Use SF Symbols for standard Mac chrome and `draw-icons` for custom glyphs or layered app icons — never emoji or generic clip art.

### 6. Persist Meaningful State & Progressive Disclosure
Remember window size/position, sidebar/split widths, column visibility, sort order, disclosure states, and preferences (never transient alert positions). Start with calm defaults and reveal power via inspectors, Option-key alternates, contextual menus, and customizable toolbars.

### 7. Verify Visual Craft, Native QA, Profile, & Ship
- **Visual Craft Review:** Run the 5-Dimension Craft Gate in `references/visual-craft.md` (Studio Consistency, Hierarchy, Detail Execution, Native Mac Fit, Signature Craft >= 7/10; remove one unnecessary accessory).
- **Native QA & Accessibility:** Run the checklist in `references/hig-and-qa.md` (VoiceOver labels, Full Keyboard Access, `Reduce Motion`, `Reduce Transparency`, `Bold Text`, `Increase Contrast`, multi-display, relaunch restoration, and *"I wonder if this works"* tests).
- **Performance Profiling:** When diagnosing hangs, hitches, or SwiftUI update storms, use the bundled stdlib Python `xctrace` scripts (`scripts/record_trace.py` and `scripts/analyze_trace.py`) documented in `references/shipping-and-profiling.md`.
- **Direct Distribution:** For shipping outside the Mac App Store (Sparkle auto-update, `create-dmg`, notarization, EdDSA `appcast.xml`), follow `references/shipping-and-profiling.md`.

## On-Demand References

| When working on... | Load |
| :--- | :--- |
| Two-Tone Dithered Mac Studio theme, Ash/Paper tokens, bundled typography, Metal/Canvas Bayer rules, spring motion, 5-dimension gate | `references/visual-craft.md` |
| State ownership, MV stores, SwiftUI overrides, `UndoManager`, TextKit 2→1, subprocesses | `references/architecture.md` |
| SwiftUI-vs-AppKit gap map, `NSPanel`, `NSStatusItem`, Dock policy, screen Y-axis flip, hotkeys, Tahoe Settings | `references/appkit-patterns.md` |
| macOS HIG density, Liquid Glass fallbacks, accessibility env keys, *"I wonder if this works"* QA rubric | `references/hig-and-qa.md` |
| Sparkle auto-update, notarized DMG release pipeline, `xctrace` Instruments recording & 5-lane analysis | `references/shipping-and-profiling.md` |
