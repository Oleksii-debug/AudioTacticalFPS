# Джерела для інструкції встановлення

Точний код: `2adac96b248a8069cb4827fdd2613ec084357b9d`; це перевірка вихідного коду, а не отриманого пакета. Фактичний артефакт ще не отримано. Три файли з назвами EXPECTED/OPTIONAL створені тільки з чинних генераторів тексту; вони не є доказом виконаного встановлення.

## Як встановити на новому комп’ютері

`Setup.cmd` уже має повний маршрут: запит YES, завантаження й перевірка офіційного Microsoft Visual C++ x64, звичайне вікно Microsoft/UAC, перевірка System32 і перехід до `Install.cmd`. За кодом3010 він зупиняється до встановлення програми; після перезавантаження відкривають той самий Setup.cmd. `SetupOnThisPC.cmd` є окремим одним запускним файлом для початкового незміненого комплекту: створює нове локальне встановлення з допоміжними бібліотеками та FFmpeg.

`ResonanceSetup.exe` має іншу поведінку: його maintenance helper запускає лише install_windows.py. Не можна обіцяти, що цей EXE сам підготує відсутні системні компоненти. Чинний INSTALLER_SCOPE це обмеження зберігає. Звичайний шлях Setup.cmd і окремий шлях SetupOnThisPC вже передбачають підготовку компонентів; змінювати заморожений код для самого існування такого запускного файла не потрібно.

## Посилання на точний код

- [Назви архівів і вибір звичайного майстра](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/2adac96b248a8069cb4827fdd2613ec084357b9d/carr-library/packaging/create_delivery.py#L594-L650).
- [Генерований текст для звичайного й локального встановлення](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/2adac96b248a8069cb4827fdd2613ec084357b9d/carr-library/packaging/create_delivery.py#L401-L452).
- [Запуск підготовки Microsoft із Setup.cmd](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/2adac96b248a8069cb4827fdd2613ec084357b9d/carr-library/packaging/Setup.cmd#L1-L26).
- [Запит згоди, перевірка System32 та обробка перезапуску](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/2adac96b248a8069cb4827fdd2613ec084357b9d/carr-library/packaging/setup_local_native.py#L388-L527).
- [Єдиний запускний файл SetupOnThisPC.cmd](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/2adac96b248a8069cb4827fdd2613ec084357b9d/carr-library/packaging/SetupOnThisPC.cmd#L1-L12).
- [Нова локальна папка й перевірка Windows x64](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/2adac96b248a8069cb4827fdd2613ec084357b9d/carr-library/packaging/setup_local_install.py#L198-L212).
- [Окреме встановлення, FFmpeg і повідомлення про запуск](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/2adac96b248a8069cb4827fdd2613ec084357b9d/carr-library/packaging/setup_local_install.py#L406-L562).
- [Місце встановлення EXE та пункти меню Пуск](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/2adac96b248a8069cb4827fdd2613ec084357b9d/carr-library/packaging/windows_installer/setup.iss.in#L1-L45).
- [Прямий виклик офлайн-інсталятора з EXE](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/2adac96b248a8069cb4827fdd2613ec084357b9d/carr-library/packaging/windows_installer/maintenance.py#L409-L437).
- [Наявна користувацька інструкція, дані й клавіші](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/2adac96b248a8069cb4827fdd2613ec084357b9d/carr-library/docs/START_UK.txt#L8-L89).
- [Збереження мови інтерфейсу й головні команди](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/2adac96b248a8069cb4827fdd2613ec084357b9d/carr-library/src/carr_library/ui/desktop_app.py#L699-L819).
- [Точні українські назви пунктів меню](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/2adac96b248a8069cb4827fdd2613ec084357b9d/carr-library/src/carr_library/ui/menu_localization.py#L1-L122).
- [Пошук команди та вибір мови](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/2adac96b248a8069cb4827fdd2613ec084357b9d/carr-library/src/carr_library/ui/keyboard_settings.py#L710-L727).
- [Межі сценарію перевірки реальної клавіатури й NVDA](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/2adac96b248a8069cb4827fdd2613ec084357b9d/carr-library/scripts/windows_nvda_smoke.py#L260-L332).
- [Поточний сценарій локального встановлення](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/2adac96b248a8069cb4827fdd2613ec084357b9d/.github/workflows/resonance-canonical-focused-product.yml#L1020-L1100).
- [Обмеження EXE та склад переданого комплекту](https://github.com/Oleksii-debug/AudioTacticalFPS/blob/2adac96b248a8069cb4827fdd2613ec084357b9d/.github/workflows/resonance-canonical-focused-product.yml#L1381-L1455).
