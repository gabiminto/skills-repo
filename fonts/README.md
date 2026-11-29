# Bundled Open-Source Fonts (`fonts/`)

All fonts stored here are SIL Open Font License (OFL) typefaces used by `frontend-craft`.

Running `./install.sh` automatically symlinks (or copies with `--copy`) every `.otf` and `.ttf` file under `fonts/` into your OS font directory:

- **macOS:** `~/Library/Fonts/skills-hub/`
- **Linux:** `~/.local/share/fonts/skills-hub/` (and runs `fc-cache -f`)

Running `./install.sh --uninstall` cleanly removes the hub-managed `skills-hub/` font folder without touching any of your other installed fonts.

## Expected Family Folders

- `fonts/departure-mono/` — Departure Mono (technical/pixel mono)
- `fonts/geist-pixel/` — Geist Pixel (pixel display/schematic accents)
- `fonts/geist-mono/` — Geist Mono (technical monospace)
- `fonts/redaction/` — Redaction (all 7 grades: base 0, 10, 20, 35, 50, 70, 100; prefer the more degraded grades for display)
- `fonts/funnel-display/` — Funnel Display (tight-tracked `-0.08em` to `-0.06em` display)
- `fonts/bagnard/` — Bagnard (carved display serif)
- `fonts/borges/` — Borges (background texture only, locked at `-0.08em`)
- `fonts/magyar-nemzet/` — Magyar Nemzet (sparing archival accent only; never header/hero or body)
- `fonts/ribes/` — Ribes (sparing display accent only; never default body)
- `fonts/inter/` — Inter (body & subtext)
- `fonts/poppins/` — Poppins (body & subtext)
- `fonts/buenard/` — Buenard (readable serif body when required)
