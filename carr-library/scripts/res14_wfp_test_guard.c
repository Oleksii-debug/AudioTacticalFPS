/* Test-only WFP guard for a disposable GitHub-hosted Windows runner.
 * No persistent objects, no global firewall policy change, no application build.
 * https://learn.microsoft.com/windows/win32/api/fwpmu/nf-fwpmu-fwpmengineopen0
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <rpc.h>
#include <objbase.h>
#include <initguid.h>
#include <fwpmu.h>
#include <stdio.h>
#include <wchar.h>

static int env_is(const wchar_t *key, const wchar_t *value) {
    wchar_t buffer[256];
    DWORD n = GetEnvironmentVariableW(key, buffer, 256);
    return n > 0 && n < 256 && wcscmp(buffer, value) == 0;
}

static int admitted_target(const wchar_t *target, wchar_t *full) {
    wchar_t root[MAX_PATH], normalized[MAX_PATH];
    DWORD n = GetEnvironmentVariableW(L"RUNNER_TOOL_CACHE", root, MAX_PATH);
    DWORD length, attrs;
    if (!env_is(L"GITHUB_ACTIONS", L"true") ||
        !env_is(L"RUNNER_ENVIRONMENT", L"github-hosted") ||
        !env_is(L"CARR_RES14_WFP_TEST", L"1") || !n || n >= MAX_PATH)
        return 0;
    n = GetFullPathNameW(root, MAX_PATH, normalized, NULL);
    length = GetFullPathNameW(target, MAX_PATH, full, NULL);
    if (!n || n >= MAX_PATH || !length || length >= MAX_PATH) return 0;
    while (n && normalized[n-1] == L'\\') normalized[--n] = L'\0';
    if (length <= n || _wcsnicmp(normalized, full, n) || full[n] != L'\\') return 0;
    if (_wcsicmp(wcsrchr(full, L'\\') + 1, L"python.exe")) return 0;
    attrs = GetFileAttributesW(full);
    return attrs != INVALID_FILE_ATTRIBUTES &&
        !(attrs & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT));
}

static DWORD add_block(HANDLE engine, const GUID *layer, const GUID *sublayer,
                       FWP_BYTE_BLOB *app) {
    FWPM_FILTER0 filter = {0};
    FWPM_FILTER_CONDITION0 condition = {0};
    condition.fieldKey = FWPM_CONDITION_ALE_APP_ID;
    condition.matchType = FWP_MATCH_EQUAL;
    condition.conditionValue.type = FWP_BYTE_BLOB_TYPE;
    condition.conditionValue.byteBlob = app;
    filter.displayData.name = L"RES14 CI temporary exact-executable deny";
    filter.layerKey = *layer;
    filter.subLayerKey = *sublayer;
    filter.weight.type = FWP_EMPTY;
    filter.numFilterConditions = 1;
    filter.filterCondition = &condition;
    filter.action.type = FWP_ACTION_BLOCK;
    return FwpmFilterAdd0(engine, &filter, NULL, NULL);
}

int wmain(int argc, wchar_t **argv) {
    wchar_t target[MAX_PATH];
    HANDLE engine = NULL;
    FWP_BYTE_BLOB *app = NULL;
    FWPM_SESSION0 session = {0};
    FWPM_SUBLAYER0 sublayer = {0};
    DWORD result = ERROR_SUCCESS;
    int transaction = 0;
    if (argc != 2 || !admitted_target(argv[1], target)) {
        fputs("REFUSED: test guard requires hosted CI and exact tool-cache Python\n", stderr);
        return 2;
    }
    session.displayData.name = L"RES14 CI disposable dynamic session";
    session.flags = FWPM_SESSION_FLAG_DYNAMIC;
    result = FwpmEngineOpen0(NULL, RPC_C_AUTHN_WINNT, NULL, &session, &engine);
    if (result != ERROR_SUCCESS) goto done;
    result = FwpmGetAppIdFromFileName0(target, &app);
    if (result != ERROR_SUCCESS) goto done;
    if (FAILED(CoCreateGuid(&sublayer.subLayerKey))) {
        result = ERROR_GEN_FAILURE; goto done;
    }
    sublayer.displayData.name = L"RES14 CI temporary sublayer";
    sublayer.weight = 0xFFFF;
    result = FwpmTransactionBegin0(engine, 0);
    if (result != ERROR_SUCCESS) goto done;
    transaction = 1;
    result = FwpmSubLayerAdd0(engine, &sublayer, NULL);
    if (result != ERROR_SUCCESS) goto done;
    result = add_block(engine, &FWPM_LAYER_ALE_AUTH_CONNECT_V4, &sublayer.subLayerKey, app);
    if (result != ERROR_SUCCESS) goto done;
    result = add_block(engine, &FWPM_LAYER_ALE_AUTH_CONNECT_V6, &sublayer.subLayerKey, app);
    if (result != ERROR_SUCCESS) goto done;
    result = FwpmTransactionCommit0(engine);
    if (result != ERROR_SUCCESS) goto done;
    transaction = 0;
    puts("READY");
    fflush(stdout);
    /* The parent owns this pipe. EOF (including parent exit) removes filters. */
    (void)getchar();
 done:
    if (transaction) FwpmTransactionAbort0(engine);
    if (app) FwpmFreeMemory0((void **)&app);
    if (engine) {
        DWORD close_result = FwpmEngineClose0(engine);
        if (result == ERROR_SUCCESS) result = close_result;
    }
    if (result != ERROR_SUCCESS) fprintf(stderr, "WFP error: 0x%08lx\n", (unsigned long)result);
    return result == ERROR_SUCCESS ? 0 : 1;
}
