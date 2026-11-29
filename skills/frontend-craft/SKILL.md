---
name: frontend-craft
description: Design, build, critique, and polish production-grade web interfaces with a minimal two-tone editorial/technical aesthetic (dithered/halftone centerpieces, 1px schematic callouts, serif + mono typography, subtle grain) and an opinionated component stack (Tailwind CSS, shadcn/ui, Radix UI, Tabler Icons, Sonner, Vaul, cmdk, Recharts/Tremor, Magic UI, Mantine, daisyUI, Storybook). Use whenever the user asks to build, redesign, style, audit, or polish a website, landing page, web app, dashboard, UI component, or design system.
---

# Frontend Craft

Build distinctive, accessible, production-grade web interfaces anchored in a minimal two-tone editorial and technical-schematic aesthetic, backed by an opinionated component stack and bounded visual verification.

## When to Use

- Building a new landing page, web app, dashboard, or interactive component
- Redesigning, auditing, or polishing an existing UI to remove generic AI defaults
- Choosing UI primitives, charts, icons, drawers, command palettes, or motion accents
- Setting up isolated component states and visual checks in Storybook

## Step 1: Pick the Surface Mode

Choose one mode based on the surface being built (not the company). The mode decides whether expression or scanability wins when they conflict:

- **Persuade** (landing pages, marketing, portfolios): Commit to one commanding dithered or halftone centerpiece, bold editorial typography, and generous negative space. Spend boldness in one place and keep surrounding elements quiet.
- **Operate** (dashboards, admin tools, forms, SaaS apps): Optimize for speed, clarity, keyboard navigation, dense scanability, and predictable patterns while keeping the same two-tone discipline and crisp hairline structure.
- **Read** (docs, blogs, articles, changelogs): Optimize for reading measure (60-72ch), typographic hierarchy, calm contrast, and clean code/table formatting.
- **Experience** (interactive showcases, creative tools): Prioritize tactile interaction feedback, purposeful procedural visuals (Bayer dithering, halftone fields, live telemetry), and spatial craft.

## Step 2: Apply the Default Aesthetic Direction (Minimal Two-Tone Schematic)

Unless the user asks for a different brand look, design around this signature direction:

1. **Minimal two-tone palette (any hue, not locked to green):** Pick one deep matte ground (or warm paper ground) plus one crisp contrasting ink, and at most one sharp micro-accent for live status pips or active states. Examples: obsidian `#0E1518` + chalk `#EAE5DA` + vermilion `#E84D2A`; forest `#284434` + bone `#EAE5D9` + chartreuse `#D7F25A`; midnight `#11131C` + parchment `#ECE8DF` + violet `#9D7AF5`; warm stone `#F3EFE6` + charcoal `#17191C` + cobalt `#1F4EE8`.
2. **Matte texture over gloss:** Add a subtle analog film-grain or paper-noise overlay (`SVG feTurbulence` at 3-5% opacity) instead of glossy SaaS gradients, glassmorphism, or heavy drop shadows.
3. **One dithered, halftone, or bitmap centerpiece:** Anchor hero sections around a single organic, architectural, or sculptural subject rendered with ordered Bayer dithering, halftone dot matrices, or stippled canvas/photography rather than stock illustrations or generic 3-card grids.
4. **Curated open-source typography system (strict role separation):** Use the curated SIL OFL font stack bundled in `fonts/` (auto-installed on macOS and Linux by `./install.sh` via `scripts/sync-fonts.py`) rather than generic display defaults like Instrument Serif or JetBrains Mono:
   - **Primary display & hero faces:**
     - **Funnel Display** (`Funnel Display` bundled in `fonts/funnel-display/`): **default primary face for general headers and heroes**, set with tight negative tracking (`letter-spacing: -0.07em`, acceptable range `-0.08em` to `-0.06em`).
     - **Redaction** (all 7 grades bundled in `fonts/redaction/`: `0`, `10`, `20`, `35`, `50`, `70`, `100`): secondary editorial/display face, favoring `Redaction 35`–`50` for expressive texture while keeping text legible. **Legibility ceiling:** grades above `50` (`70`, `100`) are mostly illegible — refrain from exceeding `50` unless intentional unreadability is genuinely necessary for the state. **Diegetic Grade-Shift Constraint:** Whenever Redaction is used, its degradation grade must be dynamically coupled to the content so it can shift by at least one grade step in **both directions** (clearer and more degraded) in response to a meaningful rise or fall in underlying state, integrity, fidelity, or progress. Never expose a direct control whose sole purpose is toggling or scrubbing the font grade; the shift must emerge naturally from a content-relevant change so the visual degradation or sharpening carries semantic meaning.
     - **Bagnard** (`fonts/bagnard/`, `@fontsource/bagnard`): raw carved display serif alternative.
   - **Technical, pixel, and schematic monospace:**
     - **Departure Mono** (`fonts/departure-mono/`): lo-fi pixel monospace at `11px` increments for callouts, badges, and telemetry.
     - **Geist Pixel** (`fonts/geist-pixel/`): pixel-grid accents, status pills, and schematic markers.
     - **Geist Mono** (`fonts/geist-mono/`): crisp technical monospace for specs, tables, and code.
   - **Optional / sparing accent faces (strict constraints):**
     - **Borges** (`fonts/borges/`, `letter-spacing: -0.08em` locked so glyphs stay connected): **optional** — never required, never inline with or behind readable text; use only as isolated page-margin or background decoration well clear of copy.
     - **Ribes** (`fonts/ribes/`, SIL OFL): use **sparingly** (short expressive accents/tags) — **never** as default readable body text.
   - **Normal body copy & subtext:** **Inter** (`fonts/inter/`) or **Poppins** (`fonts/poppins/`), or **Buenard** (`fonts/buenard/`, SIL OFL) when a readable serif body face is required.
