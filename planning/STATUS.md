# Project status

The local lab includes SL-001 through SL-023 and SL-025 through SL-035. See the [roadmap](../ROADMAP.md) and [backlog](BACKLOG.md) for the next experiments. [SwarmLab v1.0.0](https://github.com/ossmanGR45/SwarmLab-OSS/releases/tag/v1.0.0) is the first public release.

## SL-024 release verification

The [release notes](../docs/releases/v1.0.0.md) map the four delivery gates to tests, measured results and documentation. The Windows x64 candidate checks used Python 3.14.6, uv 0.13.12, Node 24.22.3, npm 11.19.1 and Chrome 159.

- The [backend and frontend checks](../docs/TESTING.md) passed 285 backend tests, 34 frontend tests and eight browser tests. The POSIX-only pipe test skipped on Windows. The capacity smoke covered 100 ticks and 11 snapshots on both paths.
- The [packaging check](../scripts/package_smoke.py) reproduced two 100-tick runs, 101 snapshots per run, matching exports and a verified checkpoint after restore.
- The [reproduction procedure](../research/EVALUATION_V1.md#provenance-and-reproduction) verified all 30 held-out roots and replayed the prespecified eight cases on the separate study-v1 branch. The current lab verified the 73-tick [Decision Replay](../docs/demo/README.md).
- The project uses [Apache-2.0](../LICENSE). The owner approved the release with a [sole moderator](../CODE_OF_CONDUCT.md). [CI runs](https://github.com/ossmanGR45/SwarmLab-OSS/actions/workflows/ci.yml) cover Ubuntu and Windows.

## Village renderer verification

The Village and Grid views share [world geometry](../frontend/src/worldGeometry.ts). Tests covered stock levels 0 through 10. A browser check reopened a completed run, cycled two agents on one cell in both views and confirmed keyboard access at narrow widths. Independent review verified that the [art generator](../frontend/art/build_village.py) reproduced the sprite sheet with 512 distinct character tiles.
