*** Settings ***
Documentation     Actual installed NVDA announcements from the upstream SystemTestSpy synth boundary.
Library           OperatingSystem
Library           Process
Library           NvdaLib
Library           ResonanceNvda.py
Suite Setup       Prepare Qualification
Suite Teardown    Finish Qualification
Test Setup        Start NVDA    standard-dontShowWelcomeDialog.ini
Test Teardown     Stop Qualification Case
Test Timeout      180 seconds

*** Test Cases ***
English literature controls announce focus and state through NVDA
    [Tags]    resonance_nvda
    Qualify Literature Dialog    en

Ukrainian literature controls announce focus and state through NVDA
    [Tags]    resonance_nvda
    Qualify Literature Dialog    uk
