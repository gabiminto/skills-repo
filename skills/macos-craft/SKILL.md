---
name: macos-craft
description: Design, build, style, review, profile, and ship crafted native macOS apps with SwiftUI and AppKit that pair studio-grade visual craft (intentional design direction, surface/color tokens, typography, spring motion, custom icons, restrained Liquid Glass chrome) with genuine Mac conventions (menus, shortcuts, windows, drag-and-drop, pasteboard, state restoration, accessibility), MV + @Observable architecture, Sparkle/DMG shipping, and xctrace Instruments profiling. Use whenever designing, building, polishing, refactoring, debugging, profiling, or shipping a native macOS app, menu-bar utility, document editor, or Settings window.
---

# macOS Craft

Build macOS apps that feel both **unmistakably native** and **handcrafted by a design studio** — think Craft, Things, Linear, Bear, or Raycast, never a dry gray utility or an AI-generated template. **Native behaviour** carries menus, windows, shortcuts, and controls; **visual craft** lives in surface temperature, typography, spacing rhythm, spring motion, custom iconography, and one signature detail.

Works alongside `write-swift` (Swift language idioms) and `draw-icons` (custom product glyphs & layered macOS app icons). Keep `SKILL.md` focused on workflow and load deep guides from `references/` on demand.

## Core Principles

1. **Studio-grade visual taste + genuine Mac behaviour:** Never ship a flat generic utility or AI-slop gradients/emoji icons. Establish an intentional design school, tight color/type tokens, crisp solid content surfaces, and at least one signature detail — while ensuring every *"I hope this works"* Mac interaction (drag to Finder, `Cmd+Z`, `Space` for Quick Look, `Cmd+Click` multi-select, context menus, `Cmd+,` Settings) works natively.
2. **Restrained Liquid Glass & solid content surfaces:** Use macOS 26 Tahoe Liquid Glass tastefully on window chrome, toolbars, floating controls, or Settings sidebars — never glass-on-glass and never translucent reading/editing cards. Always provide solid fallbacks for macOS 14–15 and `@Environment(\.accessibilityReduceTransparency)`.
3. **SwiftUI-first, AppKit without hesitation for system surfaces:** Default to SwiftUI (`WindowGroup`, `DocumentGroup`, `NavigationSplitView`, `Table`, `Settings`). Drop to AppKit surgically for verified SwiftUI gaps (focus rings, emphasized selection, source-side drag feedback, precise toolbars) and macOS system surfaces (`NSPanel`, `NSStatusItem` + `NSPopover`, Dock activation policy, Carbon global hotkeys, `NSAlert` suppression).
4. **MV + `@Observable` architecture:** Put domain state in bounded-context `@Observable` stores injected via `.environment(store)`. Derive computed properties by default instead of mirroring state in `@State` + `.onChange`. Treat `UndoManager` as a system responsibility.

## End-to-End Workflow

### 1. Classify the Mac Shape & Visual Direction
Before laying out screens:
- Identify the app's Mac shape: **document-based** (`NSDocument` / `DocumentGroup`), **shoebox/library** (sidebar + list + detail), **utility / menu-bar** (`MenuBarExtra` or `NSStatusItem`), **workspace** (multi-pane + inspectors), or **hybrid**.
- Choose a deliberate visual school and compact token system from `references/visual-craft.md` (**Warm Minimal**, **Functional Precision**, **Expressive Studio**, **Editorial**, or **Informational**): 4–6 named Light/Dark color roles with intentional surface temperature, SF Pro chrome paired with expressive display/content typography, custom iconography via SF Symbols + `draw-icons`, and **one signature craft detail**.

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

### 5. Craft Windows, Surfaces, & Spring Motion
- Keep windows freely resizable with sensible minimums, native traffic lights untouched, unified titlebars (`.windowToolbarStyle(.unified)`), and toolbar search (`.searchable(placement: .toolbar)`).
- Use compact Mac pointer controls (`22–28pt`, not iOS `44pt`) with generous optical margins and clear visual hierarchy — apply Liquid Glass sparingly to chrome/toolbars/floating controls while keeping reading, editing, and data surfaces solid and crisp.
- Use SwiftUI spring physics (`.spring` / `.snappy` / `.smooth`) with tight timing budgets (`<= 250ms` taps, `250–400ms` reveals), one orchestrated motion moment per screen, and `accessibilityReduceMotion` fallbacks.
- Use SF Symbols for standard Mac controls and `draw-icons` for custom glyphs or app icon artwork — never emoji or generic clip art.

### 6. Persist Meaningful State & Progressive Disclosure
Remember window size/position, sidebar/split widths, column visibility, sort order, disclosure states, and preferences (never transient alert positions). Start with calm defaults and reveal power via inspectors, Option-key alternates, contextual menus, and customizable toolbars.

### 7. Verify Visual Craft, Native QA, Profile, & Ship
- **Visual Craft Review:** Run the 5-Dimension Visual Review in `references/visual-craft.md` (Philosophy, Hierarchy, Detail Execution, Native Fit, Originality >= 7/10; remove one unnecessary accessory).
- **Native QA & Accessibility:** Run the checklist in `references/hig-and-qa.md` (VoiceOver labels, Full Keyboard Access, `Reduce Motion`, `Reduce Transparency`, `Bold Text`, `Increase Contrast`, multi-display, relaunch restoration, and *"I wonder if this works"* tests).
- **Performance Profiling:** When diagnosing hangs, hitches, or SwiftUI update storms, use the bundled stdlib Python `xctrace` scripts (`scripts/record_trace.py` and `scripts/analyze_trace.py`) documented in `references/shipping-and-profiling.md`.
- **Direct Distribution:** For shipping outside the Mac App Store (Sparkle auto-update, `create-dmg`, notarization, EdDSA `appcast.xml`), follow `references/shipping-and-profiling.md`.

## On-Demand References

| When working on... | Load |
| :--- | :--- |
| Visual direction, color/type tokens, anti-AI-slop rules, spring motion, 5-dimension visual review | `references/visual-craft.md` |
| State ownership, MV stores, SwiftUI overrides, `UndoManager`, TextKit 2→1, subprocesses | `references/architecture.md` |
| SwiftUI-vs-AppKit gap map, `NSPanel`, `NSStatusItem`, Dock policy, screen Y-axis flip, hotkeys, Tahoe Settings | `references/appkit-patterns.md` |
| macOS HIG density, Liquid Glass fallbacks, accessibility env keys, *"I wonder if this works"* QA rubric | `references/hig-and-qa.md` |
| Sparkle auto-update, notarized DMG release pipeline, `xctrace` Instruments recording & 5-lane analysis | `references/shipping-and-profiling.md` |
