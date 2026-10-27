/*
 * AI ZEUS bridge extension (aizeus_x64.dll) - V010, "AIZeusBridge 2.0"
 *
 * WHY: Arma serves mission / file-patching files from an engine cache that only refreshes on some events
 * (alt-tab). This extension reads the agent's command files with plain OS file I/O, so the mission sees a
 * command the moment the agent writes it.
 *
 * V010 design (after the V009b debugging and the friend's v9.1 build):
 *   - STATELESS and READ-ONLY: no init, no deleting, no log file, no threads. Every call stands alone, so a
 *     mission restart, an agent restart or the call order can never put it in a bad state.
 *     (The agent deletes command files once the mission has run them.)
 *   - Install: the agent copies this DLL next to arma3_x64.exe. No @mod, no PBO, no Launcher tick.
 *     BattlEye must be OFF (it blocks unknown extensions).
 *
 * Folder: %AIZEUS_BRIDGE_DIR% if set, else %LOCALAPPDATA%\AIZeus\bridge\c_<n>.sqf
 *
 *   "version"            -> "AIZeusBridge 2.0"
 *   "dir"                -> the command folder ("" if unknown)
 *   "next|<seq>"         -> smallest n >= seq for which c_<n>.sqf exists, or "-1"
 *   "last"               -> largest n for which c_<n>.sqf exists, or "-1"
 *   "read|<n>|<offset>"  -> "-1" if c_<n>.sqf does not exist, else "<totalBytes>|<nextOffset>|<chunk>"
 *                           (a chunk never cuts a UTF-8 character in half)
 *
 * Build (Windows DLL):  x86_64-w64-mingw32-gcc -O2 -s -shared -static-libgcc -o aizeus_x64.dll aizeus_ext.c
 *          or:          python -m ziglang cc -target x86_64-windows-gnu -shared -O2 -o aizeus_x64.dll aizeus_ext.c
 * Build (Linux test):   gcc -O2 -shared -fPIC -o aizeus_test.so aizeus_ext.c
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define VERSION_STR "AIZeusBridge 2.0"
#define MAX_FILE (4 * 1024 * 1024)

#ifdef _WIN32
#include <windows.h>
#define EXPORT __declspec(dllexport)
#define CALL __stdcall
#define SEP "\\"
#define ENV(x) L##x
BOOL WINAPI DllMain(HINSTANCE h, DWORD reason, LPVOID r) { (void)h; (void)reason; (void)r; return TRUE; }

static FILE *open_utf8(const char *path) {
    wchar_t w[2300];
    if (!MultiByteToWideChar(CP_UTF8, 0, path, -1, w, 2300)) return NULL;
    return _wfopen(w, L"rb");
}

static int env_utf8(const wchar_t *name, char *out, int cap) {
    wchar_t w[1024];
    DWORD n = GetEnvironmentVariableW(name, w, 1024);
    if (n == 0 || n >= 1024) return 0;
    return WideCharToMultiByte(CP_UTF8, 0, w, -1, out, cap, NULL, NULL) > 0;
}

/* calls fn(n) for every c_<n>.sqf in dir */
static void scan_dir(const char *dir, void (*fn)(long, void *), void *ctx) {
    char pat[2300];
    wchar_t wpat[2300];
    WIN32_FIND_DATAW fd;
    _snprintf(pat, sizeof pat - 1, "%s" SEP "c_*.sqf", dir);
    pat[sizeof pat - 1] = 0;
    if (!MultiByteToWideChar(CP_UTF8, 0, pat, -1, wpat, 2300)) return;
    HANDLE h = FindFirstFileW(wpat, &fd);
    if (h == INVALID_HANDLE_VALUE) return;
    do {
        long n = -1;
        wchar_t tail[8] = {0};
        if (swscanf(fd.cFileName, L"c_%ld.%3ls", &n, tail) == 2 && n >= 0 && _wcsicmp(tail, L"sqf") == 0) fn(n, ctx);
    } while (FindNextFileW(h, &fd));
    FindClose(h);
}
#else
#include <dirent.h>
#define EXPORT __attribute__((visibility("default")))
#define CALL
#define SEP "/"
#define _snprintf snprintf

static FILE *open_utf8(const char *path) { return fopen(path, "rb"); }

static int env_utf8(const char *name, char *out, int cap) {
    const char *e = getenv(name);
    if (!e || !*e) return 0;
    snprintf(out, (size_t)cap, "%s", e);
    return 1;
}
#define ENV(x) x

static void scan_dir(const char *dir, void (*fn)(long, void *), void *ctx) {
    DIR *d = opendir(dir);
    struct dirent *e;
    if (!d) return;
    while ((e = readdir(d)) != NULL) {
        long n = -1;
        char tail[8] = {0};
        if (sscanf(e->d_name, "c_%ld.%3s", &n, tail) == 2 && n >= 0 && strcmp(tail, "sqf") == 0) fn(n, ctx);
    }
    closedir(d);
}
#endif

