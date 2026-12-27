<p align="center">
  <img src="assets/logo_small.png" alt="Logo" />
</p>

# Overview

**ThedasIO** is a Blender 5.2+ extension that imports Dragon Age: Origins and Dragon Age II models (`.msh` meshes, `.mmh` hierarchies) with their textures, materials, armature and skin weights, and exports every loaded resource back out as standalone files. It provides an interface for unpacking supported files directly from the installation.

![blender screenshot](assets/screenshot_blender.png)

## DAO hair export beta

This branch adds [Hair Export](docs/modders/hair-export.md) below **ThedasIO → Export**. It preserves face order and individual UV corner edits, checks half-precision rounding, and compares the active chunk with the exported MSH. The new controls were tested in Blender 5.3.1 in background mode. The packaged wheels target Windows x64.

## What it does

- **Import** from either game's asset database (scans `.rim`/`.erf` packages, including encrypted DLC archives and the AddIns folder) or from a file on disk. Pulls in the sibling `.msh`, `.mao` and textures automatically (this functionality works only for `.mmh` files). Large result lists are paged (1000 per page).
- **Materials** are rebuilt from the MAO's channel packing into a Specular BSDF, with a "DAO Tint" node
  group per side driven by `.tnt` values.
- **Collision** (`.phy`, experimental, opt-in): proxy shapes on their bones for moving/resizing, plus adding capsules.
- **Animation** (`.ani`): play a clip on the imported armature, edit keys, export back; untouched channels stay byte-identical.
- **Editing** works normally in the viewport: pose bones, vertex weights, UVs, textures. Textures are unpacked to a `thedas_io_textures/` folder beside the `.blend`, so they can be edited in an external program and reloaded.
- **Bone Map** (Object Properties) maps new or renamed vertex groups to bones, with search and optional raw bone-index assignment for custom meshes.
- **Export** writes each loaded resource to a folder you pick. Untouched files come out byte-identical to the source; edited ones are re-encoded.

## How do I do anything

Documentation about the usage from the modder's perspective is available in [docs/modders/index.md](docs/modders/index.md).

## Install

For this branch, install the packaged extension ZIP using **Edit → Preferences → Add-ons → Install from Disk**. The GitHub source archive lacks the packaged dependencies. This build shares the original extension ID, so keep the previous ZIP handy if you want to switch back.

To build it locally, run `python tools/deploy.py --package ThedasIO-Hair-Export.zip` from the repository root. The [upstream releases](https://github.com/Reyuu/ThedasIO/releases) are separate builds.

If you encounter problems with installation, be sure to check [Blender's documentation](https://docs.blender.org/manual/en/latest/editors/preferences/extensions.html) about extensions first before creating an issue.

## Contributing

See [CONTRIBUTING.md](docs/CONTRIBUTING.md) for more information.

## Development

See [DEV_WORKFLOW.md](docs/DEV_WORKFLOW.md) for more information.
