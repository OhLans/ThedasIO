# DAO hair export

Open the **ThedasIO** sidebar in the 3D Viewport, expand **Export**, then **Hair Export**. Work on a copy and export to a separate directory. Keep an unedited donor and the fitted master for visual comparison.

## Before editing

- Clear **Weld seams on next import** to keep coincident MSH vertex rows separate. This is the same setting as **Weld seams** under Import. It affects subsequent imports of all meshes. It cannot separate cards that already share a row in the file.
- Leave **Keep hair normals and tangents** off when editing normals or reshaping the style substantially. Enable it for small positional refits when the original shading should stay intact. It ignores custom normal edits and keeps the existing normal, tangent and binormal channels for all exported chunks containing `Hair` in the chunk name, case-insensitive. It requires reusable source rows. A full topology rebuild computes fresh frames.

## Preview opacity

Newly built materials feed opacity directly to Cycles Alpha and invert it for EEVEE Transparency. Packed hair uses blue for opacity. Ordinary transparent diffuse maps use alpha. The old preview could reverse the visible and transparent areas in Cycles. Import a fresh copy to get the updated nodes. Existing saved materials and source textures are unchanged.

## Check the active UV map

**Check FP16 UVs** simulates writing the active map in DAO file coordinates, including the vertical flip before conversion to half precision. It checks the original mesh before modifiers. **Check Model** also reports these risks for the evaluated mesh on UV layers actually declared as half precision.

| Report | Meaning |
| --- | --- |
| Already flat | The triangle has zero UV area before packing. Look at the donor for its intended mapping. |
| Invalid | A coordinate or its packed value is non-finite. |
| Collapsed | A nonzero UV triangle loses its area during packing. |
| Flipped | Packing reverses the winding of a UV triangle. Mirrored islands are fine if they keep their original orientation. |

**Select risky faces** replaces the selection with the visible affected polygons in Edit Mode. Counts are per triangle. A polygon may contain several triangles.

**Repair selected faces** in Edit Mode or **Repair rounding on mesh** in Object Mode is optional and undoable. Export never runs a repair automatically. It tries a one-step change in one component of one or two UV corners. Corners sharing a vertex and UV move together. Changes must stay in the same texture tile and preserve the original orientation of every incident triangle before and after packing. A selection boundary can prevent a repair. Inspect the adjacent faces before expanding the selection.

Existing flat UVs, invalid values and unresolved flips need manual review. A packed file alone cannot recover the original orientation of a triangle that has already flipped. Use the higher-precision source when possible. Inspect texture continuity, strand direction and alpha at the tips after editing.

## Check the file on disk

1. Set **Export to** and use the normal export command. The exporter keeps Blender's face order. It does not choose an alpha sorting order for you.
2. With the imported chunk active in Object Mode, click **Compare exported MSH**. This reads the corresponding file from the export directory, using the last export name. Run it on each chunk of interest.
3. For triangulated meshes, the check compares positions and UVs in face and corner order with the evaluated mesh at the file's UV precision. It tolerates a different vertex numbering. A mismatch can indicate a stale file, a changed pose or a real export difference. Identical overlapping faces with the same positions and UVs are indistinguishable by this check.

When only the face order changes, the exporter can rewrite just the indices. It uses UVs to distinguish welded cards where possible. If the mapping is ambiguous or topology changes, the normal rebuild path may be required. A new UV seam can add a row for a changed corner without splitting every triangle.

These checks do not validate materials, skinning, shading or alpha blending. Compare the exported style at multiple angles and tints in the DAO Toolset and in game before release.
