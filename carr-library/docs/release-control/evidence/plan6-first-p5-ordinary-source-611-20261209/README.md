# First P5 ordinary-campaign source gate: preserved failure

Source61148c6be116102deed715b9dca3d3501d772614, run48434503393, attempt1.
The first run failed during its Windows source gate. The dependent model job
was SKIPPED: there was no ordinary384 inference, acquisition or19-cohort model
campaign in this run. Both original source ZIPs and complete run/jobs API
metadata are preserved without replacement.

Ubuntu:42suites,2161PASS,0FAIL/SKIP. Windows:42suites,2159PASS,2FAIL,0SKIP.
The two failing parameter cases were final-binding and final-checkpoint of the
controlled deadline/cleanup test in test_plan6_p5_product_replay.py.
Its fake constructor supplied drive-less /inert paths. Those are absolute on
POSIX but not on Windows. The real two-resource validator correctly refused
those paths before the intended delayed final phase advanced the fake clock.

The source correction changes only three lines in that inert test: accept
pytest's tmp_path and derive the two simulated directory paths from it.
Every assertion, phase hook and product/qualifier implementation remains exact.
The corrected complete47-test module passes locally; native Windows proof is
still required from the new child source. Local tests do not establish quality.
The old test hash is39559feafb73d877ba73cb44003a0eba33d9884e334f3d48b7e16b8536db5547.
The corrected hash isf7cdd5d90fc6c03b292083ae8b5810acb5d9c6fb8f7ff9609523bffad5b3ce12.
No score, cutoff, original corpus, quality policy, source authorization or
production default changed. The original run and its failure remain immutable.
