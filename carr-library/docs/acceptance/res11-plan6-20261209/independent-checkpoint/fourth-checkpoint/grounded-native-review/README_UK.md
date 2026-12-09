# PR3668: exact784 native прийнято, b30 FAIL збережено

**Висновок: `EXACT784_NATIVE_ACCEPTED_B30_FAILURE_RETAINED`.** Це окреме приймання реального Windows keyboard/UIA/MSAA маршруту з явно синтетичним transport. Воно не замінює незалежну оцінку відповідей actual model.

## Первинні результати

| Source | Run / native job | Результат |
| --- | --- | --- |
| `b30e0b680d37d4fc596bf0431b66b1594b87ec2a` | `48332468959` / `148404397559` | EN: 5 setup checks, потім FAIL; UK не виконано |
| `784c2952e36e2dc859726e1b3568bfe3fc505181` | `48334677165` / `148412296628` | EN: 113 PASS за10.547с; UK: 113 PASS за10.140с |

[Primary b30 run](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48332468959) та [primary784 run](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48334677165). Для784 прийнято конкретний завершений native job; результат автоматично пов'язаного model job не використовується.

Оригінальні ZIPs незалежно завантажено, звірено за SHA256 та збережено:

- b30 artifact `16300562146`,4445bytes: `d8e2a1e6b9312917f49a8e75e2c0632cc34a6765ff9746cc69debc722f76fa26`.
- 784 artifact `16298374974`,33580bytes: `7b5ce2675efe06604baa1fdf321d365dae2455d6ebafdd6ca170d5fc8bc1d125`.

Усі JSON records збігаються з independently fetched primary job logs. Звірено source commit, product tree, probe, observer, validator і два безпосередньо записані runtime module hashes з exact Git revision. Логи збережено з нормалізацією CRLF/CR до LF; ZIP bytes незмінні.

## Що фактично доводить784

Кожна мова має **106 реальних native keyboard events**, **чотири відкриття/вибори/закриття меню**, **11 actual UIA/MSAA records** і **11 підтверджених native button events**. Для кожної спроби перевірено exact menu bar/HMENU, owner HWND, process та GUI thread, спостережуваний top-menu index, актуальне виділення команди й точний target перед Return. Усі epochs окремі. Source helper перед кожною клавішею вимагає власне foreground вікно.

Фактична послідовність входу: **F10 → Home → Right за спостережуваним top-menu index → Down**, далі збережений submenu Home/Down/exact-target/Return. Raw first-menu keys: `349,313,316,316,316,316,317,313,317,317,317,317,317,317,317,13`, усі з modifiers0 і тим самим owned frame. Такі самі перевірені входи є для всіх чотирьох спроб кожною мовою. Усі popup records мають власний PID/thread, а provider records — фактичні UIA/MSAA names, roles, focus і повні значення. Усі кнопки спостерігали власні native events; forced menu cleanup не знадобився.

Actual checks включають cancellation consent, generated draft та оригінальні докази, збереження, Stop без додаткової чернетки/повтору, незмінність оригінальних байтів і відновлення scope/status focus. Після native сценаріїв повний `tests/ui/test_res13_dynamic_menu_registration.py` має **222 PASS**,0 failures/skips у primary log.

## Попередній b30 збій не переписано

Єдиний raw keyboard event b30: `{key:65, modifiers:1, owner_hwnd:196928}` — попередній Alt+A. До input foreground був196928; після —66330 у тому самому observed owned GUI thread8060/process1524. Обидва observations мають flags1, menu_owner0, in_menu=false, жодного виділення й жодного wx menu event. Timeout очікування Academic menu збережено разом із загальним90.016с outcome. Назва фактичного неочікуваного вікна не записана, тому конкретний dialog не оголошено встановленим. UK не було досягнуто.

Прийнятий784 доводить F10-route; він **не заявляє успіх Alt+A**. Product, model, prompt, policy, corpus або labels цією native-only зміною не виправлялися.

## Межі source і model-кваліфікації

784 має parent **`215ce2472ab832bf9443faa9c63ebde521c9c23d`** і змінює рівно один native probe, blob `ede63f08270c9bbaee6272b44297be45923a1e02`, SHA256 `ec766f8ff233b1d74953aa89a1afb272dea5ae31d7cf83e841f0eeb31bf81e29`. Усі **35 початкових check predicates AST-ідентичні**; лише label Alt+A замінено на truthful native keyboard label. Збережені15с на очікування та90с на scenario. `GetMenuBarInfo` використовує exact owned menu та індексацію, описану [Microsoft](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getmenubarinfo), з полями [MENUBARINFO](https://learn.microsoft.com/en-us/windows/win32/api/winuser/ns-winuser-menubarinfo).

Усі інші файли215→784 byte-identical: production, codec, provider, prompt, harness, workflow, policy та cohorts. Actual service SHA256 в обох native records — `2d6fa91fc8d7f91fa6ada826ab4b76163676f2c4506cba555b75e20a10680c31`; UI — `c8d9934df4c91ef7ac875f64e755aa81b88117ef0448402be5a9e118502c4997`.

**Єдина первинна actual-model qualification authority:215/run48333768624/job148409054303.** Цей reviewer не читав її model outputs і не запускав inference. Coupled784 job148412295559 не є новою незалежною qualification і не замінює жодного першого215 output. Source identity дозволяє переносити висновок215 на незмінний service/codec/provider closure784, але сам semantic verdict лишається окремим review.

Native transport має `SYNTHETIC_NO_NETWORK`, actual model — `NOT_RUN_BY_THIS_PROBE`. Не заявляються фізична клавіатура, NVDA speech, paid vendor execution, final app build/installation або whole Plan6 DONE.

Повний review: `b30-784-native-review.json`; read-only verifier: `verify_b30_784_native_receipts.py`; original ZIPs і decoded primary logs — у цьому каталозі. Жодного нового probe, product patch, CI dispatch, model retry або remote publication цим reviewer не виконано.
