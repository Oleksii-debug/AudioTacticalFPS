param(
    [Parameter(Mandatory=$true)]
    [ValidateSet('Install','Start')]
    [string]$Action
)
$ErrorActionPreference = 'Stop'
$code = 1
try {
    [Console]::WriteLine('MADLAD7 v2 EN/UK — локальний перекладач / local translator')
    [Console]::WriteLine('Введіть папку встановленої програми, яка містить .venv.')
    [Console]::WriteLine('Enter the installed application folder containing .venv.')
    [Console]::WriteLine('Порожній рядок — скасувати / Empty input cancels.')
    $answer = [Console]::ReadLine()
    if ([string]::IsNullOrWhiteSpace($answer)) { $code = 0 }
    else {
        $application = [System.IO.Path]::GetFullPath($answer.Trim())
        $python = [System.IO.Path]::Combine($application, '.venv\Scripts\python.exe')
        $marker = [System.IO.Path]::Combine($application, '.venv\.installation-complete')
        $helper = [System.IO.Path]::Combine($PSScriptRoot, 'tools\madlad7-v2-setup\setup_madlad7_translation.py')
        if (-not [System.IO.File]::Exists($python) -or -not [System.IO.File]::Exists($marker)) {
            throw 'Завершіть встановлення програми або вкажіть правильну папку. / Finish application installation or choose its correct folder.'
        }
        if (-not [System.IO.File]::Exists($helper)) {
            throw 'Набір MADLAD7 v2 EN/UK неповний. Розпакуйте його повністю. / The MADLAD7 v2 EN/UK kit is incomplete. Extract the complete kit.'
        }
        if ($Action -eq 'Install') {
            & $python '-I' '-B' '-X' 'utf8' $helper '--interactive'
        }
        else {
            & $python '-I' '-B' '-X' 'utf8' $helper '--start-interactive'
        }
        $code = $LASTEXITCODE
    }
}
catch {
    [Console]::Error.WriteLine('Не виконано / Not completed: ' + $_.Exception.Message)
    $code = 1
}
[Console]::WriteLine('Натисніть Enter, щоб закрити / Press Enter to close.')
[void][Console]::ReadLine()
exit $code
