# Точний timeout owner86f і передавання фінального керування

## Що завершилося

[Owner run47513706052](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47513706052), attempt1, job145654467453, head `86f04a1eef91e73a1db2989d3e2fed4477734f0c` завершився **FAIL** о12:21:58 UTC 5грудня2026. Причина — 25-хвилинний ліміт агрегованого кроку встановленого native/runtime приймання. Далі focused69, parity, NVDA text і прямий ZIP/sidecar delivery не виконувалися. Архів продукту не створений.

Повний оригінальний evidence artifact має ID15932725893,697323bytes і SHA256 `276f119be7db91701979f17ac5cc9de9ee415649e982828f7b85d641571421c6`; він був не прострочений під час перевірки, expiry2027-01-04T12:21:50Z. Оригінал та decoded job log збережені приватно. У цьому пакеті лише авторська хронологія, результати аналізу та хеші.

## Що доводить хронологія

Крок почався11:56:48 UTC. Команда `ci_check.py --installed --jobs 2` вибрала134 whole modules.133 завершилися з4301PASS,0failed,0skipped. Модуль `tests/audio/test_omnivoice_output_authority.py`, selector129/134, оголосив RUN о12:19:54.4665235Z. Провайдер зупинив увесь крок о12:21:49.8788902Z — через115.412367секунди після його початку.

Власний deadline модуля залишався600секунд. Його встановлений результат, JUnit та завершення cleanup відсутні: це не PASS і не доведене зависання. `ci_check` віддає приватний child spool після підтвердження quiescence, тому проміжного виконання testcase в отриманому журналі немає. Той самий модуль у source-SAPI перевірці цього самого86f почався11:52:34.2577788Z і завершився11:56:32.4984535Z:111PASS,elapsed238.25s. Цей окремий source результат збережений у своїй сфері; він не підміняє незавершений installed результат.

Підтверджений висновок: зовнішній25-хвилинний крок обірвав модуль, поки його власний бюджет ще не вичерпався. Нове значення timeout цим оглядом не призначено.

## Інший owner уже виконується

Окремий [run47517825353](https://github.com/Oleksii-debug/AudioTacticalFPS/actions/runs/47517825353) стартував12:05:53Z, до завершення86f. Його head `8ff9c9265a697cd0b6306f83e9ae375081f975a3`, tree `8d8af17bf27a0ab95ca5db15ff959ba7462bc26a`, має sole parent `7b34a90be005cdd93d07347c3a1ba652d663f95c`. Цей source має два parents; це інша гілка походження, ніж окремий direct-fd94 complete-source receiver.

Під час єдиного snapshot job145667208725 виконував assembly після успішного source-contracts кроку. Його owner workflow **побайтово тотожний86f**: той самий installed25min, sourceSAPI20min, job240min, source109/installed134 ordinary selectors і focused69/3441. Зміни від86f стосуються лише source/product pins у двох controls. Фінальний результат цього іншого run тут не спостерігався.

Поточний source7b34 має0/6 точних9b5 postimages та0/16 поточних67c native postimages. Зокрема Save/Save All та literal guard досі мають відомі старі preimages, а вісім нових native helper/test paths відсутні. Тому результати8ff треба зберігати під його власною ідентичністю; вони не означають приймання фінального5a72+9b5+67c.

## Наступна дія вже визначена

Чинний final-source автор прийняв receiving-manifest для67c поверх9b5; чинний fd94 preparer також активно змінюється. Нового composer/planner не створено. Раніше спостережуваний nlink2 наad163 не маскується: поточний clean5a72 має nlink1 для всіх шести незалежно повторно оглянутих файлів; наявний авторський preflight також фіксує6011 ordinary single-link files. Нового43-case health PASS цей огляд не приписує. Наявний шлях collector PRIVATE_GIT_ARCHIVE вже створює свіжі окремі файли.

**Одна рекомендована дія для чинного control preparer через root:** підготувати явну finite-корекцію розкладу step13 на основі остаточного списку routes і цієї виміряної хронології, зберегти початкові селектори/порядок, jobs2,600s per-module,16MiB spool caps, native-family cleanup та всі product/Stop/speech/PCM guards, а потім отримати завершені оригінальні outcomes у фінальному owner. SourceSAPI20min — окрема вже прийнята межа.

301 є попереднім inventory, а не назавжди фіксованим остаточним числом:67c додає чотири whole-module identities та один окремий зовнішній CLI contract. Їх сумісність і остаточне collection/routing уже належать чинним source/media/control виконавцям. Цим оглядом не змінено producer refs, jobs, продукт або чужі worktrees; raw logs не опубліковані.
