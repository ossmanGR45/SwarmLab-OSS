# Decision Intelligence

[Watch the 42-second comparison](head-to-head.mp4) · [Captions](head-to-head.srt) · [Run the example](../../README.md#try-a-head-to-head-run)

The maps come from the local Village comparison viewer with seed 42, ten agents and a 12 × 12 world. Titles, energy readouts and timing are editorial overlays. Each map shows the settled state after its labeled zero-based tick. The white square follows Agent 0.

- **0–16 s** · Compare Wait and Move north at tick zero, then follow the two paths.
- **16–30 s** · Rewind to the recorded rule, legal choices, energy and reward. Rest was unavailable at full energy.
- **30–42 s** · Random reaches extinction at tick 56. Its map stays there while Rule-based continues to tick 99. This single example cannot establish causation.

# Inside Agent 6’s last decision

[Watch the video](agent-6.mp4) · [Read the captions](agent-6.srt) · [Download the offline viewer](decision-replay.zip) · [Reproduce the decision](../../README.md#reproduce-the-decision)

The walkthrough uses the frozen scarcity run for seed `11557885522336586308`. The village clips come from the [reconstructed recording](../../research/decision_replay.py). The enlarged text, rankings and study charts are editorial overlays. Ticks are zero-based. Maps show outcomes, while energy labeled “before” or “start” comes from the decision input.

| Video time | What to check |
| --- | --- |
| 0–8 s | Agent 6 starts tick 52 with one energy and one food. Rewind to the move east at 32 and harvest at 33. |
| 8–18 s | At tick 34, Rest ranks above Move west and Eat. From ticks 34 through 52, the encoded observation stays on row 35. The energy display shows the 1–25 bucket. |
| 18–22 s | Rest adds one energy and metabolism uses two. The final tick ends at zero. |
| 22–33 s | Each policy starts with 300 agents across 30 matched seeds. The chart counts survivors after each completed tick, including zero after extinction. Each column in the final comparison represents one seed. |
| 33–39 s | Open the [encoder](../../backend/src/swarmlab/simulation/q_learning.py#L29-L47) or try the [first test](../../CONTRIBUTING.md#your-first-contribution). |

This case illustrates a policy decision. It cannot establish why the table learned those values. The [prespecified comparison](../../research/EVALUATION_PROTOCOL_V1.md) used final survival with training versus without. The [measured difference](../../research/EVALUATION_V1.md) was zero. Time-averaged survival increased with training, and all paired survival paths matched their no-shock controls. Results apply to one checkpoint.

## Rebuild the materials

The [renderer](../../frontend/demo/render.mjs) uses the pinned Playwright tooling, the project's own Village atlas and a locally installed FFmpeg with libx264. No video tool is required to run SwarmLab or open the replay. The reviewed cut used Windows, Segoe UI, Consolas, Chrome 159 and FFmpeg 7.1 from the optional `imageio-ffmpeg` 0.6.0 Windows x64 wheel. The wrapper is BSD-2-Clause. The encoder with x264 is GPL software and is not bundled with the demo.

From the repository root, follow the [toolchain setup](../DEVELOPMENT.md#toolchain). Set `CHROME_PATH` to an installed Chromium-compatible browser or install the project's Playwright Chromium. Set `FFMPEG` to the encoder executable if it is outside PATH.

```sh
uv sync --project backend --locked --no-dev
uv run --project backend --no-sync python research/decision_replay.py
npm --prefix frontend ci
npm --prefix frontend run build:replay
cd frontend
node demo/render.mjs --preview
node demo/render.mjs
```

Review the stills and 39-second MP4 under `artifacts/launch/`. The silent video includes visible captions. The SRT is a separate text alternative. Avoid showing a second set of captions over the first. Check the cell badge, decision timing, end totals, text fit and playback on a phone before refreshing the files in this folder. Font and browser versions affect rendering.

For the ZIP, include only the newly built `artifacts/SwarmLab-Decision-Replay.html` at the archive root. Confirm the extracted file matches the source build byte for byte and opens offline. Its source includes the project notice and license and the React, React DOM and scheduler license notices. The [release review](../../planning/BACKLOG.md#sl-024--release) covers final attribution and distribution approval.
