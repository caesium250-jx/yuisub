#include <windows.h>
#include <wchar.h>

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR command, int show) {
    wchar_t folder[32768];
    wchar_t line[32768];
    wchar_t python[32768];
    DWORD length = GetModuleFileNameW(NULL, folder, 32768);
    if (!length || length >= 32767) return 1;
    wchar_t *slash = wcsrchr(folder, L'\\');
    if (!slash) return 2;
    *slash = 0;
    if (swprintf(python, 32768, L"%ls\\pythonw.exe", folder) < 0 ||
        swprintf(line, 32768, L"\"%ls\" \"%ls\\app\\run.py\"", python, folder) < 0) return 3;
    SetCurrentDirectoryW(folder);
    SetEnvironmentVariableW(L"PYTHONNOUSERSITE", L"1");
    STARTUPINFOW startup = {0};
    PROCESS_INFORMATION process = {0};
    startup.cb = sizeof(startup);
    if (!CreateProcessW(python, line, NULL, NULL, FALSE, 0, NULL, folder, &startup, &process)) {
        MessageBoxW(NULL, L"The packaged Python runtime could not start.", L"YuiSub", MB_OK | MB_ICONERROR);
        return 4;
    }
    CloseHandle(process.hThread);
    WaitForSingleObject(process.hProcess, INFINITE);
    DWORD code = 0;
    GetExitCodeProcess(process.hProcess, &code);
    CloseHandle(process.hProcess);
    return (int)code;
}
