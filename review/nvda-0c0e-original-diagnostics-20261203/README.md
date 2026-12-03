# Original guarded NVDA SignTool diagnostic collected

Read-only [collector run 47103119340 / job 144241736293](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47103119340/job/144241736293), exact collector 7260ff5e8ab672ff580c28b7d7a53adef4d6b74b, completed successfully. It downloaded and independently hashed the complete original artifact 15715524282: 1,362,201 bytes, SHA256 e973cf7f2b635d1c1ee7874b64fbf529fba652b4517d79087e2fe75e3e962dcc. It verified the nine fixed members' CRCs and the eight command-file hashes printed by the original run, then checked request/process/preparation agreement. No signature command or driver installation was repeated.

The original INF stderr is exactly:

    SignTool Error: The /o option is incompatible with the /pa option.

The original terminator is CR CR LF. The file is 69 bytes with SHA256 28969f1298272f62afac01f1f1d371f626eb533b82d2238b6cd01d3786fa552e. The actual retained request still contains /kp /v /o 2:10.0.20348 /c followed by the exact CAT and INF paths. This is an observed option-compatibility diagnostic; it is not a certificate-chain verdict.

The earlier standalone CAT /kp command exited zero and its original output states one successfully verified file, zero warnings and zero errors, with the Microsoft Windows Hardware Compatibility Publisher chain. The INF command exited one, and original preparation stopped before installation. The original NVDA run remains FAIL; native NVDA and rendered audio remain NOT_RUN.

All four original stdout/stderr texts are retained under their original leaf names. They contain only ASCII characters and their decoded lengths exactly equal their independently checked original byte counts, so UTF-8 writing preserves every byte, including the unusual CR CR LF endings and empty streams. original-collector-job.log retains the complete 49,136-character decoded job log. The observation JSON files are readable parsed copies of printed records, not claims of byte-identical original JSON serialization.

The collector also retained the complete original ZIP in its new uploaded artifact 15717079448. That collector artifact's API metadata is saved here; it was not independently downloaded a second time in this session. This collection supplies original diagnostic evidence only and grants no installation or runtime authority.
