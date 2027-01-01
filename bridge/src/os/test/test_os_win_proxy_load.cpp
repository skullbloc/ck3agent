// test_os_win_proxy_load.cpp — the built ck3_bridge_win DLL (msacm32.dll),
// loaded the way a host loads it, engine-free, under wine.
//
// Built twice by CMake from this one source, each beside its own copy of the
// DLL (named msacm32.dll):
//   test_os_win_proxy_load            argv[1] = "inert":   the host is not
//                                     ck3.exe, so the DLL forwards and starts
//                                     nothing, with no identity check
//   proxyhost/ck3.exe                 argv[1] = "refused": the host IS named
//                                     ck3.exe but is not the pinned build, so
//                                     the gate must log REFUSED
// (The `match` branch needs the real 1.18.3.1 ck3.exe; the gate's match logic
// is covered on synthetic identities by test_os_win_identity_gate, and the
// real match by the Proton run in re/findings/windows/re_p4_proxy_gate.md.)
//
// Witnesses that share no code with the DLL: the real system msacm32.dll,
// loaded here by full path and called directly, and the DLL's log read back as
// text. Under wine, CTest sets WINEDLLOVERRIDES=msacm32=n,b (as the Proton
// recipe does), or the loader would hand back the builtin for the base name.

#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#include <windows.h>
#include <mmsystem.h>
#include <mmreg.h>
#include <msacm.h>

#include <cstdio>
#include <cstring>
#include <string>

static int g_failures = 0;
static int g_checks = 0;

static void check(bool cond, const char* what) {
    ++g_checks;
    if (!cond) { ++g_failures; std::printf("FAIL: %s\n", what); }
    else std::printf("ok:   %s\n", what);
}

static const char* const kNames[] = {
#define X(name, ord) #name,
#include "../windows/acm_exports.h"
#undef X
};

