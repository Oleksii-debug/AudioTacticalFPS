/* Qualification test loaded by the real Zotero 10.0.10 application test runner.
 * No translator providers, mocks, fake item stores or Word substitutes.
 * Uses public synthetic data from res11_zotero_interop_fixture.py only.
 */
describe('Resonance actual Zotero interoperability', function () {
    this.timeout(90000);
    let win;
    let directory;
    let fixture;
    let receipt;
    const translators = {
        ris: '32d59d2d-b65a-4da4-b0a3-bdd3cfb979e7',
        'csl-json': 'bc03b4fe-436d-4a1f-ba59-de4d2d7a63f7'
    };

    function pathHash(path) {
        const file = Zotero.File.pathToFile(path);
        const stream = Cc['@mozilla.org/network/file-input-stream;1'].createInstance(Ci.nsIFileInputStream);
        stream.init(file, 0x01, 0, 0);
        const digest = Cc['@mozilla.org/security/hash;1'].createInstance(Ci.nsICryptoHash);
        try {
            digest.init(digest.SHA256);
            digest.updateFromStream(stream, -1);
            return Array.from(digest.finish(false), c => c.charCodeAt(0).toString(16).padStart(2, '0')).join('');
        }
        finally {
            stream.close();
        }
    }

    function fileHash(name) {
        return pathHash(OS.Path.join(directory, name));
    }

    async function read(name) {
        return Zotero.File.getContentsAsync(OS.Path.join(directory, name));
    }

    async function write(name, value) {
        await Zotero.File.putContentsAsync(OS.Path.join(directory, name), value);
    }

    async function fields(item) {
        // Citation/export serialization reads tags, collections and relations
        // as well as bibliographic fields. Reload those persisted data types
        // after unload(), just as Zotero's own item consumers do.
        for (const kind of ['creators', 'tags', 'itemData', 'childItems', 'collections', 'relations']) {
            await item.loadDataType(kind);
        }
        assert.lengthOf(item.getNotes(), 0, 'No private Resonance note may enter Zotero');
        assert.lengthOf(item.getAttachments(), 0, 'Metadata interchange does not attach source files');
        const creators = item.getCreators();
        assert.isTrue(creators.every(creator => creator.creatorTypeID === Zotero.CreatorTypes.getID('author')));
        return {
            title: item.getField('title'),
            authors: creators.map(creator => creator.fieldMode === 1 || !creator.firstName
                ? creator.lastName : creator.lastName + ', ' + creator.firstName),
            item_type: Zotero.ItemTypes.getName(item.itemTypeID),
            year: item.getField('date'),
            publisher: item.getField('publisher') || '',
            edition: item.getField('edition') || '',
            volume: item.getField('volume') || '',
            doi: item.getField('DOI') || '',
            // Zotero formats ISBN display with registration-group hyphens.
            // Compare the same canonical identity Resonance stores, while
            // preserving the unmodified native display separately below.
            isbn: (item.getField('ISBN') || '').replace(/[ -]/g, ''),
            url: item.getField('url') || '',
            abstract: item.getField('abstractNote') || ''
        };
    }

    function render(items) {
        const style = Zotero.Styles.get('http://www.zotero.org/styles/apa');
        assert.isOk(style, 'Pinned bundled APA style must be installed');
        const engine = style.getCiteProc('en-US', 'text');
        try {
            engine.updateItems(items.map(item => item.id));
            const bibliography = engine.makeBibliography();
            assert.lengthOf(bibliography[1], 2, 'Both editions must remain separate bibliography entries');
            assert.deepEqual(bibliography[0].entry_ids.flat().map(String).sort(),
                items.map(item => String(item.id)).sort());
            const citations = items.map(item => engine.previewCitationCluster({
                citationItems: [{ id: item.id }], properties: {}
            }, [], [], 'text'));
            assert.include(citations[0], '2021');
            assert.include(citations[1], '2024');
            assert.include(bibliography[1].join('\n'), '2nd ed.');
            return { citations, bibliography: bibliography[1],
                entry_ids: bibliography[0].entry_ids, style: style.styleID };
        }
        finally {
            engine.free();
        }
    }

    async function exported(items, inputFormat, format, afterEdit) {
        const name = inputFormat + '-returned-' + (afterEdit ? 'edited-' : '')
            + format + (format === 'ris' ? '.ris' : '.json');
        const translation = new Zotero.Translate.Export();
        // Zotero's ItemGetter consumes the supplied queue with shift(). Each
        // independent export needs its own array of the same persisted items.
        translation.setItems(items.slice());
        translation.setLocation(Zotero.File.pathToFile(OS.Path.join(directory, name)));
        translation.setTranslator(translators[format]);
        translation.setDisplayOptions({ exportCharset: 'UTF-8', exportNotes: false, exportFileData: false });
        await translation.translate();
        const content = await read(name);
        assert.isAbove(content.length, 20, 'The actual translator must emit the output');
        assert.notInclude(content, 'RESONANCE_PRIVATE_');
        return { file: name, format, after_edit: afterEdit, sha256: fileHash(name) };
    }

    before(async function () {
        directory = Services.env.get('RESONANCE_INTEROP_DIR');
        assert.isNotEmpty(directory, 'Use the authorized synthetic qualification directory');
        const fixtureText = await read('fixture.json');
        fixture = JSON.parse(fixtureText);
        assert.equal(fixture.schema, 'res11-zotero-interoperability-fixture/1');
        assert.equal(fixture.zotero_commit, '0bb71e3d9a14b5f1ccfe71c71f246c7b310de948');
        const installedTranslators = {};
        for (const [format, id] of Object.entries(translators)) {
            const translator = await Zotero.Translators.get(id);
            assert.isOk(translator, 'The real bundled translator is required: ' + format);
            assert.equal(translator.label, format === 'ris' ? 'RIS' : 'CSL JSON');
            installedTranslators[format] = { id, sha256: pathHash(OS.Path.join(
                Zotero.getTranslatorsDirectory().path, translator.label + '.js')) };
        }
        await Zotero.Styles.init();
        win = await loadZoteroPane();
        receipt = {
            schema: 'res11-zotero-runtime/1', status: 'RUNNING',
            product_commit: fixture.product_commit, zotero_commit: fixture.zotero_commit,
            fixture_sha256: fileHash('fixture.json'), zotero_version: Zotero.version,
            gecko_version: Services.appinfo.platformVersion,
            process_id: Services.appinfo.processID,
            native_executable: Services.dirsvc.get('XREExeF', Ci.nsIFile).path,
            translators: installedTranslators,
            actual_ui_import: false, actual_sqlite_reload: false, actual_citeproc_refresh: false,
            word_com: 'NOT_RUN', nvda: 'NOT_RUN', application_restart: 'NOT_RUN', cases: []
        };
    });

    for (const inputFormat of ['ris', 'csl-json']) {
        it('imports, renders, exports, edits and reloads ' + inputFormat + ' in the actual app', async function () {
            const input = fixture.inputs.find(row => row.format === inputFormat);
            assert.equal(fileHash(input.file), input.sha256);
            await win.Zotero_File_Interface.importFile({
                file: Zotero.File.pathToFile(OS.Path.join(directory, input.file)),
                createNewCollection: true
            });
            const name = input.file.replace(/\.[^.]+$/, '');
            const collections = Zotero.Collections.getByLibrary(Zotero.Libraries.userLibraryID)
                .filter(collection => collection.name === name);
            assert.lengthOf(collections, 1, 'Import must create its ordinary Zotero collection');
            let items = collections[0].getChildItems().sort((a, b) =>
                a.getField('edition').localeCompare(b.getField('edition')));
            assert.lengthOf(items, 2);
            const before = await Promise.all(items.map(fields));
            const isbnDisplayBefore = items.map(item => item.getField('ISBN'));
            assert.deepEqual(before, fixture.expected, 'Every declared publication field must survive import');
            const keysBefore = items.map(item => item.key);
            assert.notEqual(keysBefore[0], keysBefore[1]);
            const initialCitations = render(items);
            const outputs = [];
            for (const format of ['ris', 'csl-json']) {
                outputs.push(await exported(items, inputFormat, format, false));
            }

            // Edit a real imported item, save its database transaction, then
            // discard the item cache. Reload is explicitly not an app restart.
            const edited = items.find(item => item.getField('edition') === fixture.edit.edition);
            edited.setField('title', fixture.edit.title);
            await edited.saveTx();
            const ids = items.map(item => item.id);
            assert.equal(await Zotero.DB.valueQueryAsync(
                'SELECT COUNT(*) FROM items WHERE itemID IN (?, ?)', ids), 2);
            Zotero.Items.unload(ids);
            items = await Promise.all(ids.map(id => Zotero.Items.getAsync(id)));
            const after = await Promise.all(items.map(fields));
            const isbnDisplayAfter = items.map(item => item.getField('ISBN'));
            const expected = JSON.parse(JSON.stringify(fixture.expected));
            expected[1].title = fixture.edit.title;
            assert.deepEqual(after, expected, 'Saved metadata must reload from actual SQLite');
            assert.deepEqual(items.map(item => item.key), keysBefore);
            const updatedCitations = render(items);
            assert.notDeepEqual(updatedCitations.bibliography, initialCitations.bibliography,
                'Actual citation engine must refresh the edited reference');
            assert.include(updatedCitations.bibliography.join('\n'), fixture.edit.title);
            outputs.push(await exported(items, inputFormat, 'csl-json', true));
            await write(inputFormat + '-citation-refresh.json', JSON.stringify({
                before: initialCitations, after: updatedCitations, quotation_locator_claim: false
            }, null, 2) + '\n');
            receipt.cases.push({ input_format: inputFormat, input_sha256: input.sha256,
                records_before_edit: before, records_after_reload: after,
                isbn_display_before: isbnDisplayBefore, isbn_display_after: isbnDisplayAfter,
                item_keys_before: keysBefore, item_keys_after: items.map(item => item.key), exports: outputs });
        });
    }

    after(async function () {
        if (receipt && receipt.cases.length === 2) {
            receipt.status = 'PASS';
            receipt.actual_ui_import = true;
            receipt.actual_sqlite_reload = true;
            receipt.actual_citeproc_refresh = true;
            await write('zotero-runtime.json', JSON.stringify(receipt, null, 2) + '\n');
        }
        if (win) win.close();
    });
});
