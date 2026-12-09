/* Isolated native Zotero qualification, loaded by its documented plugin API.
 * This is a test driver, not a product plugin. It only uses the new profile and
 * synthetic files selected by qualify_zotero_interchange.py.
 */
const RIS = "32d59d2d-b65a-4da4-b0a3-bdd3cfb979e7";
const CSL = "bc03b4fe-436d-4a1f-ba59-de4d2d7a63f7";

function insist(condition, message) {
    if (!condition) throw new Error(message);
}

async function digest(path) {
    const bytes = await IOUtils.read(path);
    const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
    return Array.from(hash, x => x.toString(16).padStart(2, "0")).join("");
}

async function json(path) {
    return JSON.parse(await IOUtils.readUTF8(path));
}

async function save(path, value) {
    insist(!(await IOUtils.exists(path)), "Receipt already exists: " + path);
    await IOUtils.writeUTF8(path, JSON.stringify(value, null, 2) + "\n", {mode: "create"});
}

function fields(item) {
    return {
        title: item.getField("title"),
        edition: item.getField("edition"),
        year: item.getField("date"),
        publisher: item.getField("publisher"),
        url: item.getField("url"),
        authors: item.getCreators().map(creator => creator.fieldMode
            ? creator.lastName : [creator.lastName, creator.firstName].filter(Boolean).join(", ")),
        notes: item.getNotes().length,
        attachments: item.getAttachments().length
    };
}

function checkFields(item, expected) {
    insist(item.isRegularItem() && item.itemTypeID === Zotero.ItemTypes.getID("book"),
        "Expected a real saved Zotero book");
    const actual = fields(item);
    for (const key of ["title", "edition", "year", "publisher", "url", "authors"]) {
        insist(JSON.stringify(actual[key]) === JSON.stringify(expected[key]),
            "Zotero field differs: " + key + ": " + JSON.stringify(actual[key]));
    }
    insist(actual.notes === 0 && actual.attachments === 0,
        "Private notes or unrequested attachments were imported");
    return actual;
}

async function exportItems(root, channel, phase, items) {
    const result = [];
    for (const [format, translatorID, suffix] of [["ris", RIS, "ris"], ["csl-json", CSL, "json"]]) {
        const name = channel + "-" + phase + "." + suffix;
        const path = PathUtils.join(root, "exports", name);
        insist(!(await IOUtils.exists(path)), "Export already exists");
        const operation = new Zotero.Translate.Export();
        // Zotero's export item getter consumes its array. Each real export gets
        // its own list, so the subsequent translator and bibliography see both.
        operation.setItems([...items]);
        operation.setLocation(Zotero.File.pathToFile(path));
        operation.setTranslator(translatorID);
        operation.setDisplayOptions({exportCharset: "UTF-8", exportNotes: false,
            exportFileData: false});
        await operation.translate();
        const stat = await IOUtils.stat(path);
        insist(stat.size > 0 && stat.size < 1024 * 1024, "Missing or oversized native export");
        result.push({format, name, bytes: stat.size, sha256: await digest(path)});
    }
    return result;
}

async function bibliography(root, channel, phase, items) {
    await Zotero.Styles.init();
    const style = Zotero.Styles.get("http://www.zotero.org/styles/apa");
    insist(style, "The bundled APA CSL style is absent");
    const engine = style.getCiteProc("en-US", "text");
    const text = Zotero.Cite.makeFormattedBibliographyOrCitationList(engine, items, "text");
    const name = channel + "-" + phase + "-bibliography.txt";
    const path = PathUtils.join(root, "exports", name);
    await IOUtils.writeUTF8(path, text, {mode: "create"});
    insist(text.includes("2024") && text.includes("2026"), "Bibliography lost an edition year");
    // citeproc applies CSL punctuation/case formatting; stored metadata is
    // checked exactly above, while the output permits spaces around em-dashes.
    const normalizeTitle = value => value.toLocaleLowerCase().replace(/\s*—\s*/g, "—");
    insist(items.every(item => normalizeTitle(text).includes(
        normalizeTitle(item.getField("title")))), "Bibliography lost a title: " + text);
    insist(text.includes("1st ed.") && text.includes("2nd ed."),
        "Formatted bibliography lost the distinct edition labels");
    return {name, bytes: (await IOUtils.stat(path)).size, sha256: await digest(path),
        style_id: style.styleID, style_sha256: await digest(style.path),
        text};
}