static std::string read_file(const wchar_t* path) {
    std::string s;
    HANDLE h = CreateFileW(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, nullptr,
                           OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (h == INVALID_HANDLE_VALUE) return s;
    char buf[4096];
    DWORD n = 0;
    while (ReadFile(h, buf, sizeof(buf), &n, nullptr) && n) s.append(buf, n);
    CloseHandle(h);
    return s;
}

// The size of the longest wave format any codec knows, asked through one module: three calls with their results.
static DWORD longest_format(HMODULE m) {
    auto metrics = reinterpret_cast<MMRESULT(WINAPI*)(HACMOBJ, UINT, LPVOID)>(GetProcAddress(m, "acmMetrics"));
    auto version = reinterpret_cast<DWORD(WINAPI*)()>(GetProcAddress(m, "acmGetVersion"));
    if (!metrics || !version || !version()) return 0;
    DWORD n = 0;
    return metrics(nullptr, ACM_METRIC_MAX_SIZE_FORMAT, &n) == 0 ? n : 0;
}
// Eight arguments, the last two of them zero: a stream that converts PCM to PCM in no driver is refused with one answer.
static MMRESULT open_stream(HMODULE m) {
    auto open = reinterpret_cast<decltype(&::acmStreamOpen)>(GetProcAddress(m, "acmStreamOpen"));
    WAVEFORMATEX a{WAVE_FORMAT_PCM, 2, 44100, 176400, 4, 16, 0}, b{WAVE_FORMAT_PCM, 1, 22050, 44100, 2, 16, 0};
    return open ? open(nullptr, nullptr, &a, &b, nullptr, 0, 0, ACM_STREAMOPENF_QUERY) : 999;
}

int main(int argc, char** argv) {
    const bool want_refused = argc > 1 && std::strcmp(argv[1], "refused") == 0;
    const bool want_inert = argc > 1 && std::strcmp(argv[1], "inert") == 0;
    check(want_refused || want_inert, "argv[1] is inert or refused");

    wchar_t tmp[MAX_PATH], logw[MAX_PATH], dir[MAX_PATH], dll[MAX_PATH], sys[MAX_PATH];
    GetTempPathW(MAX_PATH, tmp);
    swprintf(logw, MAX_PATH, L"%sck3_bridge_win_test_%lu.log", tmp, GetCurrentProcessId());
    DeleteFileW(logw);
    SetEnvironmentVariableW(L"CK3_BRIDGE_LOG", logw);

    GetModuleFileNameW(nullptr, dir, MAX_PATH);
    *wcsrchr(dir, L'\\') = L'\0';
    swprintf(dll, MAX_PATH, L"%s\\msacm32.dll", dir);
    GetSystemDirectoryW(sys, MAX_PATH);
    
    lstrcatW(sys, L"\\msacm32.dll");

    const ULONGLONG t0 = GetTickCount64();
    HMODULE ours = LoadLibraryW(dll);
    check(ours != nullptr, "LoadLibraryW(<exe dir>\\msacm32.dll): the proxy loads");
    if (!ours) {
        std::printf("GetLastError=%lu\n", GetLastError());
        std::printf("%d checks, %d failures\n", g_checks, g_failures);
        return 1;
    }
    wchar_t got[MAX_PATH];
    GetModuleFileNameW(ours, got, MAX_PATH);
    check(lstrcmpiW(got, dll) == 0, "the module loaded is the file beside the exe (native), not the builtin");

    HMODULE real = LoadLibraryW(sys);
    check(real != nullptr && real != ours, "the real system msacm32.dll is a different module");

    int exported = 0;
    for (const char* n : kNames)
        if (GetProcAddress(ours, n)) ++exported;
    check(exported == int(sizeof(kNames) / sizeof(kNames[0])),
          "every listed export is exported by the proxy");
    check(GetProcAddress(ours, "ck3proxy_acmStreamOpen") == nullptr,
          "the internal wrapper names are not exported");

    const DWORD n_real = longest_format(real), n_ours = longest_format(ours);
    check(n_real >= sizeof(WAVEFORMATEX), "witness: the real msacm32.dll names its longest format");
    check(n_ours == n_real, "forward: acmGetVersion and acmMetrics through the proxy give the real DLL's answer");
    check(open_stream(ours) == open_stream(real), "forward: acmStreamOpen, eight arguments, answers as the real one");

    std::string log;
    for (int i = 0; i < 200; ++i) {
        log = read_file(logw);
        if (log.find("calls after 1500ms") != std::string::npos) break;
        Sleep(100);
    }
    std::printf("---- DLL log (%llu ms after load) ----\n%s----\n",
                static_cast<unsigned long long>(GetTickCount64() - t0), log.c_str());
    auto has = [&](const char* s) { return log.find(s) != std::string::npos; };
    check(has("[ck3_bridge_win] attach pid="), "log: attach line (the init thread ran)");
    check(has("forward real=") && has("first=") && !has("REFUSED: "),
          "log: the forwards resolved against the real DLL");
    check(has("resolved="), "log: how many exports resolved (Wine's builtin may lack some)");
    check(!has("identity match"), "log: never `identity match` in a test exe");
    if (want_inert) {
        check(has("is_game=0") && has("inert (forwarding only"), "inert: not ck3.exe, nothing checked or started");
        check(!has("identity observed"), "inert: no identity check ran");
    } else {
        check(has("is_game=1"), "refused: the host is named ck3.exe");
        check(has("identity observed") && has("identity pinned"), "refused: both identities are logged");
        check(has("identity REFUSED check=mismatch") && has("nothing started"),
              "refused: REFUSED, nothing started");
        check(!has("identity INTERNAL"), "refused: the cell's check and the gate agree");
    }
    check(has("calls after") && has("acmMetrics=1") && has("acmStreamOpen=1"),
          "log: the call counters saw the forwards this test made");

    DeleteFileW(logw);
    // No FreeLibrary: the DLL is never unloaded in a host either.
    std::printf("%d checks, %d failures\n", g_checks, g_failures);
    return g_failures == 0 ? 0 : 1;
}
