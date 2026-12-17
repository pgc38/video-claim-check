# video-claim-check

Vision models read small on-screen text badly and report it with full confidence. When I tested a video analysis pipeline, about 45% of the small text a model read from videos (identifiers, versions, numbers) was wrong.

This tool adds a second step. One model watches the video and lists every on-screen fact as a claim with a timestamp. A second model then gets two still frames for each claim and judges it from the pixels only. A claim that no frame settles is reported as unverified, never as confirmed.

It is a cleaned-up copy of the checking step from a larger video analysis tool I use privately. That version has checked more than 250 videos.

## How it works

1. **Describe.** Gemini watches the video in 5-minute pieces and returns a report plus a JSON list of claims (`prompts/describe.md`). A piece whose claims list is missing or broken is retried once, then the run fails: a silent empty list would look like a video with nothing to check.
2. **Stills.** Claims within 2 seconds of each other share a pair of stills, cut with ffmpeg 0.4 s and 1.5 s after the claimed time.
3. **Verify, pass 1.** Headless Claude Code runs, up to 4 at a time, each with a batch of claims and their stills (`prompts/verify-pass1.md`). They may only read and write files. Each claim gets a verdict: confirmed, corrected, animated, not in frame or unreadable. A verifier's file is rejected and retried if it skips, invents or repeats a claim.
4. **Verify, pass 2.** Claims that pass 1 could not settle get four more stills, from 1.5 s before to 10 s after, because models stamp animated elements early.
5. **Finish.** `final.json` holds every verdict and `corrections.md` lists what to fix before anyone uses the report.

## Demo

`demo/make_demo.py` makes a 24-second video of three made-up slides with look-alike characters (l and 1, O and 0, B and 8). `demo/out/` is a real run on it with `--backend agy`:

- Gemini made 49 claims. The checker confirmed 38 and corrected 11, including `RETRY_LIMIT` (on screen: `RETRY_LlMIT`), `ap-southeast-1` (on screen: `ap-southeast-l`) and `98.01%` (on screen: `98.61%`).
- The checker can be wrong too. For the commit on slide 1, the screen shows `8f0O1lb7` with a capital O. Gemini read `8f0b11a7`, and the checker read `8f001lb7`. It was right to reject Gemini's reading, but its own reading still had a zero for the O. For identifiers that matter, look at the still yourself.
- The run took about 1.5 minutes.

## Run it

Needs Python 3.10+, ffmpeg, and Claude Code (`claude`) signed in. For the describe step, either a Gemini API key (`pip install google-genai`, `GEMINI_API_KEY`) or the Antigravity CLI (`--backend agy`).

```
python3 vcc.py run video.mp4 out/
python3 vcc.py run video.mp4 out/ --backend agy
```

Each step also runs on its own: `describe`, `prepare`, `verify [--pass 2]`, `merge`, `finish`. Models can be changed with `VCC_GEMINI_MODEL`, `VCC_AGY_MODEL` and `VCC_CLAUDE_MODEL`.

Tests (no network): `python3 -m pytest tests`

## Limits

- Only what the two models can see. A verifier that misreads a glyph the same way as the describer will confirm a wrong value.
- Claims depend on the describer listing them. The verifier adds visible list items the describer skipped, but a fact the describer never mentioned is not checked.
- Cost is one Gemini call per 5 minutes of video plus one Claude run per 18 claim clusters.
