---
name: frontend-craft
description: Design, build, critique, and polish production-grade web interfaces pairing a minimal two-tone dithered editorial aesthetic (ordered Bayer dithering/halftone visuals, calm tonal surfaces, curated open-source display + pixel/mono typography, subtle grain) with modern UI component systems (shadcn/ui, ui-design-brain, web-design-guidelines, Tailwind CSS, Radix UI, Tabler Icons, Sonner, Vaul, cmdk, Recharts/Tremor, Magic UI, Mantine, daisyUI, Storybook). Use whenever the user asks to build, redesign, style, audit, or polish a website, landing page, web app, dashboard, UI component, or design system.
---

# Frontend Craft

Build distinctive, calm, production-grade web interfaces that fuse a **minimal two-tone dithered editorial aesthetic** with **modern, un-cluttered UI component craft** — coordinating companion skills `shadcn`, `ui-design-brain`, and `web-design-guidelines` without falling into boxy bordered rectangles or generic AI templates.

## Companion Skills (Use Together)

- **`dithercn`** (`opencoredev/dithercn`): Dither engine and technique guide (`--dither-ink`, `--dither-paper`, `--dither-cell`) covering full-bleed continuous tone fields, static SVG `<pattern>` fills for meters/charts, CSS mask dithers for buttons/skeletons/edge fades, and theme-synced light/dark dithering.
- **`shadcn`** (`shadcn-ui/ui`): Use for React/Next.js/Vite projects with `components.json` — inspect via `npx shadcn@latest info --json`, compose real primitives (`FieldGroup`/`Field`, `ToggleGroup`, `Tabs`, `Sheet`/`Drawer`, `Dialog`, `Alert`, `Empty`, `Skeleton`, `Separator`, `Command`, `Chart`), use `gap-*` and `size-*`, and never hand-roll styled `div`s when a component exists.
- **`ui-design-brain`** (`carmahhawwari/ui-design-brain`): Use for component ergonomics across 60+ UI patterns (8px spacing grid, verb-first buttons with one primary CTA per section, sticky table headers with right-aligned numbers, skeleton loaders over spinners, no rainbow badges, shadow OR subtle tonal surface — never heavy borders everywhere).
- **`web-design-guidelines`** (`vercel-labs/agent-skills`): Use as the final `file:line` review pass to audit spacing, contrast, focus management, motion, and accessibility.

All three companion skills MUST remain subordinate to the visual direction and typography rules below so every interface keeps the minimal two-tone dithered character.

## Step 1: Pick the Surface Mode

Choose one mode based on the surface being built (not the company). The mode decides whether expression or scanability wins when they conflict:

- **Persuade** (landing pages, marketing, portfolios): Commit to one commanding ordered-Bayer dithered or halftone centerpiece, bold editorial typography, and generous negative space. Spend boldness in one place and keep surrounding elements quiet.
- **Operate** (dashboards, admin tools, forms, SaaS apps): Prioritize calm scanability, tonal surface hierarchy, keyboard navigation, and modern component ergonomics while preserving the same two-tone palette, bundled typography, and a restrained dithered visual accent (e.g., a quiet live dithered header/telemetry canvas) rather than noisy chrome.
- **Read** (docs, blogs, articles, changelogs): Optimize for reading measure (60-72ch), typographic hierarchy, calm contrast, and clean code/table formatting.
- **Experience** (interactive showcases, creative tools): Prioritize tactile interaction feedback, purposeful procedural visuals (Bayer dithering, halftone fields, live telemetry), and spatial craft.

## Step 2: Apply the Aesthetic Direction (Minimal Two-Tone Dithered + Modern Component Restraint)

Unless the user asks for a different brand look, design around this signature direction:

