# macOS HIG, Restrained Liquid Glass & Native QA Rubric

Actionable macOS Human Interface Guidelines and verification checks so every app feels built for the Mac.

## 1. Visual Design & Restrained Liquid Glass

- **Restrained Liquid Glass:** Apply macOS 26 Tahoe Liquid Glass purposefully to **chrome surfaces** — toolbars, floating overlays, popovers, and sidebar glass — where depth helps separate controls from content. Keep primary reading, editing, tables, and form content on **clean solid surfaces** (never stack glass-on-glass or make primary content cards translucent).
- **Mandatory fallbacks:** Always wrap Liquid Glass effects in `#available(macOS 26, *)` and check `@Environment(\.accessibilityReduceTransparency)` — fall back to solid semantic backgrounds (`Color(nsColor: .windowBackgroundColor)` / `.controlBackgroundColor`) when reduced transparency is enabled or on macOS 14–15.
- **Mac pointer density:** Use compact desktop control heights (`22–28pt`), `20pt` window margins, `8pt` intra-group spacing, and `20pt` inter-group spacing. Never ship iOS `44pt` touch targets, bottom tab bars, floating action buttons, or hamburger menus on macOS.
- **Typography & color:** Default to SF Pro (`Font.body`, `.headline`, `.title`) and SF Mono (`.system(.body, design: .monospaced)`) with `tabular-nums` for numbers, plus semantic system colors and the user's system accent color. Depart only intentionally for distinct brand craft while keeping full Light/Dark contrast.

## 2. Accessibility Checklist (Non-Negotiable)

- **VoiceOver labels:** Every icon-only toolbar button or image control has an explicit `.accessibilityLabel(...)`; decorative icons next to text are hidden (`accessibilityHidden(true)`).
- **Full Keyboard Access:** Every mouse action is reachable via keyboard (`Tab`, `Shift+Tab`, arrow keys in lists/tables, `Return` default action, `Esc` dismiss, no keyboard traps).
- **Reduce Motion:** Read `@Environment(\.accessibilityReduceMotion)` and disable or simplify decorative transitions/springs.
- **Reduce Transparency:** Read `@Environment(\.accessibilityReduceTransparency)` and swap translucent materials/glass for solid semantic fills.
- **Bold Text:** Standard SwiftUI text styles adapt automatically; custom-weight text checks `@Environment(\.legibilityWeight)` (or `NSWorkspace.shared.accessibilityDisplayShouldUseBoldText`).
- **Increase Contrast:** Custom dividers/borders check `@Environment(\.colorSchemeContrast)` (or `NSWorkspace.shared.accessibilityDisplayShouldIncreaseContrast`) and step up to higher-contrast semantic colors.

## 3. "I Wonder If This Works" Mac QA Rubric

Before calling a feature done, run through these real Mac muscle-memory checks (or deliver as a manual QA checklist if running headless):

- **Menus & Shortcuts:** Are all major actions in the menu bar with shortcuts? Do items enable/disable and rename dynamically based on selection? Does `Cmd+,` open Settings and `Cmd+W` close the front window?
- **Selection & Editing:** Do `Cmd+A`, `Cmd+Click`, `Shift+Click`, `Delete`, `Cmd+Z` / `Cmd+Shift+Z`, and standard macOS text shortcuts (`Option+Arrow`, `Cmd+Arrow`, `Ctrl+A/E`) work everywhere?
- **Pasteboard & Drag-and-Drop:** Can you copy an item and paste sensible plain text / URL / file into Notes, Terminal, or Finder? Can you drag items out to Finder and drop files in from Finder?
- **Windows & State Restoration:** Does resizing work smoothly down to minimum size? Do fullscreen, Split View, multi-monitor positioning, and relaunch restoration preserve window frame, sidebar width, sort order, and open documents?
- **Appearances & Dock:** Does it look clean in Light Mode, Dark Mode, High Contrast, and Reduced Transparency? Does the Dock badge clear promptly when items are read?
