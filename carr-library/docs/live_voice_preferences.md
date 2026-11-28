# Saved local reading voices

Refresh the current local voices in Read aloud, then choose a voice explicitly. Add selected voice to favorites marks that exact voice in the list. The same action removes its favorite mark.

Save selected voice for this language records the displayed language and that voice's current identity. A later refresh selects it only when the same available voice and identity still exist. Use saved voice for this language applies that saved choice to the current list. Clear saved voice for this language removes the choice. None of these actions starts speech, installs an engine, or substitutes another voice.

A missing, changed, unavailable or duplicate voice remains unselected. Refresh and choose it explicitly. Favorites are labels, not permission to activate a voice. Synthesis still uses the current reader's normal source checks, selected voice, resource admission and cancellation.

Preferences share the existing reading-speech.json record with source-bound reading cursors. Existing files stay in their original format until a preference is explicitly saved. Backup and recovery preserve these choices as passive metadata; restoring a backup does not play speech or install an engine.
