/*
 * AI ZEUS bridge extension (aizeus_x64.dll) - V009b
 *
 * Why: with -filePatching Arma caches its mission-file lookups while the game window has focus, so the
 * mission often did not see the agent's new command files until you alt-tabbed ("mission did not read the
 * command"). This extension reads the agent's command files with plain Windows file access instead, so window
 * focus no longer matters.
 *
 * Folder: %LOCALAPPDATA%\AIZeus\bridge\c_<n>.sqf   (the agent writes them there; this DLL reads + deletes them)
 *
 * Calls (string form:  "aizeus" callExtension "cmd|arg"):
 *   "version"      -> "AIZeusBridge 1.0"
 *   "init"         -> "OK|<folder>"      creates the folder, deletes stale commands from an earlier session
 *   "next|<seq>"   -> "<n>" | "-1"       smallest command number >= seq that exists
 *   "chunks|<n>"   -> "<count>" | "-1"   loads c_<n>.sqf (comments stripped) and splits it to fit the output
 *   "chunk|<i>"    -> text of chunk i of the loaded command
 *   "done|<n>"     -> "OK"               deletes c_<n>.sqf
 * Only the server/host calls it; players joining mid-game don't need the mod.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#ifdef _WIN32
#include <windows.h>
#define EXPORT __declspec(dllexport)
#define SEP "\\"
#else
#include <dirent.h>
#include <sys/stat.h>
#include <unistd.h>
#define EXPORT __attribute__((visibility("default")))
#define SEP "/"
#endif

#define MAX_CHUNKS 4096

static char g_dir[1024] = "";
static char *g_buf = NULL;          /* loaded command (comments stripped) */
static size_t g_len = 0;
static size_t g_off[MAX_CHUNKS + 1];
static int g_chunks = 0;

static void put(char *out, unsigned int size, const char *s) {
    if (size == 0) return;
    strncpy(out, s, size - 1);
    out[size - 1] = 0;
}

static void ext_log(const char *msg) {
    if (!g_dir[0]) return;
    char p[1200];
    snprintf(p, sizeof p, "%s%saizeus_ext.log", g_dir, SEP);
    FILE *f = fopen(p, "a");
    if (f) {
        time_t t = time(NULL);
        char ts[32];
        strftime(ts, sizeof ts, "%H:%M:%S", localtime(&t));
        fprintf(f, "%s %s\n", ts, msg);
        fclose(f);
    }
}

static void set_dir(void) {
    const char *base = getenv("AIZEUS_BRIDGE_DIR");          /* override for tests */
    if (base && *base) { snprintf(g_dir, sizeof g_dir, "%s", base); }
    else {
        const char *la = getenv("LOCALAPPDATA");
        if (!la || !*la) la = getenv("TEMP");
        if (!la || !*la) la = ".";
        snprintf(g_dir, sizeof g_dir, "%s%sAIZeus", la, SEP);
#ifdef _WIN32
        CreateDirectoryA(g_dir, NULL);
#else
        mkdir(g_dir, 0755);
#endif
        strncat(g_dir, SEP "bridge", sizeof g_dir - strlen(g_dir) - 1);
    }
#ifdef _WIN32
    CreateDirectoryA(g_dir, NULL);
#else
    mkdir(g_dir, 0755);
#endif
}

/* parse "c_<n>.sqf" -> n, or -1 */
static long cmd_number(const char *name) {
    if (strncmp(name, "c_", 2) != 0) return -1;
    char *end = NULL;
    long n = strtol(name + 2, &end, 10);
    if (end == name + 2 || strcmp(end, ".sqf") != 0) return -1;
    return n;
}

/* calls fn(n) for every command file; returns count */
typedef void (*each_fn)(long n, void *ud);
static int each_command(each_fn fn, void *ud) {
    int count = 0;
#ifdef _WIN32
    char pat[1200];
    snprintf(pat, sizeof pat, "%s\\c_*.sqf", g_dir);
    WIN32_FIND_DATAA fd;
    HANDLE h = FindFirstFileA(pat, &fd);
    if (h == INVALID_HANDLE_VALUE) return 0;
    do {
        long n = cmd_number(fd.cFileName);
        if (n >= 0) { fn(n, ud); count++; }
    } while (FindNextFileA(h, &fd));
    FindClose(h);
#else
    DIR *d = opendir(g_dir);
    if (!d) return 0;
    struct dirent *e;
    while ((e = readdir(d))) {
        long n = cmd_number(e->d_name);
        if (n >= 0) { fn(n, ud); count++; }
    }
    closedir(d);
#endif
    return count;
}

static void cmd_path(char *p, size_t sz, long n) { snprintf(p, sz, "%s%sc_%ld.sqf", g_dir, SEP, n); }

static void del_one(long n, void *ud) {
    (void)ud;
    char p[1200];
    cmd_path(p, sizeof p, n);
    remove(p);
}

struct nextq { long seq, best; };
static void find_next(long n, void *ud) {
    struct nextq *q = (struct nextq *)ud;
    if (n >= q->seq && (q->best < 0 || n < q->best)) q->best = n;
}

