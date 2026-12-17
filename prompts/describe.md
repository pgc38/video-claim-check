Analyze the VISUAL content of this video. Produce a markdown report with exactly these four sections:

## Timestamped Visual Walkthrough
A chronological walkthrough of what appears ON SCREEN, with [MM:SS] timestamps for every salient moment (slide changes, terminal commands, code edits, UI interactions, scene cuts, on-screen counters). Describe both what is shown and what changes.

## Verbatim On-Screen Text
Transcribe EXACTLY any text shown on screen: commands, code snippets, file paths, URLs, table contents, slide bullets, UI labels, version banners, numbers and counters. Use fenced code blocks for code and terminal content, and tag each item with its [MM:SS] timestamp. Do not paraphrase, copy character for character.

## Visual Narrative Summary
A short summary of the visual story: how the video is structured, the visual style, how visuals support or extend the spoken narration, and anything important that is shown but never spoken aloud.

## Claims To Verify
A JSON array inside a ```json fence, nothing else in this section. One object per on-screen fact a reader might rely on and that is easy to misread. Fields:
- "ts": "MM:SS" where the value is most clearly visible
- "type": one of identifier | number | url | count | chart_label | code | name | list_item
- "value": the exact string as read
- "context": where on screen, under 12 words
Rules for completeness:
- Every identifier (setting names, flags, file names, commands, package names, repo names, version strings), every number (prices, counts, durations, statistics, chart values), every URL or domain, every item count and every chart label is a claim.
- Every item of every on-screen list, table or checklist is its own claim of type list_item, with the list's title in "context". Do not summarise lists.
- Every app, brand or product whose name or logo is on screen is a claim of type name. If only an icon is visible and the name is not, describe the icon in "value" instead of guessing the brand.

Reading rules, which override everything else:
- Transcribe only what is actually visible in the frames. Never complete, correct or extend on-screen text from your own knowledge of the product, website, chart or model being shown. If a chart looks like a known published chart, list only the labels drawn in this frame.
- When text is too small, blurred or too brief to read with certainty, write the characters you can see and append (?) to the value. Write [unreadable] for text you cannot read at all. Never substitute a plausible word for an unreadable one.
- Counts (items in a list, icons in a row, points on a chart) must be counted from the frame, not estimated. If the whole list is not visible, give the visible count and say it continues.
- Animated counters and bars: report the resting value, and say it was animated.
