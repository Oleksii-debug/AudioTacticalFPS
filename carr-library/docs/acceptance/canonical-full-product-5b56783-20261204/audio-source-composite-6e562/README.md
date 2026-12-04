# Recovered complete original audio failure records

These are the ten exact files retained by cancelled run 47274699150 / job 144845511500. The original stdout is complete as retained, including CRLF. It is not a complete pytest execution: 25,143 were collected, 24,038 started, and 24,037 case-end markers appeared before cancellation. The exact 141 FAILED node IDs and source/runtime authority are in failure-inventory.json. No final traceback summary, JUnit XML or pytest exit record was retained.

recovery.json binds the original artifact and all four GET-only readback jobs to each original file's complete length and SHA256. Retrieval success does not change the original execution outcome. Product remains 5b56783f2dd51f487f63f9a2bc7a83c9eaa4a3ec with the two reviewed QA-only changes at 6f3bef26a158cdf288d592e7f5abba66f9dc96d6.

The full stdout additionally appears in ten lossless raw parts under stdout-parts/, bounded below1MiB for connector readback. recovery.json gives their exact offsets/lengths/hashes. Concatenate in numbered order without adding or removing any bytes.