/* Remove // and block comments outside of "strings" and 'strings' (SQF doubles quotes to escape them).
   Arma's compile does not run the preprocessor, so comments must go. Newlines are kept. */
static size_t strip_comments(char *s, size_t len) {
    size_t r = 0, w = 0;
    while (r < len) {
        char c = s[r];
        if (c == '"' || c == '\'') {
            char q = c;
            s[w++] = s[r++];
            while (r < len) {
                if (s[r] == q) {
                    if (r + 1 < len && s[r + 1] == q) { s[w++] = s[r++]; s[w++] = s[r++]; continue; }
                    s[w++] = s[r++];
                    break;
                }
                s[w++] = s[r++];
            }
        } else if (c == '/' && r + 1 < len && s[r + 1] == '/') {
            while (r < len && s[r] != '\n') r++;
        } else if (c == '/' && r + 1 < len && s[r + 1] == '*') {
            r += 2;
            while (r + 1 < len && !(s[r] == '*' && s[r + 1] == '/')) { if (s[r] == '\n') s[w++] = '\n'; r++; }
            r += 2;
        } else {
            s[w++] = s[r++];
        }
    }
    s[w] = 0;
    return w;
}

static int load(long n, unsigned int outSize) {
    char p[1200];
    cmd_path(p, sizeof p, n);
    FILE *f = fopen(p, "rb");
    if (!f) return -1;
    fseek(f, 0, SEEK_END);
    long sz = ftell(f);
    fseek(f, 0, SEEK_SET);
    free(g_buf);
    g_buf = (char *)malloc((size_t)sz + 1);
    if (!g_buf) { fclose(f); return -1; }
    size_t got = fread(g_buf, 1, (size_t)sz, f);
    fclose(f);
    size_t start = 0;
    if (got >= 3 && (unsigned char)g_buf[0] == 0xEF && (unsigned char)g_buf[1] == 0xBB && (unsigned char)g_buf[2] == 0xBF) start = 3;
    if (start) memmove(g_buf, g_buf + start, got - start);
    g_len = strip_comments(g_buf, got - start);
    /* split into chunks that fit the output buffer, never inside a UTF-8 character */
    size_t cap = outSize > 64 ? outSize - 16 : 48;
    g_chunks = 0;
    size_t off = 0;
    g_off[0] = 0;
    while (off < g_len && g_chunks < MAX_CHUNKS) {
        size_t end = off + cap;
        if (end >= g_len) end = g_len;
        else while (end > off && ((unsigned char)g_buf[end] & 0xC0) == 0x80) end--;
        g_off[++g_chunks] = end;
        off = end;
    }
    return g_chunks;
}

EXPORT void RVExtensionVersion(char *output, unsigned int outputSize) { put(output, outputSize, "AIZeusBridge 1.0"); }

EXPORT void RVExtension(char *output, unsigned int outputSize, const char *function) {
    char cmd[64] = "";
    const char *bar = strchr(function, '|');
    size_t cl = bar ? (size_t)(bar - function) : strlen(function);
    if (cl >= sizeof cmd) cl = sizeof cmd - 1;
    memcpy(cmd, function, cl);
    cmd[cl] = 0;
    const char *arg = bar ? bar + 1 : "";
    char tmp[1300];

    if (!g_dir[0]) set_dir();
    if (strcmp(cmd, "version") == 0) { put(output, outputSize, "AIZeusBridge 1.0"); return; }
    if (strcmp(cmd, "init") == 0) {
        int stale = each_command(del_one, NULL);
        snprintf(tmp, sizeof tmp, "init: folder %s, %d stale command(s) removed", g_dir, stale);
        ext_log(tmp);
        snprintf(tmp, sizeof tmp, "OK|%s", g_dir);
        put(output, outputSize, tmp);
        return;
    }
    if (strcmp(cmd, "next") == 0) {
        static long polls = 0;
        if (polls++ % 300 == 0) {                       /* ~ once a minute: proof that the mission is polling */
            snprintf(tmp, sizeof tmp, "poll %ld (seq %s)", polls, arg);
            ext_log(tmp);
        }
        struct nextq q = { atol(arg), -1 };
        each_command(find_next, &q);
        snprintf(tmp, sizeof tmp, "%ld", q.best);
        put(output, outputSize, tmp);
        return;
    }
    if (strcmp(cmd, "chunks") == 0) {
        static long reads = 0;
        if (reads++ < 20) { snprintf(tmp, sizeof tmp, "read command %s", arg); ext_log(tmp); }
        snprintf(tmp, sizeof tmp, "%d", load(atol(arg), outputSize));
        put(output, outputSize, tmp);
        return;
    }
    if (strcmp(cmd, "chunk") == 0) {
        int i = atoi(arg);
        if (!g_buf || i < 0 || i >= g_chunks) { put(output, outputSize, ""); return; }
        size_t a = g_off[i], b = g_off[i + 1];
        if (b - a >= outputSize) b = a + outputSize - 1;
        memcpy(output, g_buf + a, b - a);
        output[b - a] = 0;
        return;
    }
    if (strcmp(cmd, "done") == 0) {
        del_one(atol(arg), NULL);
        put(output, outputSize, "OK");
        return;
    }
    put(output, outputSize, "ERR|unknown command");
}
