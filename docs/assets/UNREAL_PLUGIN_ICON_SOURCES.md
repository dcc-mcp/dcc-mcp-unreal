# Unreal plugin icon sources

The Plugin Browser loads `unreal/plugin/Resources/Icon128.png`. Its 128 × 128
PNG is rasterized from the [dark camera workflow SVG](dcc-buddy-unreal-icon-dark.svg)
with `@resvg/resvg-js` 2.6.2 and system fonts disabled. The rail, keyframe
and camera describe a Sequencer task. The [source record](dcc-buddy.source.json)
lists both SHA-256 digests and the original Artwork path.

## Previous artwork

- `dcc-mcp-unreal-plugin-icon-source.png`: generated with the built-in OpenAI
  ImageGen tool on 2026-07-31. The prompt requested a DCC-MCP navy, blue, cyan,
  and teal protocol-network base with no text, plug, or third-party trademark.
- Previous Plugin Browser icon: the generated base with a deterministic
  DCC-MCP `MCP` hexagon overlay, exported as the 128×128 PNG required by the
  Unreal Engine Plugin Browser.
- The installed Unreal Engine white circle-U asset was inspected as an
  authoritative composition reference, but is not embedded in the final icon.
  Epic-owned marks require the applicable trademark permission and must not be
  redrawn or combined into a third-party icon by default.

References:

- Epic plugin icon requirement:
  <https://dev.epicgames.com/documentation/en-us/unreal-engine/plugins-in-unreal-engine>
- Epic trademark and branding guidance:
  <https://www.unrealengine.com/branding>
- DCC-MCP website: <https://dcc-mcp.github.io/>
