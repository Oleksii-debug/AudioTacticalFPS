# RES-02 — реальна наскрізна читалка Piper, 3 грудня 2026

**DONE (вузький source-only сценарій):** фактичний Windows Piper через штатний зареєстрований адаптер, імпортований текст, зупинка, повтор, закладка й відновлення після відкриття бібліотеки. Не приймання всього продукту.

- Прогін [47138288053 / 144366379833](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47138288053/job/144366379833), завершився success.
- Product і diagnostic SHA: `c0cbf47d989ea06aa407d7a7f08f0c28d4a1ac30`; product tree `9927c9414a8dae8404e81cd053a77526f258bd7b`.
- Piper 1.8.0, Windows x64, CPython 3.11, модель ukrainian_tts-medium-three-speakers, revision `0f820d155f56c1eff931a0089e248431b2194181`, українська (`uk`), reader speaker 0 / lada. Manifest SHA256 `7649059bc812d180ac4939673d21791b2b6a7cc34b75463f35cd33926a566f5b`. Підготовка дозволена окремою командою; інференс із offline env, Python worker audit, не kernel network deny.
- Первинний ZIP [artifact 15745525866](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47138288053/artifacts/15745525866), 1 683 642 bytes, SHA256 `0e3f5316d00804e593891c057eaa6b8d87e9afe69e0aa8a7aba17cea80616fad`, 24 унікальні entries, CRC OK. Retention до 17 грудня 2026.
- Незалежна перевірка ZIP: commit, manifest SHA256, text SHA256, WAV SHA256, exact source spans, frames, PCM16 mono 22050 Hz, non-silence. 9/9 WAV PASS; 5 файлів містять по одному значенню на PCM rail. Це не оцінка слухової якості.

| Сценарій | Frames | SHA256 |
|---|---:|---|
| lada plain | 111616 | 3b29f1d7be0105c8b36679ccbc6042cca8b38a688847a61d6e34ecfb40e3e18b |
| lada stress | 82176 | 48e883bd0f1b606eb5afa50bc7d9d021793ade11f69ad77ef25269cf76620cd3 |
| mykyta plain | 145920 | 02f066ffd0b4d29a90a459febb1ff5204983e63d9c1abb15c631260d798000e9 |
| mykyta stress | 104448 | cf8912aeb390e8c83c2130a86d80d8e1b3efefeb031040bc6bba7fee8a08c504 |
| tetiana plain | 140544 | 836f7e9cf809839d30b86890a7825aa63e4c5749d31f2ad80445e5a5a0287cca |
| tetiana stress | 99840 | 382cfe3f599741ec668b9b7a936d31c6b8cdf5cc82c5337368e9a8460fb01c82 |
| first_stopped | 39680 | dde1980c96cd4eed3269c1bc4e325e8445e62f9f02eaf94cfbf81127c4756d5e |
| first_retry | 36096 | 88198c98269321774c0bb2500f1c9c710621e575fe3fea7879466b22079a8f0b |
| second_after_reopen | 43776 | daada1531d685d1f1c1d043e451a86bd48298e2b16ddb850fe33e1ff13e33318 |

Reader: 5 cases (2 rejected missing voice / unsupported language + 3 WAV); 143.781 s, 555394 scope checks, 71 full source checks; retained original SHA256 `63c937bb36fdcfe017b8e4b82c24bd662f746bd0821821d221c6df33b761b138`. Exact first range [0,30), second [32,63). Bookmark and durable resume PASS; completion explicit test acknowledgment, not physical playback. Windows unittest 33 reader + 6 setup + 26 bundle cases, no failures. No production authorization changed in this diagnostic.

Seven full production blobs match between qualified SHA and observed shared base `27f6dbc47f0a1f9959ccc04547a9395cf2d45519`: application.py 7f601b8114b187ed6efba7822c2a66eeae627070; runtime_settings.py 7f6f2d9f978c2aeedfe8b37e6cd63396316fe90b; audio/engines.py c7c2e833d83feae405b7a80414a472c46241307a; audio/piper_module_worker.py f5df0a941b345c1807ce40dc769fec2910d4fab3; reader/live_speech.py 46fcb034b08d6fe2a478645eb85513b8a7a370bf; reader/reading_desk.py e888079dc1147a05352a5b60a34281f1d6940856; reader/reading_state.py ada140b39115589ba8dfb4dbea1aa3b0db8943e3. This is not requalification of shared HEAD.

**NOT_RUN:** actual keyboard, NVDA speech, physical playback, OmniVoice reader, compatible SAPI4, human acoustic stress review, installed desktop. Distribution NOT_CLEARED: Piper GPL-3.0-or-later, model dataset CC0-1.0; complete delivery rights separate. No final app build/install or private material. Prior failed/stalled probes retained on #1544/#1664; successful result #1672. Fresh-base candidate must run its own CI.
