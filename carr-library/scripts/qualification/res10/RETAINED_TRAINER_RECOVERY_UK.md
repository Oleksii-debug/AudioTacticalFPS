# RES-10 — відновлення Tesseract trainer зі збереженої контрольної точки

Base: 4c88ab0e30f0fc7d02974975c052d3c0368c5672. Donor: #1975 / 04b427e1d06370dc6b6daf7e8e97643fa09e8c14, Actions 47316983017. Лише діагностичний інструмент; виробничі OCR моделі та конвеєр не змінено.

DONE — усі чотири архіви з GitHub Actions (15833310922, 15831844270, 15833006285, 15831789327) незалежно отримано, SHA256/CRC та точні ліцензійні blobs перевірено. Шість моделей відповідають квитанціям. Локальний Tesseract 5.5.0: 992 справжні native calls, 1248/1248 raw matches із Tesseract 5.3.4 CI. Дев'ять наявних regression cases PASS.

DONE — підтверджено методологічний дефект: експортований recognizer починає лічильники з нуля; --continue_from із full checkpoint та новим output prefix не доводить відновлення стану тренера. Перервано першу спробу після 200 збережених ітерацій (помилкова верхня межа 9300); друга спроба повідомила 100 ітерацій без restore marker. Справжнє відновлення через скопійований full checkpoint, який відповідає output prefix, дало "Successfully restored trainer from ukr-resume/recovery/adapt_checkpoint" і "At iteration 4/300/300" та exit 0. Новий helper блокує відсутній/змінений checkpoint, невалідну межу, відсутній/чужий marker та скидання лічильника. 7/7 локальних тестів PASS; native log прийнято, неправильний log відхилено.

Додаткове локальне навчання: 48 нових контрастних рядків, 192 перевірені входження, 12 LSTMF. Відновлена модель SHA256 6e05fc1345801c9d76209574865ed830efdd9ee0ac4c6baa8c982ae5cd355f28. Full checkpoint SHA256 199c855d3ca7a5b6db58be8d2d920ee8b6c029f4da2c0e7a022b17eec324712f. Нейронний компонент змінився, три DAWG, recoder, unicharset і version побайтово ідентичні. Повторно використано чинні native sample, training_receipt та незалежні metric helpers. На 48 нових рядкових зображеннях (12 текстів, 2 шрифти, 2 умови) 2/1536 -> 0/1536 CER; 48/48 Ґ/ґ у parent і candidate. На старому development-корпусі рядки 10/816 -> 13/816, сторінки 10/3252 -> 12/3252; 4 false Ґ substitutions лишаються. NOT_QUALIFIED; цей контроль не є незалежним після повторного використання. Не реєструвати модель.

Порівняння PSM 7 -> 13 на тих самих рядках: UK 1.225% -> 89.338%; SK 1.335% -> 94.296%. Не змінювати production segmentation на підставі цих даних. PSM 3/6 збережені.

Локальний source/test blob: ddb36d2587a29fd3877cab18689e556a00f369f5 / 9357f04b42bd2550160306aeee95f9d53d1b134a.
Команди: python -B -m unittest -v test_ocr_retained_checkpoint; native lstmtraining --continue_from parent.lstm --traineddata exact-parent --train_listfile train.list --max_iterations 300 --target_error_rate 0.0001 --max_image_MB 128 --model_output recovery/adapt. Existing prefix checkpoint is required; no reset_learning_rate on restoration. All native export commands exit 0.
NOT_RUN: current integrated product, Windows, actual NVDA, final build/install. New helper tested in isolation; wiring into donor workflow and independent native CI pending.

Evidence package SHA256 ffbabfe575df9fc1175e414d19a5beabf26ca88d0e0959f46220cf02d3a099e2. Quarantined model/checkpoint package SHA256 29597b8ff95144484890902efb838d0943b28796c2aa9560c7333e3b3ec79324. These are local diagnostic packages, not repository assets or production release.