async function qualify(root, phase) {
    // startup() returns before this task awaits application initialization.
    await Zotero.initializationPromise;
    await Zotero.uiReadyPromise;
    await Zotero.Translators.init();
    const config = await json(PathUtils.join(root, "config.json"));
    const profile = Services.dirsvc.get("ProfD", Components.interfaces.nsIFile).path;
    insist(Zotero.version === "7.0.15", "Unexpected Zotero runtime version");
    insist(PathUtils.normalize(Zotero.DataDirectory.dir) === PathUtils.normalize(config.data_directory),
        "Wrong Zotero data directory");
    insist(PathUtils.normalize(profile) === PathUtils.normalize(config.profile_directory),
        "Wrong isolated Zotero profile");
    insist(!Zotero.Prefs.get("sync.autoSync") && !Zotero.Prefs.get("httpServer.enabled")
        && !Zotero.Prefs.get("automaticScraperUpdates"), "Unexpected automatic networking settings");
    const report = {schema: "resonance-zotero-native/1", phase, status: "RUNNING",
        nonce: config.nonce, candidate_sha: config.candidate_sha,
        zotero_version: Zotero.version, platform: Services.appinfo.OS,
        application_build_id: Services.appinfo.appBuildID,
        data_directory: Zotero.DataDirectory.dir, profile_directory: profile,
        items: {}, exports: [], bibliographies: [], translators: []};
    for (const translatorID of [RIS, CSL]) {
        const translator = await Zotero.Translators.get(translatorID);
        insist(translator && translator.translatorID === translatorID, "Bundled translator missing");
        report.translators.push({id: translatorID, label: translator.label,
            last_updated: translator.lastUpdated, sha256: await digest(translator.path)});
    }
    const libraryID = Zotero.Libraries.userLibraryID;
    let state;
    if (phase === "import") {
        insist((await Zotero.Items.getAll(libraryID)).length === 0,
            "Qualification refuses a nonempty Zotero library");
        state = {nonce: config.nonce, channels: {}};
        for (const [channel, translatorID, name] of [["ris", RIS, "source.ris"], ["csl", CSL, "source.json"]]) {
            const input = PathUtils.join(root, "inputs", name);
            insist(await digest(input) === config.input_hashes[name], "Product input changed");
            const collection = new Zotero.Collection();
            collection.name = "Resonance synthetic " + channel;
            collection.libraryID = libraryID;
            await collection.saveTx();
            const operation = new Zotero.Translate.Import();
            operation.setLocation(Zotero.File.pathToFile(input));
            operation.setTranslator(translatorID);
            const items = await operation.translate({libraryID, collections: [collection.id]});
            insist(items.length === 2, "Native translator returned the wrong edition count");
            const rows = [];
            for (const item of items) {
                const expected = config.references.find(row => row.edition === item.getField("edition"));
                insist(expected, "Unexpected edition imported");
                rows.push({id: item.id, key: item.key, fields: checkFields(item, expected)});
                insist(item.getCollections().includes(collection.id), "Collection membership lost");
            }
            rows.sort((a, b) => a.fields.edition.localeCompare(b.fields.edition));
            insist(new Set(rows.map(row => row.fields.edition)).size === 2,
                "Different editions were merged");
            state.channels[channel] = {collection_id: collection.id, rows};
            report.items[channel] = rows;
            report.exports.push(...await exportItems(root, channel, phase, items));
            report.bibliographies.push(await bibliography(root, channel, phase, items));
        }
        await save(PathUtils.join(root, "native-state.json"), state);
    } else {
        insist(phase === "reopen", "Unknown qualification phase");
        state = await json(PathUtils.join(root, "native-state.json"));
        insist(state.nonce === config.nonce, "Persisted native state belongs to another run");
        for (const channel of ["ris", "csl"]) {
            const saved = state.channels[channel];
            const collection = await Zotero.Collections.getAsync(saved.collection_id);
            const items = await Zotero.Items.getAsync(saved.rows.map(row => row.id));
            insist(collection && items.length === 2, "Durable collection or items missing after restart");
            const rows = [];
            for (const item of items) {
                const previous = saved.rows.find(row => row.id === item.id);
                const expected = config.references.find(row => row.edition === item.getField("edition"));
                insist(previous && previous.key === item.key && expected,
                    "Durable Zotero identity changed after restart");
                const actual = checkFields(item, expected);
                insist(JSON.stringify(actual) === JSON.stringify(previous.fields),
                    "Native metadata changed after restart");
                insist(item.getCollections().includes(collection.id), "Durable membership lost");
                rows.push({id: item.id, key: item.key, fields: actual});
            }
            report.items[channel] = rows;
            report.exports.push(...await exportItems(root, channel, phase, items));
            report.bibliographies.push(await bibliography(root, channel, phase, items));
        }
    }
    insist((await Zotero.Items.getAll(libraryID)).length === 4,
        "Unexpected item or attachment appeared in isolated library");
    report.status = "PASS";
    report.actual_saved_items = 4;
    report.external_word = "NOT_RUN";
    report.physical_keyboard_nvda = "NOT_RUN";
    await save(PathUtils.join(root, "native-" + phase + ".json"), report);
    await Zotero.DB.waitForTransaction();
}

function startup() {
    // Do not block Zotero.Plugins.init() on Zotero.initializationPromise.
    setTimeout(async () => {
        const root = Zotero.Prefs.get("resonanceQualificationRoot");
        let phase = "unknown";
        try {
            phase = (await json(PathUtils.join(root, "phase.json"))).phase;
            await qualify(root, phase);
        } catch (error) {
            const failure = {schema: "resonance-zotero-native/1", status: "FAIL", phase,
                error: String(error), stack: String(error.stack)};
            Zotero.logError(error);
            await IOUtils.writeUTF8(PathUtils.join(root, "native-failure.json"),
                JSON.stringify(failure, null, 2));
        } finally {
            Services.startup.quit(Components.interfaces.nsIAppStartup.eAttemptQuit);
        }
    }, 0);
}

function shutdown() {}
function install() {}
function uninstall() {}
