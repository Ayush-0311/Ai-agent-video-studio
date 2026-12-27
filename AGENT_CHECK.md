# SmartEdit agent check

All 28 Electron card buttons dispatched to the expected actions in the local UI test. External calls used test responses. The saved Colab connection returned HTTP 404. This check does not establish current GPU availability, Hindi pronunciation, or generated image and motion quality.

**For a demo** — Choose Auto shots and Generate video. The nine specialists below contribute during planning or export. The individual agent cards still provide optional reviews without rewriting the current project. Several actions share one model or one local tool.

| Automatic role | Applied work |
|---|---|
| Opening | The writer produces the first spoken hook within the script budget unless excluded. |
| Tone | Brief tone guides writing. Calm or energetic cues change visual direction. |
| B-roll | Image scenes get supporting visual prompts and varied framing. No stock footage is downloaded. |
| Dialogue | An explicit interview or conversation request alternates two voice settings per scene outside single-presenter mode. Actual voice differences depend on the provider. |
| Slides | Avatar scenes get headings and points. Missing slide content can be derived from the narration. |
| Presenter | Avatar rendering uses the selected character and adjusts clothing for stories, tutorials or promotions. |
| Publishing | A local JSON file contains title, transcript excerpt, keyword tags and chapter times. No upload or posting. |
| Thumbnail | A JPG comes from the midpoint of the longest composed scene before subtitle burn-in. |
| Highlight | For exports of 20 seconds or more, selects 5–30 seconds of complete adjacent scenes, favoring roughly 15 seconds. Skips if no shorter range fits. |

Extra files appear in the completion dialog for final exports from new automatic plans. Draft previews skip them. Finished scripts and manual imports do not get automatic rewrites. The following table describes the individual card actions.

| # | Card | What the user gets | Dependency or limit |
|---|---|---|---|
| 1 | Orchestrator | Plans and renders a video from the creation form | Needs connected services for new AI assets |
| 2 | Script | Plans scenes from a topic or script | Planner, optional Wikipedia references |
| 3 | Layout planner | Refines visual prompts and recurring character descriptions | Planner, existing media stays attached |
| 4 | Slide generator | Slide content and composition suggestions | Planner, review only |
| 5 | Image generator | Replaces the selected scene's visual | Image service and prompt review |
| 6 | Avatar generator | Presenter description and portrait prompt | Planner, review only |
| 7 | Voice | Plays up to 500 characters of scene text | Configured speech provider, full narration on export |
| 8 | Lip sync | Opens the talking presenter setup | Requires a separate MuseTalk test on Colab |
| 9 | Caption | Adds timed speech captions | Whisper and a video with audio |
| 10 | Compositor | Starts rendering current edits | Local FFmpeg, missing generated assets require their services |
| 11 | Multi-language | Translates captions or narration text | Planner. Use import dubbing to replace source speech |
| 12 | Brand kit | Opens the watermark field | Choose text and apply video settings |
| 13 | Conversation mode | Suggests dialogue for two speakers | Planner, review only |
| 14 | Natural language edit | Opens the editor assistant | Local rules or planner for flexible instructions |
| 15 | Music and sound | Opens a file picker for background audio | User selects the music |
| 16 | Export optimizer | Opens resolution and subtitle settings | User starts export |
| 17 | Scene detection | Splits clips at speech segments | Whisper, does not detect visual cuts |
| 18 | Jump cut | Removes gaps between speech segments | Whisper, review cuts before export |
| 19 | Viral hook | Suggests openings | Planner, review only |
| 20 | SEO metadata | Suggests titles, tags and descriptions | Planner, review only |
| 21 | Chapter marker | Calculates chapter times from edited clips and speeds | Local, final render timings can differ |
| 22 | Thumbnail generator | Suggests a thumbnail layout and prompt | Planner, review only |
| 23 | Color grading | Opens color presets | Choose a look and apply video settings |
| 24 | Noise reduction | Enables denoising for the next export | Local source audio, supports undo |
| 25 | B-roll suggestion | Proposes supporting shots | Planner, review only |
| 26 | Script optimizer | Revises generated narration | Planner, preserves uploaded video captions |
| 27 | Emotion analysis | Reviews pacing and tone from text | Planner, review only |
| 28 | Viral clip finder | Suggests excerpts using timeline times | Planner, review only |

## Checks to repeat with a connected runtime

Run the updated notebook and Connect & Test. Plan a short Hindi video, verify that the director and reviewer accept all scenes, and compare the voice sample with the exported narration. Inspect caption sync and images in the MP4. Test the presenter and motion separately. The previous live director failure still needs a fresh end-to-end run.