1. **Minimal two-tone palette (any hue, not locked to green):** Pick one deep matte ground (or warm paper ground), one quiet elevated tonal surface (`--surface`), one crisp contrasting ink, and at most one restrained accent for primary actions or live status pips. Examples: volcanic ash `#111315` + elevated `#191C20` + bone `#ECE7DC` + amber `#E86A2C`; forest `#243B2E` + bone `#EAE5D9` + chartreuse `#D7F25A`; blueprint `#0E1826` + ice `#EAEEF5` + sky `#56C2FF`; warm paper `#EFEAE0` + card `#F7F4EC` + ink `#16181A` + vermilion `#C93B1D`.
2. **Tonal hierarchy over rectangle-border clutter:** Separate regions with **generous whitespace (`8px` grid) and subtle tonal surface shifts** — NOT sharp colored borders around every panel, badge, or eyebrow. Never wrap every section in a heavy `1px` rectangle, never stack boxed `[×]` registration tags on every heading, and never put both a heavy border and a drop shadow on the same surface. Use soft radii (`10px–14px`) on elevated surfaces and whisper-quiet dividers (`opacity 0.08–0.12`) only between repeated list/table rows.
3. **Purposeful ordered dithering (`dithercn` four-technique rule):** Bind every dither to theme tokens (`--dither-ink`, `--dither-paper`, `--dither-cell` where `2–3px` reads as risograph texture and `4–6px` as deliberate pixel grain) and match the technique to the element:
   - **Full-bleed / section backgrounds:** Continuous `[0, 1]` ordered Bayer field (`relative isolate overflow-hidden` + `absolute inset-0 -z-10 pointer-events-none`) that clears tone to `0–0.2` directly behind readable text and peaks toward outer edges, corners, or empty margins. Pause offscreen and hold still on `prefers-reduced-motion`.
   - **Meters, gauges, charts, & bars:** Zero-cost static SVG `<pattern>` fills — draw empty tracks with a sparse dither (`6–12%` density) and active values with a dense dither tinted by semantic status.
   - **Buttons, tabs, skeletons, & edge fades:** Pure CSS masks / inline SVG patterns (e.g., primary buttons that thicken their dither on hover, dithered loading skeletons, and soft ink-to-paper edge dissolves) with zero JS overhead.
   - **Headings & key metrics:** Keep text as real selectable HTML on top of a centered dither glow rather than baking text into a canvas.
4. **Curated open-source typography system (strict role separation):** Use the curated SIL OFL font stack bundled in `fonts/` (auto-installed on macOS and Linux by `./install.sh` via `scripts/sync-fonts.py`) rather than generic display defaults like Instrument Serif or JetBrains Mono:
   - **Primary display & hero faces:**
     - **Funnel Display** (`fonts/funnel-display/`): **default primary face for general headers and heroes**, set with tight negative tracking (`letter-spacing: -0.07em`, acceptable range `-0.08em` to `-0.06em`).
     - **Redaction** (all 7 grades bundled in `fonts/redaction/`: `0`, `10`, `20`, `35`, `50`, `70`, `100`): secondary editorial/display face, favoring `Redaction 35`–`50` for expressive texture while keeping text legible. **Legibility ceiling:** grades above `50` (`70`, `100`) are mostly illegible — refrain from exceeding `50` unless intentional unreadability is genuinely necessary for the state. **Diegetic Grade-Shift Constraint:** Whenever Redaction is used, its degradation grade must be dynamically coupled to the content so it can shift by at least one grade step in **both directions** (clearer and more degraded) in response to a meaningful rise or fall in underlying state, integrity, fidelity, or progress. Never expose a direct control whose sole purpose is toggling or scrubbing the font grade; the shift must emerge naturally from a content-relevant change so the visual degradation or sharpening carries semantic meaning.
     - **Bagnard** (`fonts/bagnard/`, `@fontsource/bagnard`): raw carved display serif alternative.
   - **Technical, pixel, and schematic monospace:**
     - **Departure Mono** (`fonts/departure-mono/`): lo-fi pixel monospace at `11px` increments for quiet status metadata and telemetry.
     - **Geist Pixel** (`fonts/geist-pixel/`): pixel-grid micro-accents and status indicators.
     - **Geist Mono** (`fonts/geist-mono/`): crisp technical monospace for tabular numerals, specs, timestamps, and code.
   - **Optional / sparing accent faces (strict constraints):**
     - **Borges** (`fonts/borges/`, `letter-spacing: -0.08em` locked so glyphs stay connected): **optional** — never required, never inline with or behind readable text; use only as isolated page-margin or background decoration well clear of copy.
     - **Ribes** (`fonts/ribes/`, SIL OFL): use **sparingly** (short expressive accents/tags) — **never** as default readable body text.
   - **Normal body copy & subtext:** **Inter** (`fonts/inter/`) or **Poppins** (`fonts/poppins/`), or **Buenard** (`fonts/buenard/`, SIL OFL) when a readable serif body face is required.