/* the command folder (UTF-8); returns its length or 0 */
static int bridge_dir(char *dir, int cap) {
    char base[1024];
    int len;
    if (env_utf8(ENV("AIZEUS_BRIDGE_DIR"), dir, cap)) {
        len = (int)strlen(dir);
    } else {
        if (!env_utf8(ENV("LOCALAPPDATA"), base, (int)sizeof base)) return 0;
        _snprintf(dir, (size_t)cap - 1, "%s" SEP "AIZeus" SEP "bridge", base);
        dir[cap - 1] = 0;
        len = (int)strlen(dir);
    }
    while (len > 0 && (dir[len - 1] == '\\' || dir[len - 1] == '/')) dir[--len] = 0;
    return len;
}

static void put(char *output, int outputSize, const char *s) {
    if (!output || outputSize <= 0) return;
    strncpy(output, s, (size_t)(outputSize - 1));
    output[outputSize - 1] = 0;
}

typedef struct { long seq; long best; } next_ctx;
static void next_fn(long n, void *p) {
    next_ctx *c = (next_ctx *)p;
    if (n >= c->seq && (c->best < 0 || n < c->best)) c->best = n;
}
static void last_fn(long n, void *p) {
    long *best = (long *)p;
    if (n > *best) *best = n;
}

static void do_read(char *output, int outputSize, const char *args) {
    long n = 0, off = 0;
    char dir[2048], path[2300], head[48];
    if (sscanf(args, "%ld|%ld", &n, &off) < 1 || n < 0 || off < 0) { put(output, outputSize, "-1"); return; }
    if (!bridge_dir(dir, (int)sizeof dir)) { put(output, outputSize, "-1"); return; }
    _snprintf(path, sizeof path - 1, "%s" SEP "c_%ld.sqf", dir, n);
    path[sizeof path - 1] = 0;
    FILE *h = open_utf8(path);
    if (!h) { put(output, outputSize, "-1"); return; }
    if (fseek(h, 0, SEEK_END) != 0) { fclose(h); put(output, outputSize, "-1"); return; }
    long total = ftell(h);
    if (total < 0 || total > MAX_FILE) { fclose(h); put(output, outputSize, "-1"); return; }
    int room = outputSize - 1 - 40;                       /* space for "<total>|<next>|" */
    if (room < 16) { fclose(h); put(output, outputSize, "-1"); return; }
    long want = total - off;
    if (want < 0) want = 0;
    if (want > room) want = room;
    char *buf = (char *)malloc((size_t)want + 1);
    if (!buf) { fclose(h); put(output, outputSize, "-1"); return; }
    size_t got = 0;
    if (want > 0 && fseek(h, off, SEEK_SET) == 0) got = fread(buf, 1, (size_t)want, h);
    fclose(h);
    long end = (long)got;
    if (off + end < total && end > 0) {                    /* never cut a multi-byte UTF-8 character in half */
        long k = end - 1;
        while (k > 0 && (((unsigned char)buf[k]) & 0xC0) == 0x80) k--;
        unsigned char lead = (unsigned char)buf[k];
        long len = lead < 0x80 ? 1 : (lead >> 5) == 0x6 ? 2 : (lead >> 4) == 0xE ? 3 : (lead >> 3) == 0x1E ? 4 : 1;
        if (k + len > end) end = k;
    }
    for (long i = 0; i < end; i++) if (buf[i] == 0) buf[i] = ' ';   /* a NUL would truncate the string */
    int hl = _snprintf(head, sizeof head, "%ld|%ld|", total, off + end);
    if (hl < 0) hl = 0;
    if (hl + end > outputSize - 1) end = outputSize - 1 - hl;
    memcpy(output, head, (size_t)hl);
    memcpy(output + hl, buf, (size_t)end);
    output[hl + end] = 0;
    free(buf);
}

EXPORT void CALL RVExtensionVersion(char *output, int outputSize) {
    put(output, outputSize, VERSION_STR);
}

EXPORT void CALL RVExtension(char *output, int outputSize, const char *function) {
    char dir[2048], num[32];
    if (!output || outputSize <= 0) return;
    output[0] = 0;
    if (!function) return;
    if (strcmp(function, "version") == 0) { put(output, outputSize, VERSION_STR); return; }
    if (strcmp(function, "dir") == 0) {
        if (bridge_dir(dir, (int)sizeof dir)) put(output, outputSize, dir);
        return;
    }
    if (strncmp(function, "next|", 5) == 0) {
        next_ctx c;
        c.seq = atol(function + 5);
        c.best = -1;
        if (bridge_dir(dir, (int)sizeof dir)) scan_dir(dir, next_fn, &c);
        _snprintf(num, sizeof num, "%ld", c.best);
        put(output, outputSize, num);
        return;
    }
    if (strcmp(function, "last") == 0) {
        long best = -1;
        if (bridge_dir(dir, (int)sizeof dir)) scan_dir(dir, last_fn, &best);
        _snprintf(num, sizeof num, "%ld", best);
        put(output, outputSize, num);
        return;
    }
    if (strncmp(function, "read|", 5) == 0) { do_read(output, outputSize, function + 5); return; }
}

EXPORT int CALL RVExtensionArgs(char *output, int outputSize, const char *function, const char **args, int argCnt) {
    (void)args; (void)argCnt;
    RVExtension(output, outputSize, function);
    return 0;
}
