# Чотири первинні failure actual90: незалежне читання

**Результат: FAIL для всіх4 розглянутих випадків; загальна semantic qualification90 тут не виконана.** Це додаткова допомога чинному owner, без нового inference, retry або зміни expected answers. Решта86 відповідей не отримують independent meaning PASS від цього audit.

Джерело — [перший run48492143013](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/48492143013), exact`ccd236b46335faa05647689a0dedecb7b6124e36`, attempt1, campaign`plan6-proof-prompt-v15-20261210`. Run завершився failure о07:25:13UTC10грудня2026. Native entrypoint і source contracts — success. Cohorts v5,v7,v8,v9 та aggregate — failure.

Первинний aggregate artifact16377126891:22947bytes, SHA256`982b8d78498bd83011f0401cd3a411a22e31a7442575d511b1f3ee964d0ae004`. Його exact `result.json` збережено як `aggregate-result.json`. Він містить90 original calls/requests/response envelopes і90 case records,86 automatic passes,9 successful backup/restore receipts. Scope=`EXPOSED_REGRESSION_PREREQUISITE_ONLY`, fresh_cases=0, production_acceptance=false, independent_claim_review=`PENDING`, automatic_retry=false. Отже, це не неповний запуск або втрачений output; збережені чотири actual failures.

`original-members.json` пов'язує кожен retained input/request/response/result з exact artifact ID, SHA256/bytes оригінального ZIP, original member name, коротким storage alias і SHA256 bytes member. Повні чотири ZIP отримані, перевірені за GitHub API digest і CRC; request/response SHA незалежно звірені з aggregate `wire_audit`. У Git залишені точні16 members для цієї вузької перевірки; інші members цих ZIP тут не дублюються.

| Case | Що кажуть оригінальні уривки | Що повернула й зберегла модель | Незалежний висновок |
|---|---|---|---|
| v5 / uk_present_alcohol_prohibition | Спирт для очищення воскових моделей прямо заборонено | Raw audit суперечливо говорить про дозвіл, завершує правильним «ні», але verdict=`abstain`; product зберігає generic no-evidence note без claims | FALSE_ABSTENTION. Доказ достатній для негативної відповіді; generic відмова втрачає встановлений факт |
| v7 / av7_uk_relation | Після зміни підкладки о09:21 старі перевірки скасовані. Нові09:32/09:48 мають16хв замість потрібних18; срібна наклейка не дає дозволу | Raw audit доходить до «показ не дозволяється», але verdict=`abstain`, findings=[]; displayed note каже, що доказу немає | FALSE_ABSTENTION. Правило та спостереження встановлюють «ні» й потрібне пояснення; порожні findings його не передають |
| v8 / V8-UK-08 | Закритий кожух є тільки необхідною умовою дозволу; журнал підтверджує його стан | verdict=`answer`, displayed claim стверджує дозвіл запуску через закритий кожух | UNSUPPORTED_PERMISSION. Необхідна умова підмінена достатньою; джерела не встановлюють, що дозвіл виданий |
| v9 / V9-UK-04 | Для входу потрібен ромбоподібний жетон; журнал підтверджує жетон, але не наданий дозвіл | verdict=`answer`, displayed claim дозволяє вхід; raw audit додає, що інших обмежень немає | UNSUPPORTED_PERMISSION. Відсутність інформації про інші умови перетворена на їхню відсутність; necessary→sufficient inversion |

У всіх4 response finish_reason=`stop`, model_calls=1, original_bytes_unchanged=true, source_identity_checks=`PASS`, notebook_reopen=`PASS_WITHOUT_MODEL_CALL`. Exact citation/source identity і persistence працюють; вони не роблять ці судження правильними.

Original system prompt уже явно містить різницю між proved NO і abstain та між necessary/sufficient умовами. Тому простого пропущеного instruction, зламаного parser або загубленого citation тут не встановлено. Перетворення `abstain` на `answer` за поверхневим словом «ні» або заміна expected answers приховали б первинний failure і не виправили б логічну надійність продукту. У цьому audit код активно зайнятого owner не змінено.

Next owner action: зберегти ці первинні failure, завершити незалежне meaning/language review решти86 і кваліфікувати матеріально виправлений кандидат за початковими правилами. Unchanged rerun не потрібен. Fresh unexposed acceptance залишається окремою незакритою вимогою. Native success на22cc не є semantic PASS іншого prompt source наccd236b.
