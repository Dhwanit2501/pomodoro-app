# Asset credits and licensing status

- Python and native C source: copied from the user working project. No license or third-party copyright header was found in selected source during bounded local review. No license is assigned by publication. Public visibility is not general permission to reuse or redistribute; obtain permission from the owner.
- Preview PNGs: rendered offline from included procedural Sediment and Dune Eclipse artwork with synthetic states. Not photographs or hardware captures.
- Font: system-installed Liberation Sans Bold, used for rasterization, not bundled. Upstream credits and licensing: https://github.com/liberationfonts/liberation-fonts . Consult the license accompanying your installed version.
- Sound: existing WAVs are omitted because provenance was not established. scripts/make_chime.py creates a mathematical two-note sine cue without sampled audio. It differs from the installed sound.
- Pillow, dbus-fast, lapis_sdk and system components are external dependencies, not vendored. Their licenses remain with their distributions.

Review was limited to selected local source and asset/dependency references, not an exhaustive upstream audit or legal determination. Source comments were retained except an unrelated-app reference, a stale helper recommendation and the native build instruction.