5. **1px technical schematic overlays:** Use crisp `1px` orthogonal elbow callout leaders pointing from the centerpiece to real data points, quiet registration marks (`[x]`, dot matrices, compass/heading dials), and thin pill badges (`LIVE GRID`, `[ k-of-n ]`). Let content breathe directly on the matte ground with hairline dividers instead of boxing everything into rounded SaaS cards.

## Step 3: Write a Short Design Plan Before Coding

For any new page or major redesign, write a compact plan first (or record it in `DESIGN.md` / `PRODUCT.md` if the repo uses them):

1. **Subject, audience, and primary job:** One sentence on who uses this and what they must accomplish.
2. **Tokens:** Ground, ink, muted ink, hairline border, and optional single micro-accent in CSS custom properties, plus display + mono font roles.
3. **Focal point:** Name the single dithered/halftone visual or interactive element that carries the page's character.
4. **Stack choice:** Pick the default stack below unless an escape hatch clearly fits better.

## Step 4: Apply the Opinionated Stack

Use one clean default stack rather than mixing competing libraries:

- **Styling foundation:** Use **Tailwind CSS** with semantic CSS variables (`--bg`, `--ink`, `--muted`, `--accent`, `--hairline`). Escape hatch: use **daisyUI** for lightweight non-React / plain-HTML Tailwind apps that need instant semantic themes.
- **Core UI primitives:** Use **shadcn/ui** on top of **Radix UI Primitives** for accessible dialogs, popovers, menus, tabs, and keyboard focus management while owning the component code. Escape hatch: use **Mantine** for data-heavy enterprise apps with complex multi-step forms, date pickers, and dense tables where building from scratch is slow.
- **Interaction micro-primitives:** Use **Sonner** for stacked toast notifications, **Vaul** for mobile bottom-sheet drawers (instead of cramped modals on small viewports), and **cmdk** for `Cmd+K` command palettes in `Operate` surfaces.
- **Charts and dashboards:** Use **Recharts** for custom SVG charts and **Tremor** for fast, Tailwind-styled KPI cards, sparklines, and analytics blocks.
- **Icons:** Use **Tabler Icons** with a consistent stroke weight (`stroke={1.5}` or `1.75`) so icons match the fine hairline aesthetic.
- **Motion accents:** Use **Magic UI** sparingly (at most 1-2 focal accents on `Persuade` or `Experience` surfaces). Avoid animated beams, marquees, or glow effects on `Operate` or `Read` screens.
- **Component workshop:** Use **Storybook** when building reusable design-system components to verify `default`, `loading`, `empty`, `error`, `disabled`, dark/light, and mobile states in isolation.

## Step 5: Enforce the Anti-Slop Quality Floor

Avoid default AI templates unless the user explicitly asks for them:

- Skip unrequested purple-to-blue gradients, neon glow borders, cards nested inside cards, gray text on colored fills, identical 3-column icon-tile grids, and generic SaaS hero templates.
- Ensure every interactive screen meets a baseline quality floor without announcing it: responsive down to 390px mobile, 44px touch targets, visible keyboard focus rings, WCAG AA text contrast, semantic HTML headings (no skipped levels), and `prefers-reduced-motion` support.
- Handle real states: every data view needs `loading`, `empty`, and `error` states, and every form needs inline validation and clear disabled/submitting states.

## Step 6: Refine and Verify (Bounded Loop)

Use targeted refinement passes when iterating on existing UI:

- **Direction:** `bolder` (amplify safe layouts), `quieter` (tone down noisy UI), `distill` (cut unneeded elements), `typeset` (fix scale and hierarchy), `layout` (fix spacing rhythm).
- **Review and finish:** `critique` (UX hierarchy review), `audit` (accessibility, contrast, responsive, performance), `harden` (overflow, i18n, edge cases), `polish` (final alignment and micro-interaction pass).

Verify visually in a bounded pass:

1. Build the complete view first.
2. Render and inspect real screenshots at both desktop (1440px) and mobile (390px) viewports in one batched check.
3. Fix every visual, overflow, contrast, or alignment issue in one batch, confirm once, then stop. Do not run open-ended self-QA loops.

## Gotchas

- Never mix Mantine, daisyUI, and shadcn/ui in the same app; pick one primary component system and stick to it.
- Never replace Radix UI accessibility (focus traps, Escape handling, ARIA roles) with custom `div` click handlers.
- Keep film-grain overlays pointer-events-none and subtle (3-5% opacity) so text legibility and contrast stay crisp.
- Always check mobile drawers with Vaul at 390px so sticky footers, safe areas (`env(safe-area-inset-bottom)`), and `16px` input font sizes (preventing iOS Safari zoom) work cleanly.
