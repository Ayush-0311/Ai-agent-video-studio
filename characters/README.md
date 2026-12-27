# SmartEdit custom characters

Use a self-contained GLB up to 32 MB with a short filename containing letters, numbers, hyphens or underscores. Keep the character upright on Y facing +Z. Include in-place animation clips named Walk, Run, Wave, Look, Jump, Dance or Idle. The renderer uses the first clip if no name matches. Static models move as a whole. External resources and compressed Draco meshes are unsupported.

Choose 3D cartoon or Auto. Example prompt

    @Pip.glb walks through a snowy forest, jumps and waves.

For a built-in character try

    3D cartoon purple rabbit in a yellow coat walks, spots a star, jumps and waves.

Use "spots" or "looks" for the look action. For custom narration put one double-quoted line per action in your chosen language. Allow two or more seconds per action. Narration needs a configured voice service.

Built-in presets include fox, cat, rabbit, bear, dog, dragon, girl, boy, hero, wizard, princess and a generic creature. Choose forest, village or beach, with snow and night variations. Short ideas without actions receive a local story sequence. A connected, ready planner can direct unquoted character prompts automatically. Use quoted dialogue for exact lines and local planning. This is a preset-based animation tool. It does not reconstruct arbitrary models from prose.

## Sparring and voice

Try “Orange flame guardian vs blue horned warrior in a friendly karate fight in a village”. Choose 15 seconds, Hindi, Add narration and Show subtitles. Use one quoted line per shot for custom dialogue. Two generated actors share one voice and alternate speaking. Mouth opening follows volume. GLB imports do not support this two-character mode.

When the bridge planner is offline, local 3D scenes without uploaded media can use an installed MMS runtime. Set SMARTEDIT_MMS_PYTHON to its Python executable and SMARTEDIT_MMS_HUB to the Hugging Face hub directory containing the cached facebook/mms-tts-hin or facebook/mms-tts-eng weights. The existing development setup uses sibling .voice-test and .voice-model-cache folders. This optional environment is not bundled.
