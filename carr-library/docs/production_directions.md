# Scene, routing and music choices

Use Structured production script, then the existing Role and master effect chains action. The target list keeps every role and the master in their original order, followed by the exact scenes. Repeated scene titles remain distinct because the list includes their saved scene identifiers.

## Scene effects

Select a scene, then add, edit, reorder or bypass effects with the same numeric controls and presets. Scene mix and music directions opens its dry/wet value: zero is dry, one is fully processed. This uses the existing mastering processor, its 0.95 safety ceiling, and a linear blend without automatic gain normalization. Pitch and tempo remain role controls because they can change timing.

The scene keeps its measured frame length. A reverberation or delay tail stops at that scene's accepted end. Chapter files retain those boundaries. Role, music and other independent stems remain before scene processing and are labelled accordingly. Master processing remains separately selected.

## Explicit routing and stems

Select a role, then Role routing and stem channels. Stereo retains the existing pan path. Left and right average the two processed channels into only the selected channel and write digital zero to the other. These routes require an explicitly centered pan and do not add a limiter. Routing follows the role effects.

Choose one or two channels for the independent role stem. A mono stem averages normal stereo, or takes the active channel of an isolated route. It does not halve an already isolated signal again. The whole programme remains stereo. The labels Sound effects and Music (dry) are reserved when selecting a mono voice stem.

## Music directions

Select a scene, then Scene mix and music directions. Keep current music settings preserves the cue exactly. No scene music removes it. Use explicit music directions enables bounded choices for genre, instrumentation, key, mode, meter, intensity, tempo, gain and fades. An existing cue keeps its selected local engine and reviewed model; an empty cue uses the existing procedural engine.

Genre changes the deterministic composition pattern. Key, mode and meter enter the note score, and intensity scales MIDI note velocity. The exported MIDI carries the selected time signature, key signature and General MIDI program. Procedural PCM is a tone preview; it is not a recording of the chosen instrument. FluidSynth uses the selected program with the explicitly reviewed SoundFont. Existing model adapters receive the direction through their current bounded request fields. No engine, model or SoundFont is installed by this dialog.

Fade-in and fade-out apply to PCM after cue assembly. They use the selected sample rate, round positive durations to at least one frame, and together must fit the cue's exact length. MIDI remains the note score rather than an acoustic-equivalence claim.

## Compatibility and recovery

The new controls select production schema four. Unchanged scripts and plans keep versions one through three, their serialized defaults, their original provider requests and cache settings. Selecting a new scene, routing or music control alone does not activate master processing.

Edits remain ordinary undoable draft edits. Spoken source, current source bindings and existing output files stay intact. Raw speech keys exclude scene, route and music directions, so those edits can reuse verified speech. Scene and routing derivatives have separate content keys; a changed music direction has its own cue checkpoint identity. Cancel and resume, source verification, resource admission and private output publication remain with the existing owners.

The automated cases check numeric PCM, MIDI, source integrity, cache reuse and recovery. Listening quality, model capability, instrument realism, physical playback and NVDA acceptance require their own evidence.