## Step 3: Write a Short Design Plan Before Coding

For any new page or major redesign, write a compact plan first (or record it in `DESIGN.md` / `PRODUCT.md` if the repo uses them):

1. **Subject, audience, and primary job:** One sentence on who uses this and what they must accomplish.
2. **Tokens:** Ground, elevated surface, ink, muted ink, subtle seam, and single accent in CSS custom properties, plus display, mono, and body font roles.
3. **Focal point & dither role:** Name where ordered dithering appears and confirm every other region stays calm and un-cluttered.
4. **Component stack:** Pick the default stack below unless an escape hatch clearly fits better.

## Step 4: Apply the Opinionated Component Stack

Use one clean default stack rather than mixing competing libraries (see `references/stack-guide.md` for concrete component recipes across all 15 repos):

- **Styling foundation:** **Tailwind CSS** with semantic CSS variables (`--bg`, `--surface`, `--ink`, `--muted`, `--accent`). Escape hatch: **daisyUI** for lightweight non-React / plain-HTML Tailwind apps.
- **Core UI primitives:** **shadcn/ui** on top of **Radix UI Primitives** (or Base UI per `components.json`) for accessible dialogs, sheets, popovers, menus, tabs, and forms. Escape hatch: **Mantine** for data-heavy enterprise apps with complex multi-step forms, date pickers, and dense tables.
- **Interaction micro-primitives:** **Sonner** for stacked toasts, **Vaul** for mobile bottom-sheet drawers (`320–480px` side sheets on desktop), and **cmdk** for `Cmd+K` command palettes in `Operate` surfaces.
- **Charts and dashboards:** **Recharts** (or shadcn `Chart`) for custom SVG charts and **Tremor** for Tailwind-styled KPI blocks, sparklines, and analytics views.
- **Icons:** **Tabler Icons** (`@tabler/icons-react`) with consistent stroke weight (`stroke={1.5}` or `1.75`) and `data-icon` spacing inside buttons.
- **Motion accents:** **Magic UI** sparingly (at most 1–2 focal accents on `Persuade` or `Experience` surfaces). Skip beams/marquees on `Operate` or `Read` screens.
- **Component workshop:** **Storybook** to verify `default`, `loading`, `empty`, `error`, `disabled`, dark/light, and `390px` mobile states in isolation.

## Step 5: Enforce the Anti-Slop & Anti-Clutter Quality Floor

- Skip boxy bordered rectangles around every element, rainbow status badges, eyebrow tag spam, cards nested inside cards, unrequested purple-to-blue gradients, neon glows, placeholder-only inputs, and generic 3-column icon grids.
- Enforce baseline craft without announcing it: responsive down to `390px` mobile, `44px` touch targets, `16px` mobile input font size, visible keyboard focus rings, WCAG AA contrast, semantic headings (one `h1`, no skipped levels), `tabular-nums` on numbers, and `prefers-reduced-motion` support.
- Handle real states: `loading` (skeletons over spinners), `empty` (helpful copy + CTA), `error`, and inline form validation.

## Step 6: Refine and Verify (Bounded Loop)

1. Build the complete view first.
2. Run a `web-design-guidelines` audit pass and inspect real screenshots at desktop (`1440px`) and mobile (`390px`) in one batched check.
3. Fix every visual, clutter, overflow, contrast, or alignment issue in one batch, confirm once, then stop.
