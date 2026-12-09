"""Run the existing pinned #1944 context qualification with native admission."""
import sys

import ocr_charset_context_probe as context
import ocr_charset_corpus as corpus
from ocr_training_admission import guarded_prepare, require_font_coverage


def configure(lang):
    meta = context.configure(lang)
    line, page, coverage = context.line, context.page, context.coverage
    extra, control = line.corpus(lang)
    groups = ((line.TRAIN_FONTS, line.TRAIN[lang] + extra),
              (line.EVAL_FONTS, line.HOLDOUT[lang] + control),
              (page.FONTS, [s for rows in page.PAGES[lang] for s in rows]),
              (coverage.FRESH_LINE_FONTS, coverage.FRESH_LINES[lang]),
              (coverage.FRESH_PAGE_FONTS, [s for rows in coverage.FRESH_PAGES[lang] for s in rows]))
    for fonts, texts in groups:
        for font in fonts:
            require_font_coverage(line.font_path(font), texts)
    return meta


def main():
    prepare = context.line.prepare_samples
    original_main = context.line.main
    original_configure = context.coverage.configure
    original_argv = sys.argv
    try:
        sys.argv = list(original_argv)
        context.line.prepare_samples = lambda *args, **kwargs: guarded_prepare(
            prepare, *args, font_sizes=corpus.FONT_SIZE, **kwargs)
        context.coverage.configure = configure
        # Invoke the identical pinned train entry and preflight, without fitting.
        if len(sys.argv) > 1 and sys.argv[1] == 'prepare-only':
            sys.argv[1] = 'train'

            def prepare_only_main():
                sys.argv.append('--prepare-only')
                return original_main()

            context.line.main = prepare_only_main
        return context.coverage.main()
    finally:
        context.line.prepare_samples = prepare
        context.line.main = original_main
        context.coverage.configure = original_configure
        sys.argv = original_argv


if __name__ == '__main__':
    main()
