# DCC Buddy for Unreal Engine

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/dcc-buddy-unreal-dark.svg">
    <img src="docs/assets/dcc-mcp-unreal.svg" alt="DCC Buddy for Unreal Engine" width="600">
  </picture>
</p>

<!-- Badges -->
[![PyPI](https://img.shields.io/pypi/v/dcc-mcp-unreal)](https://pypi.org/project/dcc-mcp-unreal/)
[![Python](https://img.shields.io/pypi/pyversions/dcc-mcp-unreal)](https://pypi.org/project/dcc-mcp-unreal/)
[![License](https://img.shields.io/github/license/dcc-mcp/dcc-mcp-unreal)](LICENSE)

Open-source Unreal Engine adapter for the **DCC Model Context Protocol (MCP)**
ecosystem. It connects Unreal through an embedded Python server or a native
standalone sidecar, both built on
[dcc-mcp-core](https://github.com/dcc-mcp/dcc-mcp-core).

MCP-compatible agents (Claude Desktop, Cursor, OpenClaw, …) can use typed tools
to inspect scenes, author assets and Blueprints, control cinematics and effects,
and validate results through PIE and Unreal Automation.

<!-- dcc-mcp-agent-quickstart:start -->
## Use Unreal Engine with AI agents

Install the official DCC-MCP Agent Skill. Codex users can use the native plugin
marketplace:

```powershell
codex plugin marketplace add dcc-mcp/dcc-mcp-agent-plugins
codex plugin add dcc-mcp@dcc-mcp
```

For Claude Code, CodeBuddy, Cursor, Gemini CLI, and other supported agents, use
the [official installation guide](https://github.com/dcc-mcp/dcc-mcp-agent-plugins#install). Start Unreal Engine,
enable this adapter, and verify that the running instance is registered:

```powershell
dcc-mcp-cli list
```

Then ask your agent:

```text
Use dcc-mcp to inspect the current Unreal Engine project and level.
```

The list must include `dcc_type=unreal`. If it does not, follow the
[connection troubleshooting guide](https://github.com/dcc-mcp/dcc-mcp-agent-plugins#adapter-connection-troubleshooting).
<!-- dcc-mcp-agent-quickstart:end -->

## Overview

`dcc-mcp-unreal` follows the same architecture as
[dcc-mcp-maya](https://github.com/dcc-mcp/dcc-mcp-maya):

```
Agent (Claude / Cursor)
    │  dccmcp or MCP
    ▼
Shared gateway  →  Unreal MCP instance  ←  SkillCatalog
    │
    ▼
Embedded Python | native sidecar | optional Epic MCP bridge
    │
    ▼
Unreal main thread  →  Unreal Editor API / Toolset Registry
```

Each skill script is a standalone Python file that uses Unreal Engine's
`unreal` Python module. Scripts are discovered from `SKILL.md` plus sibling
`tools.yaml` metadata and exposed as MCP tools automatically.

---

## Why DCC Buddy when Unreal already has an official MCP?

MCP is a protocol, not a complete automation product. It standardizes how an
AI client discovers context and invokes tools; it does not decide which editor
operations exist, how extensions are packaged, how multiple DCC instances are
discovered, or how tools are routed and operated safely. This separation is a
core part of [MCP's extensible architecture](https://modelcontextprotocol.io/specification/2025-11-25#architecture).

Epic's [Unreal MCP](https://dev.epicgames.com/documentation/unreal-engine/unreal-mcp-in-unreal-editor)
is valuable: it is an engine-native, experimental MCP server in Unreal Engine
5.8+, and its Toolset Registry lets teams add Python and C++ tools. DCC Buddy is
not a competing wire protocol or a fork of that server. It is the broader,
open-source control and extension layer around Unreal and the rest of a DCC
pipeline.

| Capability | Epic Unreal MCP | DCC Buddy for Unreal Engine |
| --- | --- | --- |
| Primary role | Expose one Unreal instance through MCP | Discover, extend, and operate Unreal through the shared DCC Buddy ecosystem |
| Engine coverage | Experimental in Unreal Engine 5.8+ | Capability-gated support from Unreal Engine 4.18+, including Python, standalone sidecar, UE 5.9 Canvas, and official MCP composition |
| Extension model | Unreal Toolset Registry with Python or C++ toolsets | Portable `SKILL.md` + `tools.yaml` packages, built-in and external skill paths, plus the Epic Toolset Registry bridge |
| Discovery and routing | Clients connect to the editor's local endpoint | Progressive search/load/call, stable gateway routing, CLI access, and multiple live-instance discovery |
| Execution contract | Unreal-native tool schemas and game-thread execution | Typed schemas plus affinity, timeout, read-only, destructive, and idempotency metadata |
| Pipeline scope | Unreal Engine | The same gateway and skill contract across Unreal and other DCC adapters, while preserving Epic's native toolsets and Resources |

On Unreal Engine 5.8+, DCC Buddy can discover and call the installed Epic
endpoint through the `unreal-official-mcp` skill while preserving Epic's tool
names and schemas. On UE 5.9 it also forwards the official tool-search
meta-tools and MCP Resources. It does not copy or redistribute Epic's
`NoRedist` plugin.
The resulting capability set is therefore:

> **DCC Buddy native skills + optional Epic toolsets + shared gateway/CLI +
> cross-DCC integrations.**

That is why DCC Buddy has a larger system-level capability surface. "Larger"
does not mean every DCC Buddy tool is better than its engine-native equivalent;
it means you keep the official tools where they are strongest and gain the
version reach, extension packaging, routing, and pipeline composition around
them.

---

## UE 5.9 native MCP and Unreal Canvas compatibility

`dcc-mcp-unreal` is fully interoperable with Epic's native Unreal MCP. It is
an additive adapter that keeps the official endpoint, toolset names, input
schemas, output payloads, game-thread execution model, and MCP Resources
available through the shared DCC Buddy gateway. The adapter does not replace,
disable, copy, or redistribute Epic's engine plugins.

On UE 5.9, the official endpoint can expose All Toolsets, Blueprint and editor
actions, MVVM, Slate inspection, performance, files, scene capture, console,
Texture Graph, widget animation, Fab search, Sequencer, Semantic Search,
Knowledge Base, MCP Client, and any other toolsets registered by the installed
engine build. DCC Buddy discovers these capabilities at runtime instead of
maintaining a stale allow-list.

Unreal Canvas remains native when the UE 5.9 Canvas Bridge is installed. The
`unreal-canvas` skill detects Canvas Bridge, Canvas Graph, Spatial Annotations,
All Toolsets, Toolset Registry, Python, and Unreal MCP. It also provides typed
Action-card Graph contracts and generation-to-import workflows that can be
used from the Canvas agent or through the regular DCC Buddy endpoint.

Before preparing an authorized UE 5.9 project, verify that the intended Editor
and project own the loopback listener, confirm the exact configured port, and
confirm the effective bind address is loopback. Pass that verified port to the
setup call below. The command enables installed Epic plugins and writes the
autostart settings. It returns `restart_required` and does not start or restart
the server.

```powershell
dccmcp call unreal_official_mcp__prepare_official_mcp --json '{"server_port":8000,"include_all_toolsets":true,"include_canvas_bridge":true,"include_spatial_annotations":true}'
```

After an authorized restart, verify the actual listener address, port, owning
Editor/project, and official MCP status. The Canvas server build, local AI
models, provider keys, and agent sign-in remain managed by Unreal Canvas. Open
**Tools → Unreal Canvas**, complete its health check, then use
`dccmcp call` or the Unreal Assistant with the same editor instance.

## Showcase

### Reference-to-DCC showcase

We used the [`reference-to-dcc` skill](skills/reference-to-dcc/SKILL.md) to
read the source frame timestamps and compare fixed-camera renders from
Unreal Engine 5.7.4 and Blender 5.1.1. The preview shows the opening four
strikes, with editable blade ribbons, traveling discharge, residual
particles, and impact flashes driven by the same timing.

![Opening four sword strikes rendered side by side in Unreal Engine and Blender](docs/images/reference-to-dcc-showcase.webp)

The source is Sohan Dilusha’s *Cyberpunk Slashes VFX*.
[Portfolio and breakdown](https://zoinn.artstation.com/projects/Overd6) ·
[Complete sword slash sequence (MP4)](https://cdn.artstation.com/p/video_sources/002/879/936/slash-for-artstation.mp4)

```bash
dccmcp marketplace install reference-to-dcc --dcc unreal
dccmcp marketplace install reference-to-dcc --dcc blender
```


### Blender → Unreal LookDev & CUA Swarm Showcase

Combine `dcc-mcp-unreal` with `dcc-mcp-blender` and [`dcc-cua`](https://github.com/dcc-mcp/dcc-cua)
for an end-to-end cross-DCC asset pipeline—procedurally modeling a beveled PBR hero prop in
**Blender 5.1.1**, exporting FBX, importing into **Unreal Engine 5.7.4**, building a 3-point PBR
LookDev studio, authoring a Level Sequence turntable, capturing frames with an in-process
`SceneCapture2D` probe, and driving compiled Slate UI via the C++ Named Pipe probe with Voxy
Swarm Cursors:

![Blender 5.1.1 procedural prop to Unreal Engine 5.7.4 PBR LookDev with dcc-cua Swarm Cursors](docs/images/blender-to-ue-lookdev-cua-showcase.webp)

| Pipeline Stage | Engine / Tool | Measured Time | Notes |
| :--- | :--- | ---: | :--- |
| Procedural Hero Prop (12 beveled PBR parts) | Blender 5.1.1 (`bpy`) | **33 ms** | Zero vision tokens |
| FBX Export (`arcane_lantern.fbx`, 127 KB) | Blender 5.1.1 | **31 ms** | Unit-scaled for UE |
| New LookDev Level + FBX Import + 3-Point Lights | Unreal Engine 5.7.4 | **906 ms** | Automated material slot binding |
| 120-Frame Level Sequence Turntable Keying | Unreal Engine 5.7.4 | **2.3 ms** | Time to author keys only; the sequence is not used for rendering |
| 16-Frame Turntable Capture | Unreal Engine 5.7.4 | **767 ms** | `set_actor_rotation` + `SceneCapture2D`, not Sequencer output |
| Compiled Slate UI Snapshot (130–151 controls) | `FDccMcpCuaPipeServer` | **1.4–5.6 ms** | Range over repeated runs on UE 5.7.4 |

All timings above were measured on UE 5.7.4; they are illustrations, not cross-version benchmarks.
The 0–120 frame Level Sequence is authored for editing/preview only—the 16 captured frames are
produced by rotating the actor in code and grabbing an in-process `SceneCapture2D`. The Slate UI
snapshot range of **1.4–5.6 ms** is used consistently here and in the section below; the earlier
`1.4–3.9 ms` figure was a narrower sub-sample of the same operation.

Runnable pipeline scripts:
[`examples/blender_to_ue_lookdev/blender_model_prop.py`](examples/blender_to_ue_lookdev/blender_model_prop.py) ·
[`examples/blender_to_ue_lookdev/ue_lookdev_turntable.py`](examples/blender_to_ue_lookdev/ue_lookdev_turntable.py)

Both scripts write artifacts to a portable `showcase_out/` directory next to the scripts by
default; set `SHOWCASE_OUT_DIR` to override it. The UE script reads the FBX from the same
directory, so point both scripts at the same location.


### Cross-Version C++ Slate Named Pipe CUA Probe (UE 4.18 – UE 5.9)

`DccMcpUnreal` embeds a constrained, zero-external-dependency C++ Slate Named Pipe server
(`FDccMcpCuaPipeServer`, protocol `dcc-cua.ue-probe.v1`) that starts automatically with the
plugin across **UE 4.18, 4.26, 5.5, 5.7, 5.8, and 5.9**—including legacy **UE 4.18** builds
that have neither `PythonScriptPlugin` nor OS UIA accessibility trees:

- **Local-only security boundary**: listens on `\\.\pipe\dcc-cua-ue-<pid>` with
  `PIPE_REJECT_REMOTE_CLIENTS`, per-PID session token discovery receipts under
  `%LOCALAPPDATA%\dcc-cua\ue-probes\ue-<pid>.json`, bounded `max_nodes`, one-shot
  `snapshot_id` + `ref` consumption, and strict input-value redaction (never reads text box
  values; blocks password controls with `trusted_human_required`).
- **Compiled Slate UI speed & reliability**: traverses `FSlateApplication::GetInteractiveTopLevelWindows()`
  on the Game Thread in **1.4–5.6 ms** (measured on UE 5.7.4; exposing 130–151 interactive Slate
  controls where external Windows UIA sees **0** on UE 4.18), dispatches `click` / `type` in-process
  without stealing physical cursor focus, and continues working even across non-interactive or
  locked Windows desktop sessions. The UE 4.18–5.9 claim covers the C++ probe's compatibility,
  not per-version latency measurements.
- **Efficiency vs. traditional Vision CUA**: on a bilingual (`en` / `zh-Hans`) New Level + Actor +
  7-keyframe Sequencer workflow, end-to-end execution drops from **45–120 s** and
  **28,000–65,000 vision tokens** down to **0.37–0.57 s** and **~100–800 JSON tokens**
  (**80×–200× faster, 96%–99% token reduction**).
- **Environment controls**: set `DCC_MCP_CUA_PIPE_DISABLE=1` to opt out, or override
  `DCC_MCP_CUA_PIPE_NAME` / `DCC_MCP_CUA_PIPE_TOKEN` for custom harnesses.

## Agent workflow

AI agents can use `dccmcp` for discovery and calls; the default local
profile may call an instance directly, while gateway routing is available.
IDE users may use the MCP endpoint. Prefer typed skills and tools over raw scripts.

### Install or update the CLI

`dccmcp` is the standard control path for every shell-capable agent. The
`dcc-mcp-cli` executable remains a compatibility alias, so its presence does not
mean the current CLI is installed. If `dccmcp` is missing, obtain the user's
consent before installing the latest official release:

```bash
# Linux/macOS
curl -fL https://raw.githubusercontent.com/dcc-mcp/dcc-mcp-cli/main/scripts/install-cli.sh -o install-cli.sh
sh ./install-cli.sh
```

```powershell
# Windows PowerShell
Invoke-WebRequest https://raw.githubusercontent.com/dcc-mcp/dcc-mcp-cli/main/scripts/install-cli.ps1 -OutFile .\install-cli.ps1
.\install-cli.ps1
```

Keep an official build current through the release manifest:

```bash
dccmcp update check
dccmcp update apply
```

The explicit `check` and `apply` forms stage a verified build for the next
launch. This does not update a running `dcc-mcp-server`; update that server in
its own environment.

```bash
dccmcp dcc-types
dccmcp list
dccmcp search --query "<task>" --dcc-type unreal
dccmcp describe <tool-slug>
dccmcp call <tool-slug> --json '{"key":"value"}'
```

`dcc-types` reports release-catalog support; `list` reports live sessions. If a
search returns a `next_step`, follow it to load a skill, describe the tool, or
call it as directed; a tool in an inactive progressive skill can also be loaded
with `dccmcp load-skill <skill-name> --dcc-type unreal`. For post-task
improvement, route task calls with `--require-gateway --agent-session-id <task-id>`
and query `dccmcp stats --range 24h --session-id <task-id>`; direct local MCP
calls are not included in gateway statistics. Pass the bounded evidence to the
`review_skill_improvement` prompt from `dcc-mcp-skills-creator`.

`dcc-mcp-cli` remains a compatibility alias for existing scripts; new
installations and documentation use `dccmcp`.

---

<!-- dcc-mcp-coverage-pointer:start -->
<!-- Generated from dcc-mcp-catalog.yml by scripts/generate_adapter_pointer.py in dcc-mcp/dcc-mcp-core. Do not edit by hand. -->
## Part of the DCC Buddy host matrix

**dcc-mcp-unreal** — Unreal Engine plugin and adapter for DCC Buddy.

It is one of **49 host adapters** in the DCC Buddy catalog. Every adapter speaks the
same MCP protocol and builds on the same core runtime contract; each one exposes the
tools its own host needs on top of that.

- [All host adapters and install metadata](https://dcc-mcp.github.io/ecosystem)
- [Host matrix on the core README](https://github.com/dcc-mcp/dcc-mcp-core#readme)
- [Showcase](https://dcc-mcp.github.io/showcase)

This block is generated from the catalog entry in
[`dcc-mcp-catalog.yml`](https://github.com/dcc-mcp/dcc-mcp-core/blob/main/dcc-mcp-catalog.yml).
Re-run the generator after changing the catalog.
<!-- dcc-mcp-coverage-pointer:end -->

## Features

- **Skills-First workflow** — drop a `SKILL.md` + `scripts/` directory anywhere
  and it becomes MCP tools automatically
- **Zero boilerplate** — use `@skill_entry`, `unreal_success()`, `unreal_error()`
  helpers identical in spirit to `dcc-mcp-maya`'s `@with_maya`, `maya_success()`
- **Broad typed coverage** — actors, assets, Blueprints, levels, materials,
  cinematics, Niagara, MetaSound, Chaos, Fab, PIE, automation, and packaging
- **Cross-version runtime** — embedded Python where available and a native
  standalone sidecar for legacy or Pythonless engines
- **Progressive discovery** — search, load, and call only the skills needed for
  the task through the shared gateway and CLI
- **Contract-aware execution** — schemas declare thread affinity, timeouts,
  mutability, destructiveness, and idempotency
- **Official MCP composition** — bridge installed UE 5.8+ Epic toolsets and
  MCP Resources without copying or redistributing Epic's plugin
- **UE 5.9 Canvas integration** — detect and prepare the native Canvas Bridge,
  Canvas Graph, Spatial Annotations, All Toolsets, and Toolset Registry paths

---

## Requirements

| Requirement | Version |
|-------------|---------|
| Unreal Engine | 4.18+ (capability-gated) |
| Unreal Python Editor Script Plugin | optional; required for in-editor Python skills |
| Python | 3.9+ for Python skills; optional for the native sidecar path |
| dcc-mcp-core | >= 0.22.2, < 0.23.0 |

`dcc-mcp-core` keeps its own Python 3.7+ compatibility floor; this adapter's
Python skills require 3.9+ because of the Unreal Engine embedded interpreter.

See the [Unreal version compatibility contract](docs/unreal-version-compatibility.md)
for native-only, Python-enabled, UE 5.8 official-MCP, and UE 5.9 Canvas
integration tiers.

### Enable the Python Plugin

1. Open your Unreal Engine project
2. **Edit → Plugins → search "Python"**
3. Enable **"Python Editor Script Plugin"**
4. Restart the editor

---

## Installation

The standard path for agents is the official `dccmcp` CLI together with the
`dcc-mcp` Agent Skill, as shown in
[Use Unreal Engine with AI agents](#use-unreal-engine-with-ai-agents). Start
Unreal Engine with this adapter enabled, then confirm an `unreal` instance
appears in `dccmcp list`. The CLI resolves and installs the adapter from the
release catalog, so you do not need to manage the wheel by hand.

📖 **[Agent-first install, verify, upgrade, and uninstall](install.md)** — the
standard lifecycle contract. The
**[extended installation guide](docs/installation.md)** covers uplugin
deployment, GitHub Releases, the UE 4.18–5.9+ matrix, agent-oriented paths,
environment variables, and troubleshooting.

### Direct wheel install (standalone supplement)

For a standalone service deployment, or an environment where the CLI is not
available, the published wheel can be installed directly. This path is a
host-side supplement for manual Python-enabled setups; it is not the default
agent workflow.

No system Python (Windows native sidecar):

```powershell
Invoke-WebRequest https://raw.githubusercontent.com/dcc-mcp/dcc-mcp-unreal/v0.3.0/scripts/install-standalone.ps1 -OutFile install-standalone.ps1
.\install-standalone.ps1 -Version v0.3.0
```

For Python-enabled engines, pick the one-liner for your engine version:

```powershell
# UE 5.5 / 5.4 / 5.3 (Python 3.11)
& "C:\Program Files\Epic Games\UE_5.5\Engine\Binaries\ThirdParty\Python3\Win64\python.exe" -m pip install dcc-mcp-unreal "dcc-mcp-core>=0.22.2,<0.23.0"

# UE versions whose embedded Python is older than 3.9 use the standalone
# sidecar command above instead of pip installation.
```

Enable the **Python Editor Script Plugin** in Unreal Editor (**Edit → Plugins → "Python"**), restart, and you're ready.

### Uplugin (from GitHub Releases)

Download the matching `DccMcpUnreal-<version>-ue<engine>-win64.zip` from
[Releases](https://github.com/dcc-mcp/dcc-mcp-unreal/releases), extract it into
`<project>/Plugins/DccMcpUnreal/`, and enable the plugin in Unreal Editor.

### Development Install

```bash
git clone https://github.com/dcc-mcp/dcc-mcp-unreal
cd dcc-mcp-unreal
pip install -e ".[dev]"
```

### Build Plugin Package

```powershell
$env:UE_ROOT = "C:\Program Files\Epic Games\UE_5.7"
vx just package          # Output: dist/DccMcpUnreal/
vx just deploy "C:\Path\To\MyUnrealProject"
```

See the [installation guide](docs/installation.md) for build-from-source,
UE version matrix, and agent-oriented automation paths.

---

## Quick Start

Open Unreal Engine's **Output Log** → **Python** console (or use the Python
Script Plugin terminal):

```python
import dcc_mcp_unreal

# Start on an OS-assigned instance port
handle = dcc_mcp_unreal.start_server()
print(handle.mcp_url())

# Connect your MCP agent to the URL above.
# When done:
handle.shutdown()
```

Agents normally connect to the stable gateway at `http://127.0.0.1:9765/mcp`.
Use `dccmcp list` when a direct instance URL is needed.

### Representative built-in tools

| Tool name | Description |
|-----------|-------------|
| `unreal_actors__list_actors` | List all actors in the current level |
| `unreal_actors__spawn_actor` | Spawn an actor by class at a world position |
| `unreal_automation__mcp_self_check` | Validate the active MCP server without restarting it |
| `unreal_automation__list_automation_tests` | List native Unreal Automation tests |
| `unreal_automation__queue_automation_tests` | Queue native Unreal Automation tests from MCP |
| `unreal_fab_assets__prepare_free_asset_acquisition` | Prepare a license- and visual-gated Fab acquisition plan for the official UI workflow |
| `unreal_canvas__inspect_canvas_support` | Detect native UE 5.9 Canvas plugins, runtime enablement, and Canvas capabilities |
| `unreal_canvas__prepare_hyper3d_canvas_workflow` | Prepare a typed Canvas Action-card Graph for generation, import, DCC Buddy actions, and rendering |
| `unreal_official_mcp__official_mcp_bridge` | Discover and call an installed UE 5.8+ Epic MCP endpoint, toolsets, and Resources without redistributing it |

---

## Skill Authoring Guide

Skills are directories containing a `SKILL.md` metadata file and a `scripts/`
subdirectory with Python files.

### Directory layout

```
my-unreal-skill/
├── SKILL.md
└── scripts/
    ├── my_tool.py
    └── another_tool.py
```

### SKILL.md format

```yaml
---
name: my-unreal-skill
description: "What this skill does"
license: "MIT"
allowed-tools: Bash Read
metadata:
  dcc-mcp:
    dcc: unreal
    version: "1.0.0"
    layer: domain
    tags: "unreal, my-tag"
    tools: tools.yaml
---
```

Declare MCP tools in a sibling `tools.yaml`:

```yaml
tools:
  - name: my_tool
    description: Do something in the Unreal Editor.
    source_file: scripts/my_tool.py
    execution: sync
    affinity: main
    enforce_thread_affinity: false
    read_only: false
    destructive: false
    idempotent: false
    input_schema:
      type: object
      properties:
        param:
          type: string
```

### Script pattern (recommended)

```python
"""Short description of what this script does."""
from __future__ import annotations

from dcc_mcp_core.skill import skill_entry, skill_success


@skill_entry
def my_tool(param: str = "default", **kwargs) -> dict:
    """Do something in Unreal Engine.

    Args:
        param: Description of param.
    """
    import unreal  # imported inside — @skill_entry catches ImportError automatically

    # ... do work using unreal module ...
    result_value = f"processed {param}"

    return skill_success(
        f"Completed: {result_value}",
        prompt="Verify the result in the Unreal Editor viewport.",
        result=result_value,
    )


def main(**kwargs) -> dict:
    """Entry point; delegates to my_tool."""
    return my_tool(**kwargs)


if __name__ == "__main__":
    from dcc_mcp_core.skill import run_main
    run_main(main)
```

### Error handling

```python
from dcc_mcp_unreal.api import unreal_success, unreal_error, unreal_from_exception

def risky_operation(asset_path: str = "/Game/MyAsset", **kwargs) -> dict:
    try:
        import unreal
        asset = unreal.load_asset(asset_path)
        if asset is None:
            return unreal_error(
                f"Asset not found: {asset_path}",
                f"unreal.load_asset returned None for '{asset_path}'",
                prompt="Check the asset path in the Content Browser.",
                possible_solutions=[
                    "Verify the asset exists at the given path",
                    "Use the Content Browser to find the correct path",
                ],
            )
        # ... process asset ...
        return unreal_success("Asset processed", asset_path=asset_path)
    except ImportError:
        return unreal_error("Unreal Engine not available", "ImportError: unreal module not found")
    except Exception as exc:
        return unreal_from_exception(exc, f"Failed to process {asset_path}")
```

### Loading custom skills

```python
import dcc_mcp_unreal

handle = dcc_mcp_unreal.start_server(
    extra_skill_paths=["/my/studio/unreal-skills", "/shared/pipeline/skills"],
)
```

Or use the environment variable:

```bash
set DCC_MCP_UNREAL_SKILL_PATHS=C:\my\studio\unreal-skills;C:\shared\skills
```

For trusted embedded-host bootstrap, see [owner-selected UI Control runtime](docs/owned-ui-control.md)
to connect Core's typed native-pixels runtime option without changing shared Host defaults.

### Verifying mutation effects

Calling an Unreal event only proves that dispatch was accepted. Project-local
mutation and recovery tools should capture the same bounded scalar fields
before and after the call, then use `verified_effect_result` so `success` means
the requested effect was observed:

```python
from dcc_mcp_unreal import verified_effect_result

return verified_effect_result(
    operation="advance encounter",
    before=before_state,
    after=after_state,
    required_fields=("encounter_index", "remaining_enemy_count"),
)
```

If every required field is unchanged, the result is `success: false` with
`error_code: postcondition_not_met`. Missing observations also fail closed with
`error_code: postcondition_unobservable`. Do not automatically retry a
`postcondition_not_met` result unless a newly observed precondition changes.
For asynchronous effects, poll the named operation to a terminal state before
capturing `after_state`.

---

## Architecture Overview

```
dcc-mcp-core        protocol, gateway, discovery, and dispatch
    └── dcc-mcp-unreal
        ├── Unreal plugin and lifecycle
        ├── Python and native host bridges
        ├── Built-in and external skills
        └── Optional Epic Unreal MCP bridge
```

`dcc-mcp-core` owns the shared MCP and routing contracts. `dcc-mcp-unreal`
owns Unreal lifecycle integration, main-thread dispatch, compatibility gates,
skill packages, and structured Unreal results.

---

## Contributing

1. Fork the repository
2. Create a feature branch: `git checkout -b feat/my-skill`
3. Add your skill under `src/dcc_mcp_unreal/skills/`
4. Add tests under `tests/`
5. Run `vx just check`
6. Open a Pull Request

---

## License

MIT — see [LICENSE](LICENSE), [NOTICE](NOTICE), and [TRADEMARKS.md](TRADEMARKS.md).

---

## Related Projects

| Project | Description |
|---------|-------------|
| [dcc-mcp-core](https://github.com/dcc-mcp/dcc-mcp-core) | Core MCP infrastructure (Rust + PyO3) |
| [DCC Buddy organization](https://github.com/dcc-mcp) | DCC adapters, shared tools, and extension ecosystem |
