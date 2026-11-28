# Interface localization plan: English, Ukrainian and Slovak

**Status: implementation plan; localization is not yet delivered by this document.**

[V3-10](UNIVERSAL_SCOPE_V3_AUDIO_AGENT.md#v3-10--native-accessible-reading-and-production-workflows)
requires an initial English interface and a Ukrainian/Slovak localization plan.
[V3-15](UNIVERSAL_SCOPE_V3_FINALIZATION.md#v3-15--final-language-qualification-canonical-135-entries)
also requires language-independent architecture and eventual UI/menu/help coverage
for the canonical 135 entries. This plan supplies the implementation sequence.
It does not replace outstanding core execution, accessibility or language acceptance.

## Existing boundaries and the missing work

The desktop currently constructs English captions and accessible names directly.
`desktop_preferences.py` stores version-1 tray and global-shortcut choices;
it has no UI-language field. `CommandSpec` already separates stable command IDs
and contexts from labels. Some `DesktopFrame._menus` routing still compares
English captions, so translating those strings first would change behavior.

The language catalog derives 135 stable entries from its pinned source.
The capability matrix and recorded evidence describe language capabilities;
they do not load interface translations. Citation locale files and speech,
search or transcription language choices are separate features.

Implementation starts in these existing seams:

| Seam | Required change |
| --- | --- |
| `__main__.py`, `ui/desktop_app.py` | Resolve one admitted interface context before constructing the frame; pass it to child windows. |
| `ui/command_registry.py`, menu installers | Keep command IDs, contexts and shortcuts stable; replace caption-dependent routing with explicit IDs before translating labels. |
| `desktop_preferences.py`, `ui/desktop_settings.py` | Add a typed, versioned interface-language preference through the existing guarded store and explicit Save flow. |
| `backup_sidecars.py` and existing backup consumers | Extend passive preference validation without activating resources or changing a live session during restore. |
| Existing UI constructors and shipped help | Replace application-owned display literals with contextual message lookups; supply real Ukrainian and Slovak text. |
| `language_qualification/catalog.py` and evidence UI | Reuse canonical language identities; report the coverage actually established for each resource version. |

## 1. One explicit message boundary

Use Python's [class-based gettext API](https://docs.python.org/3.11/library/gettext.html#class-based-api)
behind a small immutable interface-context object. Keep the translator explicit;
do not install a process-wide built-in `_` or derive the selected language from
ambient environment variables. Load only admitted, packaged message bytes.

Translate captions, menu labels, tooltips and accessible names when their native
controls are constructed. Translate status and error templates when presented,
using the same session context. Use message context to distinguish, for example,
a command label from a button's accessible name. Use plural-aware messages and
named placeholders; validate placeholder identity and types across translations.

Keep original exceptions and machine-readable error codes intact. Do not pass
whole exception strings, arbitrary formatted strings or source data through a
translator. Document text, quotations, transcripts, user titles, filenames,
provider responses, canonical IDs, stored decisions and protocol values remain
unchanged; only the application-owned surrounding explanation is localized.

Keep English behavior and default shortcuts as the baseline. Labels may change;
`studio.render` and other command IDs, authorization, busy checks, worker
ownership, event bindings and saved keymaps must not. Menu mnemonics require
per-language conflict checks and an accessible route when a mnemonic is unavailable.

## 2. Typed preference and passive recovery

Extend `DesktopPreferences` with a strictly typed interface-language choice
and a new schema version. Read version 1 as English without silently rewriting
the existing file. Preserve the existing byte bound, duplicate-field rejection,
root identity checks, lock, compare-and-swap and explicit durable Save behavior.

Bind initial English, Ukrainian and Slovak resource tags (`en`, `uk`, `sk`)
to their actual entries returned by `load_catalog()`, using the existing tag
validation. Store the stable catalog identity and validated tag binding; a tag
is not itself a canonical entry ID. Resolve ambiguous future groups explicitly.
Do not maintain a second editable language list.

Add an Interface language choice to the existing Desktop settings flow.
Saving records the requested choice for the next ordinary application session.
Already constructed windows keep their original context, including during a
library switch. Explain any pending change without forcing Close, cancelling
work or rebuilding controls while callbacks are active.

Backup and restore preserve the requested choice as passive data. Restoration
does not download a pack, execute translations, change current controls or
grant language evidence. On the next session, validate the restored choice and
its installed resources again. An unavailable or invalid choice keeps a coherent
English interface with a visible reason and leaves the saved request recoverable.

## 3. Offline resources and complete activation

Maintain UTF-8 translation sources and generated message files with the existing
package build. Add localized help assets through the existing explicit guide
staging process. Use a bounded resource manifest tied to the application/message
schema, canonical entry, tag, exact file hashes and required message/help inventory.
This describes resources for catalog entries; it is not another language catalog.

The first usable packs are Ukrainian and Slovak. Admit a pack from the installed,
verified distribution through controlled resource paths; reject traversal, unknown
files, duplicate keys, missing messages, invalid placeholders and incompatible
versions. No network operation or executable translation plugin is needed.

Activate a target pack only when all required surfaces for that application
version are present and validated. An incomplete development pack can produce a
coverage report but cannot appear as a complete selectable language. English
fallback is recovery behavior and contributes zero translated entries to target
coverage. Publish source and wheel tests proving that the admitted resource set
is the set actually loaded.

## 4. Separate coverage and review

Derive the message inventory from marked application-owned strings. Record every
required item against its stable message context or command ID, and bind the
report to the source and resource versions. Establish these independent totals
before accepting either target language:

| Surface | Evidence required for each canonical entry |
| --- | --- |
| Menus and commands | Translated captions, palette descriptions, correct command routing and mnemonic conflicts checked. |
| Accessible controls | Explicit names, roles, instructions and dynamic announcements in the chosen language; native focus order preserved. |
| Help | Localized shipped guides and in-app help, current links and displayed shortcuts matching the actual interface. |
| Status and errors | Localized templates, plural forms and preserved placeholder/data boundaries. |

Attach these records to the existing `ui_translation`, `menu_translation`
and `help_translation` capabilities using the canonical entry ID; keep the
accessible-control breakdown within the interface evidence. Do not add a
parallel capability catalog.

A complete resource inventory establishes coverage, not linguistic quality.
Record native keyboard behavior and human language/accessibility review separately,
with the exact application, pack and environment. Do not automatically mark the
matrix verified when a pack loads or a synthetic test passes.

## 5. Implementation and acceptance order

1. Freeze the English message inventory and replace caption-dependent menu
   routing with existing stable identities. Verify current command/keymap behavior.
2. Add the explicit interface context, typed preference migration and passive
   backup integration. Verify default English, corrupt/unavailable packs, stale
   saves, library replacement and restored requests without new side effects.
3. Add actual Ukrainian and Slovak messages and help, build-time completeness
   checks and installed-resource proofs. Exercise plural forms, placeholders,
   non-ASCII labels and unchanged document/user bytes.
4. Run native keyboard workflows in each admitted language: open settings,
   navigate menus and command search, execute and cancel work, reopen the
   application and restore preferences. Check accessible names and focus using
   actual controls; keep manual Windows/NVDA and linguistic review explicit.
5. Publish per-surface coverage and review records. A failed or untested surface
   stays open with a concrete repair or review task.

## Remaining 135-language obligation

This plan, the initial three-language implementation and English fallback do not
complete the 135-language requirement. Extending the message boundary across all
application/help surfaces, authoring the remaining canonical resources, validating
script/RTL/vertical and locale behavior, installing complete offline packs and
obtaining appropriate language/accessibility evidence remain open obligations.
Resource authoring and missing integration are software work; they must not be
relabelled as an external qualification problem. Human review and actual device
evidence remain separate requirements after the corresponding software exists.
