#include <windows.h>
#include <wchar.h>

static int failure(const wchar_t *message, int code) {
    MessageBoxW(NULL, message, L"YuiSub", MB_OK | MB_ICONERROR);
    return code;
}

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
    if (!SetCurrentDirectoryW(folder) ||
        GetFileAttributesW(L"pythonw.exe") == INVALID_FILE_ATTRIBUTES ||
        GetFileAttributesW(L"python312.dll") == INVALID_FILE_ATTRIBUTES ||
        GetFileAttributesW(L"python312._pth") == INVALID_FILE_ATTRIBUTES ||
        GetFileAttributesW(L"app\\run.py") == INVALID_FILE_ATTRIBUTES ||
        GetFileAttributesW(L"Lib\\encodings\\__init__.py") == INVALID_FILE_ATTRIBUTES ||
        GetFileAttributesW(L"Lib\\site-packages\\PySide6\\plugins\\platforms\\qwindows.dll") == INVALID_FILE_ATTRIBUTES) {
        return failure(L"找不到完整的 YuiSub 运行文件。\n请先将 ZIP 全部解压到本地文件夹，再双击其中的 YuiSub.exe。请勿只复制 EXE。", 4);
    }
    /* Only change this process and its child. Other Qt installations may set these globally. */
    SetEnvironmentVariableW(L"QT_PLUGIN_PATH", NULL);
    SetEnvironmentVariableW(L"QT_QPA_PLATFORM_PLUGIN_PATH", NULL);
    SetEnvironmentVariableW(L"QT_QPA_PLATFORM", L"windows");
    SetEnvironmentVariableW(L"QT_MEDIA_BACKEND", L"ffmpeg");
    SetEnvironmentVariableW(L"PYTHONNOUSERSITE", L"1");
    STARTUPINFOW startup = {0};
    PROCESS_INFORMATION process = {0};
    startup.cb = sizeof(startup);
    if (!CreateProcessW(python, line, NULL, NULL, FALSE, 0, NULL, folder, &startup, &process)) {
        return failure(L"无法启动内置运行环境。请确认使用 64 位 Windows，已完整解压，并且允许启动文件夹内的 pythonw.exe。", 5);
    }
    CloseHandle(process.hThread);
    WaitForSingleObject(process.hProcess, INFINITE);
    DWORD code = 0;
    GetExitCodeProcess(process.hProcess, &code);
    CloseHandle(process.hProcess);
    if (code != 0) {
        failure(L"YuiSub 意外退出。请将免安装包完整解压到新的本地目录后重试。\n如仍无法启动，请运行包内的“启动诊断.cmd”查看错误信息。", 6);
    }
    return (int)code;
}
