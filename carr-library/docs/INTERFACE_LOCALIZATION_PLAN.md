# Interface localization: English, Ukrainian and Slovak

**Current status: English-first runtime foundation and remaining localization plan.
The original source audit below is bound to
[5dd4e257](https://github.com/Oleksii-debug/AudioTacticalFPS/tree/5dd4e257bb67639da6fc178e66db3745bd609f97/carr-library).
The reviewed foundation adds a bounded message resolver and passive preference;
it does not activate a non-English interface or qualify a language.**

[V3-10](UNIVERSAL_SCOPE_V3_AUDIO_AGENT.md#v3-10--native-accessible-reading-and-production-workflows)
requires initial English and a Ukrainian/Slovak localization plan.
[V3-15](UNIVERSAL_SCOPE_V3_FINALIZATION.md#v3-15--final-language-qualification-canonical-135-entries)
also requires language-independent architecture and places complete
135-language qualification after the core is stable. The two requirements
remain separate. The English-first foundation implements the runtime boundary
for the complete keyboard settings, command launcher and interface-language
forms. It contributes to the language-independent architecture requirement;
application-wide message migration, translated resources, installed help and
135-language qualification remain open.

## Current owners and preserved behavior

The desktop and dialogs currently construct English labels. The canonical
[language matrix](language_qualification.md) records capability evidence;
choosing an evidence language does not change the application's interface.
The existing progress notice languages and reading/pronunciation languages
are independent preferences and must remain independent.

| Current owner | Role in the implementation |
|---|---|
| `ui/desktop_app.py` and the existing dialog constructors | Resolve presentation messages when native controls are constructed; continue using the current worker and native event loop. |
| `ui/command_registry.py`, `ui/builtin_keyboard_commands.py`, `ui/keyboard_settings.py` | Keep stable command IDs, contexts, shortcut conflicts and dispatch. Bind commands before localizing captions. |
| `interface_localization.py` and `ui/interface_language.py` | Own the reviewed 82-message English inventory, local candidate admission, typed interface preference and explicit English save/reset form. |
| `keyboard_preferences.py` | Preserve the version-1 bindings schema and current compare-and-save behavior; no translated command names in saved keymaps. |
| `preferences.py` | Continue storing the last explicitly selected data folder. A language choice must not change its existing schema or select another library. |
| `language_qualification/catalog.py` and its pinned canonical source | Identify languages. No second editable language list or invented mapping from a voice name. |
| `library_backup.py` and its existing typed state producers | Include a reviewed, inert language preference through the current backup contract; restore must not acquire or activate executable content. |
| `packaging/build_windows_bundle.py` | Add completed resources and help files to the existing explicit package inventory when that separate implementation is reviewed. |

The existing keyboard discovery code still recognizes canonical English menu
ancestry and captions. The new `options.interface_language` command is bound
explicitly before that discovery, and existing captured command IDs and keymap
version 1 remain unchanged. Construction-time text now routes through the
manager's resolver on the bounded keyboard and locale surfaces. Future menu
migration must retain explicit identity-to-item bindings before translating
captions. Never derive a persisted identity from translated text, a native
numeric widget ID, or a localized shortcut label.

## Message boundary

The implemented foundation uses the standard-library `gettext.NullTranslations`
message interface and a source-owned inventory of 82 English messages. The
keyboard settings, command launcher and interface-language constructors select
stable message keys and validate declared plain-value placeholders. English
remains the source and only active pack. Remaining constructors must migrate
through this same boundary before another application language can activate. Menu captions,
accessible names, descriptions, status/error presentation and help navigation
have separate keys where their wording differs. Error codes, command IDs,
schemas and machine-readable CLI JSON remain stable.

Only application messages cross this boundary. Do not translate a book, source
quotation, person's name, project title, user-entered script, provider reply,
model identifier, file path or stored evidence. Format values as data after
selecting the message; no executable templates, expressions or import hooks.
Plural rules and number/date presentation need explicit tested contracts;
preserve exact source numbers and raw quotation offsets.

Resolve text at construction time. A language change should take effect at a
reviewed reopen/restart boundary, after current editors and jobs are settled.
It must not rename controls under an active modal, change a running job's
authority, switch the selected voice, or invalidate source selections. Keep
the current English fallback available when a requested resource is absent or
invalid, report that fallback clearly, and retain the requested preference for
recovery. Fallback is not translated coverage.

## Typed preference and passive restore

The implemented optional `interface-language.json` preference belongs to the
selected library and is bounded to 4096 bytes. It binds a real canonical
language entry, interface tag, inventory digest and exact pack digest. Saving
uses the existing library writer, fresh root/file identity, byte comparison
and guarded publication. A returning cancellation observer is followed by a
fresh root check and a held exact-byte stage check before publication.
Cancellation, another library, competing edits or a replaced stage preserve
the prior preference. Save and reset explicitly select the built-in English
pack; merely opening or closing the form writes nothing.

The current complete-library backup owner now validates this one optional
typed sidecar, including standard and capacity backup routes. Existing
incremental composition continues through that same owner. Keyboard bindings,
progress notice language and reader appearance remain unchanged. Restore is
passive: an unavailable pack remains recorded, while the interface resolves
wholly to English with an explicit fallback notice. Restore does not download
or execute resources or claim that prior review qualifies a new machine/build.

## Offline complete-pack activation

The current form admits a local JSON candidate for review only. Admission is
bounded to 512 KiB and 4096 bytes per message, rejects duplicate/non-finite JSON,
requires all 82 current keys and exact placeholders, checks mnemonic groups and
accessible names, and binds the canonical language ID, inventory digest,
provenance and license. The source explicitly lists unconverted application
surfaces; any such surface blocks non-English activation. A complete candidate
for the bounded inventory is therefore still inactive. Only the exact built-in
English pack can currently be saved as active, and no candidate file is copied
into the installation.

For future application-wide activation, English, Ukrainian and Slovak use the existing canonical catalog identities
with explicitly reviewed BCP47/script metadata. Do not infer that every
catalog entry already has an exact locale mapping. A resource manifest should
bind the application message-inventory version, language, pack version,
per-file hashes, provenance and applicable license.

Admission is local and explicit. Bound file/record/string sizes, reject
duplicate keys, unknown executable content, unsafe paths/links, missing
required messages, incompatible inventory versions and formatting-placeholder
mismatches. Validate mnemonic conflicts and accessible-name coverage for each
declared surface before activation. An incomplete or damaged pack can remain
a passive candidate; it cannot be activated as a complete interface pack.
No automatic language-pack acquisition is added by this plan.

Keep coverage dimensions honest. A menu pack does not qualify help,
accessible descriptions or provider/model language support. Machine-generated
draft translations may aid preparation, but require review and remain
candidate evidence. English fallback never counts as a translated string.

## Delivery sequence and acceptance

1. **English architecture.** The resolver, immutable 82-message inventory,
   typed preference, passive admission and explicit command binding are now
   implemented for the bounded keyboard/locale surface. Source and isolated
   installed tests, plus the actual Windows keyboard smoke, remain required
   for each integrated build. Migrate every remaining declared surface before
   enabling non-English activation; this foundation is not whole-application
   localization.
2. **Ukrainian and Slovak resources.** Complete each declared surface's
   messages and help navigation using the same keys. Review terminology,
   plural/number rules, placeholder preservation, mnemonic conflicts,
   accessible names and layout with suitable reviewers. Keep reading content
   and progress voice choices unchanged.
3. **Native integration.** Drive actual Alt menus, shortcut assignment,
   command palette, dialogs, errors, long-worker completion, cancellation,
   library switching and reopen. Test missing/corrupt/partial packs, stale
   preference writes, passive backup/restore and pack changes. Run source and
   isolated-installed cases with exact resource and module identities.
4. **Help and packaging.** Add the selected complete resources and help
   documents to the existing build owner's explicit inventory and check the
   installed Help route. Merely linking this repository document does not
   establish packaged help delivery.
5. **Language qualification.** Record evidence against each exact application
   and resource identity in the existing matrix. Actual Windows/NVDA,
   physical keyboard use, linguistic review and RTL/layout acceptance are
   separate from portable schema tests.

| Obligation | Status at this source |
|---|---|
| Initial English interface and current Ukrainian/Slovak reading workflows | Preserved; locale preferences do not change voices or user/source content. |
| Current-source Ukrainian/Slovak implementation plan | This document, with the remaining resource and migration sequence. |
| Construction-time resolver, typed preference and offline admission | Implemented for the 82-message keyboard/locale foundation; current-build source/installed/native acceptance is still required. |
| Application-wide message migration and complete-pack activation | Open; the source-owned unconverted-surface guard blocks every non-English activation. |
| Complete Ukrainian/Slovak UI, menu, accessible-name and help resources | Open; coverage and review must be recorded separately. |
| Full canonical 135-entry resource and capability expansion | Open final-stage obligation; the catalog and fallback do not fulfill it. |
| Linguistic, actual NVDA and physical-device quality | Requires the corresponding independent evidence. |

No new OCR, voice, translation service, command registry, database, job owner
or language catalog is proposed. Implementation should extend the current
owners above and retain their source/recovery/permission boundaries.
