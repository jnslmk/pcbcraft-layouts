# pcbcraft-layouts

Editable PCB schematics and layouts made with [PCBCraft](https://github.com/tangency-labs/pcbcraft).

## Layout

```text
boards/           native PCBCraft projects, grouped by board family
exports/          generated Gerbers, drills, BOM, CPL, and renders (ignored)
docs/             general workflow documentation and research
.agents/skills/   project-local PCBCraft review and verification skills
```

Use `boards/<snake_case_board>/` for a board or board family. Keep the authoritative native PCBCraft project folder (or `.pc` archive) there, along with a board `README.md` describing its purpose, architecture, power budget, stackup, mechanical interfaces, open decisions, and verification baseline. Add repeatable generator, routing, or geometry scripts alongside a board only when needed.

## Boards

*(No boards tracked yet — add new designs under `boards/<snake_case_board>/`.)*

Write generated manufacturing outputs (Gerber X2/X3 ZIPs, Excellon drills, BOM/CPL files, 3D renders) to `exports/<board>/`. Retain editable source. Temporary screenshots, rehearsal copies, and checkpoints belong in ignored `.codex-tmp/<task>/`, created when needed.

## Working with an agent

[AGENTS.md](AGENTS.md) defines the layout, verification, and delivery workflow. Project-local skills live in `.agents/skills/`: [.agents/skills/pcbcraft-design-review/SKILL.md](.agents/skills/pcbcraft-design-review/SKILL.md) for PCB hardware/layout/DFM verification and [.agents/skills/firmware-review/SKILL.md](.agents/skills/firmware-review/SKILL.md) for firmware creation and review. Clients with project skill discovery load `.agents/skills/` directly; see [.agents/README.md](.agents/README.md) for details.

For a visible desktop connection with PCBCraft, launch the editor with a private connection file:

```sh
pcbcraft --live-mcp-connection-file "$MCP_CONNECTION" /absolute/path/to/board/project
```

Configure your external MCP client to bridge to that window:

```sh
pcbcraft-cli mcp --connection-file "$MCP_CONNECTION"
```

Alternatively, enable the bridge from the open desktop window via **Help (?) → Connect AI assistants… → Enable local connection** and connect with `pcbcraft-cli mcp --connect PORT --token-file FILE`.

For headless inspection or read-only audits without opening the desktop app:

```sh
pcbcraft-cli mcp --read-only --project /absolute/path/to/board/project
```

An editable headless session (without `--read-only`) can save back to its `--project` with `file.save`. See [docs/pcbcraft-workflow.md](docs/pcbcraft-workflow.md) for stackup requirements, verification commands, and known gotchas. These instructions target `pcbcraft-cli 0.3.0`.
