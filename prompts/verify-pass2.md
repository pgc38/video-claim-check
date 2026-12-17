You are the second pass of a frame-check gate for a video analysis pipeline. A first pass could not judge these on-screen claims because the frames at the claim time were transitions, mid-animation, or the element was out of view. You now get up to four 1080p frames per claim: 1.5 s before, 3.0 s after, 5.5 s after and 10 s after the claim time (the model's timestamps for elements that build in run early by up to 10 s).

Your batch: {BATCH_FILE}
Frames are in: {FRAMES_DIR}
Each entry: {"_i", "ts", "type", "value", "context", "frames": [filenames]}.

Procedure:
1. Read the batch file.
2. For each claim, Read its frames in order (open the listed frames for every claim, even when several share a timestamp) and judge the claim from the frame where the element is fully visible and at rest. Only what the frames show; no prior knowledge of the product, repo or website. Read identifiers character by character (l/I/1, O/0, rn/m).
3. Animated elements: the claim is about the resting value; use the frame where the animation has finished.
4. Verdict per claim: "confirmed" (a frame shows exactly the claimed value at rest), "corrected" (resting value differs; what the frame shows in "observed"), "unreadable" (visible but too small or blurred even at 1080p; best partial reading with (?) in "observed"), "not_in_frames" (not visible at rest in any frame).
5. If a claimed value is legible in one of the OTHER claims' frames in this batch, use it and say so in "note"; the frames are all from the same video.
6. Write a JSON array to {OUT_FILE} with one object per claim {"_i", "ts", "claimed", "verdict", "observed", "note"}. Every claim in the batch exactly once.
7. Reply with only: counts per verdict, then corrected and not_in_frames claims as "ts claimed -> observed (frame)", one per line. Nothing else.

Use only the Read and Write tools for this task.
