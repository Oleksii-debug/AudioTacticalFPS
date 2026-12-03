# Підготовка Windows і встановлення Resonance

Відкрийте **Setup.cmd** у свіжо розпакованому повному комплекті. Якщо є два
архіви Application і Sources, спершу розпакуйте обидва в одну й ту саму теку.

Setup перевіряє цілісність програми. Якщо потрібен Microsoft Visual C++,
покаже короткий план. Введіть **YES**, щоб завантажити його з офіційного сайту
Microsoft. Будь-яка інша відповідь скасовує дію до завантаження.

Якщо компонент відсутній або старіший за перевірену версію, далі відкриється звичайне вікно Microsoft. Перегляньте ліцензію та підтвердьте
дозвіл Windows. Програма не приймає ліцензію за вас. Якщо потрібен перезапуск,
Resonance ще не встановлюється: перезапустіть Windows і знову відкрийте
Setup.cmd. Автоматичного перезапуску немає.

Після перевірки компонентів Setup.cmd запустить наявний перевірений install_windows.py
і створить середовище програми у цій розпакованій теці.
Дочекайтеся повідомлення про його завершення. Для запуску відкривайте
ResearchLibrary.cmd; для діагностики — CheckInstallation.cmd.

Підказки українською ввімкнено за замовчуванням. Для англійської запустіть
Setup.cmd --language en. Для технічних подробиць — Setup.cmd --details.
Журнал інсталятора Microsoft і перевірені тимчасові файли залишаються в новій
теці Resonance-Microsoft-* у тимчасовому каталозі Windows. Її адресу буде
показано після підготовки. Наявні файли та бібліотеки не замінюються.
Документи нікуди не надсилаються.

# Windows C++ prerequisite and offline installation

Open **Setup.cmd** in a freshly extracted complete Windows package. Keep both
delivery archives together and extract them into the same destination.

Setup first verifies the sealed application inventory. If the required
Microsoft Visual C++ x64 runtime is missing, it presents a short download plan and asks you to type **YES**.
Use --details to display the exact source URL and SHA-256. Any other answer stops before a download
or application installation. Research documents are not sent.

The helper downloads only Microsoft Visual C++ 14.52.37029.0 from
download.visualstudio.microsoft.com. It checks the fixed SHA-256, an ordinary
local file, a valid Windows Authenticode signature belonging to Microsoft
Corporation, and the exact file version. Downloads have a 64 MiB limit, a
600-second deadline and bounded HTTPS redirects to the same official host.

The ordinary Microsoft installer opens next. You review its license terms
yourself and respond to Windows' administrator permission prompt. The helper
supplies no quiet, passive or license-acceptance switches. It never removes an
existing Microsoft runtime, application environment or research library.

When Microsoft asks for a restart (exit 3010), Setup stops before creating the
application environment. Restart Windows and open Setup.cmd again. A restart
request is not an installation PASS. Other Microsoft errors or cancellation
also stop the application installation. The verified installer and Microsoft
log remain in the newly created Resonance-Microsoft-* folder in your Windows
temporary directory; its location is printed when preparation finishes or stops.

After successful prerequisite preparation, the helper verifies the registered
x64 version and loads both required C++ DLLs from the actual Windows system
directory. Setup then starts the existing sealed **install_windows.py** directly
with the included Python. That installer checks
the original sealed inventory again, installs its wheels offline, and requires
the existing native dependency checks and application self-test before writing
its completion marker. Open **ResearchLibrary.cmd** after installation finishes.
Use **CheckInstallation.cmd** to inspect an existing installation.

The package ships only this first-party helper and launcher. It contains no
conda C++ DLL supplement or Microsoft Redistributable EXE as a consequence of
this feature. Local prerequisite acquisition grants no redistribution right;
the existing delivery gates remain unchanged.

## Separate installation entrypoints

**Setup.cmd** prepares the official system-wide Microsoft prerequisite, then
installs the application in the extracted directory. Windows may require an
administrator to approve Microsoft's installer.

The existing **Install.cmd** remains the separate owner-local route: after its
own explicit confirmation it prepares the two pinned inputs in a new per-user
program directory, retains its installation receipt, and forwards the original
launch/check/audio commands to that directory. Completing Setup.cmd in place
also works with those same launch/check/audio commands; they recognize the
canonical completion marker before looking for a separate installation.

For the standard managed **ResonanceSetup.exe**, keep using its displayed
prerequisite instructions and the Start-menu launch, repair and uninstall
entries. Its early prerequisite check and sealed offline installation are unchanged.

## Exact source evidence

- Installer version: 14.52.37029.0 (x64).
- SHA-256: 9c02c9ed120f671b900e6b9471d890e3b2414117a7e53f4ae2e855466fa2b7c9.
- Immutable installer URL: https://download.visualstudio.microsoft.com/download/pr/78d061c5-9ef3-42ab-98ed-3309d1095dc4/9C02C9ED120F671B900E6B9471D890E3B2414117A7E53F4AE2E855466FA2B7C9/VC_redist.x64.exe
- Microsoft's WinGet manifest: https://github.com/microsoft/winget-pkgs/blob/master/manifests/m/Microsoft/VCRedist/2015%2B/x64/14.52.37029.0/Microsoft.VCRedist.2015%2B.x64.installer.yaml
- Exact manifest Git blob: 9acc8242a034d613ef17dd0129c3fb96676b2dbd.
- Official installation options and version detection: https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files
- Official download guidance: https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/

The manifest pin is acquisition evidence. Actual Windows download/signature
checks, application installation, and user-driven Microsoft UI acceptance are
reported separately by their executed qualification records.
