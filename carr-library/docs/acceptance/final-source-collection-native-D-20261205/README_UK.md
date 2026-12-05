# Точний Windows collection для native D

**DONE — COLLECTION_ONLY**, public D `afe3c272f396809e9d04732f609d53d0e5a68fbe`, tree `e433dcffe25ef8592fc3836cde613559a8505554`. [Фактичний Windows run 47516824462](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47516824462), job `145664118296`, attempt 1, завершився SUCCESS.

Оригінальний артефакт `15930948083` містить усі 143 записи. ZIP — 669874 байти, SHA256 `f8581565397174bae316827faf12670912f7934b73b5e7ec5573f6cc654a5e5f`; головний JSON збережений усередині без перекодування: 3712474 байти, SHA256 `8e6b24be3001292bfbd0954fa1fe00240e4145ead68bdea586fcae0adda567bc`. Поряд із ZIP збережені оригінальний run API, provider job/artifact fields і provenance.

Незмінний `final_source_collection_binding.py` перевірив точний commit/tree, 71 початковий план, усі node IDs, 298 selected modules та повну карту 872 production/config/test/tool inputs. Результат: 69 focused-модулів / 3441 випадок; bulk A 7060 + B 121 = 7181, зі збереженням 243 selector occurrences. Seven-audio — 1006; final-regression — 142. Лічильники й хеші вузлів виведені з оригінальних records, а не перенесені з R2.

Цей новий collection потрібний через справжню зміну порядку створення native підпису library chooser у `workspace_shell.py`. Попередній R2 збережено окремо. Collection не запускає тести чи програму, не надає installed/native/CMD PASS і не замінює повні producer gates на прямому C2.
