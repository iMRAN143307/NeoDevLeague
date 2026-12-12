/*
 * database.c - tiny SQLite-backed HTTP API for NAME:INFO1:INFO2:INFO3 records.
 *
 * Build:  make            (checks SQLite is installed first)
 * Run:    ./database [--db carryoverdata.db] [--port 8787] [--bind 127.0.0.1]
 *                    [--key-file api_key.txt] [--new-key]
 *
 * Every endpoint except GET /health requires an API key, sent as either
 *   X-API-Key: <key>            or            Authorization: Bearer <key>
 *
 *   GET    /health              -> server + SQLite status (no key needed)
 *   GET    /records             -> all records (JSON)
 *   GET    /records/<name>      -> one record (JSON), 404 if missing
 *   POST   /records             -> body: one or more lines "NAME:INFO1:INFO2:INFO3"
 *                                  (insert or replace; INFO3 may contain ':')
 *   DELETE /records/<name>      -> delete one record
 *
 * API keys are stored only as SHA-256 hashes in the api_keys table. On first
 * start (no keys yet) a key is generated and written to --key-file (mode 0600).
 */
#include <sqlite3.h>

#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <signal.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

#define MAX_HEADER_BYTES (16 * 1024)
#define MAX_BODY_BYTES   (1024 * 1024)
#define MAX_NAME_BYTES   256
#define IO_TIMEOUT_SEC   5

static volatile sig_atomic_t g_stop = 0;
static sqlite3 *g_db = NULL;

/* ------------------------------------------------------------------ utils */

static void logmsg(const char *fmt, ...) {
    char ts[32];
    time_t now = time(NULL);
    struct tm tm;
    localtime_r(&now, &tm);
    strftime(ts, sizeof ts, "%Y-%m-%d %H:%M:%S", &tm);
    fprintf(stderr, "[%s] ", ts);
    va_list ap;
    va_start(ap, fmt);
    vfprintf(stderr, fmt, ap);
    va_end(ap);
    fputc('\n', stderr);
    fflush(stderr);
}

static void on_signal(int sig) { (void)sig; g_stop = 1; }

typedef struct { char *data; size_t len, cap; } buf_t;

static void buf_append(buf_t *b, const char *s, size_t n) {
    if (b->len + n + 1 > b->cap) {
        size_t cap = b->cap ? b->cap : 256;
        while (cap < b->len + n + 1) cap *= 2;
        char *p = realloc(b->data, cap);
        if (!p) { logmsg("out of memory"); exit(1); }
        b->data = p;
        b->cap = cap;
    }
    memcpy(b->data + b->len, s, n);
    b->len += n;
    b->data[b->len] = '\0';
}

static void buf_puts(buf_t *b, const char *s) { buf_append(b, s, strlen(s)); }

static void buf_json_str(buf_t *b, const unsigned char *s) {
    if (!s) { buf_puts(b, "null"); return; }
    buf_puts(b, "\"");
    for (; *s; s++) {
        char esc[8];
        switch (*s) {
        case '"':  buf_puts(b, "\\\""); break;
        case '\\': buf_puts(b, "\\\\"); break;
        case '\n': buf_puts(b, "\\n");  break;
        case '\r': buf_puts(b, "\\r");  break;
        case '\t': buf_puts(b, "\\t");  break;
        default:
            if (*s < 0x20) {
                snprintf(esc, sizeof esc, "\\u%04x", *s);
                buf_puts(b, esc);
            } else {
                buf_append(b, (const char *)s, 1);
            }
        }
    }
    buf_puts(b, "\"");
}

/* Minimal SHA-256 (FIPS 180-4), so the build needs nothing beyond SQLite. */
static const uint32_t K256[64] = {
    0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
    0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
    0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
    0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
    0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
    0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
    0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
    0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2};

#define ROR32(x, n) (((x) >> (n)) | ((x) << (32 - (n))))

static void sha256_block(uint32_t h[8], const unsigned char *p) {
    uint32_t w[64], a, b, c, d, e, f, g, hh;
    for (int i = 0; i < 16; i++)
        w[i] = (uint32_t)p[i*4] << 24 | (uint32_t)p[i*4+1] << 16 | (uint32_t)p[i*4+2] << 8 | p[i*4+3];
    for (int i = 16; i < 64; i++) {
        uint32_t s0 = ROR32(w[i-15], 7) ^ ROR32(w[i-15], 18) ^ (w[i-15] >> 3);
        uint32_t s1 = ROR32(w[i-2], 17) ^ ROR32(w[i-2], 19) ^ (w[i-2] >> 10);
        w[i] = w[i-16] + s0 + w[i-7] + s1;
    }
    a = h[0]; b = h[1]; c = h[2]; d = h[3]; e = h[4]; f = h[5]; g = h[6]; hh = h[7];
    for (int i = 0; i < 64; i++) {
        uint32_t t1 = hh + (ROR32(e, 6) ^ ROR32(e, 11) ^ ROR32(e, 25)) + ((e & f) ^ (~e & g)) + K256[i] + w[i];
        uint32_t t2 = (ROR32(a, 2) ^ ROR32(a, 13) ^ ROR32(a, 22)) + ((a & b) ^ (a & c) ^ (b & c));
        hh = g; g = f; f = e; e = d + t1; d = c; c = b; b = a; a = t1 + t2;
    }
    h[0] += a; h[1] += b; h[2] += c; h[3] += d; h[4] += e; h[5] += f; h[6] += g; h[7] += hh;
}

static void sha256_hex(const char *in, size_t n, char out[65]) {
    uint32_t h[8] = {0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19};
    const unsigned char *p = (const unsigned char *)in;
    size_t left = n;
    for (; left >= 64; left -= 64, p += 64) sha256_block(h, p);
    unsigned char tail[128] = {0};
    memcpy(tail, p, left);
    tail[left] = 0x80;
    size_t tl = left < 56 ? 64 : 128;
    uint64_t bits = (uint64_t)n * 8;
    for (int i = 0; i < 8; i++) tail[tl - 1 - i] = (unsigned char)(bits >> (8 * i));
    sha256_block(h, tail);
    if (tl == 128) sha256_block(h, tail + 64);
    for (int i = 0; i < 8; i++) sprintf(out + i * 8, "%08x", h[i]);
    out[64] = '\0';
}

static int random_bytes(unsigned char *buf, size_t n) {
    int fd = open("/dev/urandom", O_RDONLY);
    if (fd < 0) return -1;
    size_t got = 0;
    while (got < n) {
        ssize_t r = read(fd, buf + got, n - got);
        if (r < 0 && errno == EINTR) continue;
        if (r <= 0) { close(fd); return -1; }
        got += (size_t)r;
    }
    close(fd);
    return 0;
}

/* ------------------------------------------------------------------- sqlite */

static int db_exec(const char *sql) {
    char *err = NULL;
    if (sqlite3_exec(g_db, sql, NULL, NULL, &err) != SQLITE_OK) {
        logmsg("sqlite error: %s (in: %.60s)", err ? err : "?", sql);
        sqlite3_free(err);
        return -1;
    }
    return 0;
}

static int db_open(const char *path) {
    if (sqlite3_libversion_number() < 3024000) {
        fprintf(stderr, "SQLite %s is too old (need >= 3.24 for UPSERT). "
                        "Install a newer one: brew install sqlite\n", sqlite3_libversion());
        return -1;
    }
    if (sqlite3_open_v2(path, &g_db, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE, NULL) != SQLITE_OK) {
        logmsg("cannot open database %s: %s", path, g_db ? sqlite3_errmsg(g_db) : "?");
        return -1;
    }
    sqlite3_busy_timeout(g_db, 5000);
    return db_exec("PRAGMA journal_mode=WAL;"
                   "PRAGMA synchronous=NORMAL;"
                   "CREATE TABLE IF NOT EXISTS records ("
                   "  name  TEXT PRIMARY KEY NOT NULL,"
                   "  info1 TEXT NOT NULL DEFAULT '',"
                   "  info2 TEXT NOT NULL DEFAULT '',"
                   "  info3 TEXT NOT NULL DEFAULT '');"
                   "CREATE TABLE IF NOT EXISTS api_keys ("
                   "  key_hash   TEXT PRIMARY KEY NOT NULL,"
                   "  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')));");
}

static int db_count_keys(void) {
    sqlite3_stmt *st;
    int n = -1;
    if (sqlite3_prepare_v2(g_db, "SELECT COUNT(*) FROM api_keys", -1, &st, NULL) == SQLITE_OK) {
        if (sqlite3_step(st) == SQLITE_ROW) n = sqlite3_column_int(st, 0);
        sqlite3_finalize(st);
    }
    return n;
}

/* Generates a key, stores its hash, writes plaintext into out[65]. */
static int db_new_key(char out[65]) {
    unsigned char raw[32];
    if (random_bytes(raw, sizeof raw) != 0) return -1;
    for (size_t i = 0; i < sizeof raw; i++) sprintf(out + i * 2, "%02x", raw[i]);
    out[64] = '\0';

    char hash[65];
    sha256_hex(out, 64, hash);
    sqlite3_stmt *st;
    if (sqlite3_prepare_v2(g_db, "INSERT INTO api_keys(key_hash) VALUES(?)", -1, &st, NULL) != SQLITE_OK)
        return -1;
    sqlite3_bind_text(st, 1, hash, -1, SQLITE_TRANSIENT);
    int rc = sqlite3_step(st);
    sqlite3_finalize(st);
    return rc == SQLITE_DONE ? 0 : -1;
}

static int db_key_valid(const char *key) {
    if (!key || !*key) return 0;
    char hash[65];
    sha256_hex(key, strlen(key), hash);
    sqlite3_stmt *st;
    int ok = 0;
    if (sqlite3_prepare_v2(g_db, "SELECT 1 FROM api_keys WHERE key_hash = ?", -1, &st, NULL) == SQLITE_OK) {
        sqlite3_bind_text(st, 1, hash, -1, SQLITE_TRANSIENT);
        ok = sqlite3_step(st) == SQLITE_ROW;
        sqlite3_finalize(st);
    }
    return ok;
}

static void json_record_row(buf_t *b, sqlite3_stmt *st) {
    buf_puts(b, "{\"name\":");   buf_json_str(b, sqlite3_column_text(st, 0));
    buf_puts(b, ",\"info1\":");  buf_json_str(b, sqlite3_column_text(st, 1));
    buf_puts(b, ",\"info2\":");  buf_json_str(b, sqlite3_column_text(st, 2));
    buf_puts(b, ",\"info3\":");  buf_json_str(b, sqlite3_column_text(st, 3));
    buf_puts(b, "}");
}

/* -------------------------------------------------------------------- http */

typedef struct {
    char method[16];
    char path[2048];          /* raw path, query string removed */
    const char *headers;      /* NUL-terminated header block */
    char *body;               /* NUL-terminated */
    size_t body_len;
} request_t;

static void send_all(int fd, const char *p, size_t n) {
    while (n) {
        ssize_t w = send(fd, p, n, 0);
        if (w < 0) { if (errno == EINTR) continue; return; }
        p += w;
        n -= (size_t)w;
    }
}

static const char *reason(int status) {
    switch (status) {
    case 200: return "OK";
    case 400: return "Bad Request";
    case 401: return "Unauthorized";
    case 404: return "Not Found";
    case 405: return "Method Not Allowed";
    case 413: return "Payload Too Large";
    default:  return "Internal Server Error";
    }
}

static void respond(int fd, int status, const char *body) {
    char hdr[256];
    size_t n = strlen(body);
    int h = snprintf(hdr, sizeof hdr,
                     "HTTP/1.1 %d %s\r\nContent-Type: application/json\r\n"
                     "Content-Length: %zu\r\nConnection: close\r\n\r\n",
                     status, reason(status), n + 1);
    send_all(fd, hdr, (size_t)h);
    send_all(fd, body, n);
    send_all(fd, "\n", 1);
}

static void respond_error(int fd, int status, const char *msg) {
    buf_t b = {0};
    buf_puts(&b, "{\"error\":");
    buf_json_str(&b, (const unsigned char *)msg);
    buf_puts(&b, "}");
    respond(fd, status, b.data);
    free(b.data);
}

static int get_header(const char *headers, const char *name, char *out, size_t outlen) {
    size_t nlen = strlen(name);
    const char *p = strstr(headers, "\r\n");
    if (!p) return 0;
    p += 2;
    while (*p) {
        const char *eol = strstr(p, "\r\n");
        size_t linelen = eol ? (size_t)(eol - p) : strlen(p);
        if (linelen > nlen && strncasecmp(p, name, nlen) == 0 && p[nlen] == ':') {
            const char *v = p + nlen + 1, *end = p + linelen;
            while (v < end && (*v == ' ' || *v == '\t')) v++;
            while (end > v && (end[-1] == ' ' || end[-1] == '\t')) end--;
            size_t vlen = (size_t)(end - v);
            if (vlen >= outlen) return -1;
            memcpy(out, v, vlen);
            out[vlen] = '\0';
            return 1;
        }
        if (!eol) break;
        p = eol + 2;
    }
    return 0;
}

/* Reads one request. Returns 0 on success, or an HTTP status to reply with
 * (or -1 to just drop the connection). *raw must be freed by the caller. */
static int read_request(int fd, request_t *req, char **raw) {
    size_t cap = 4096, len = 0;
    char *buf = malloc(cap);
    char *hdr_end = NULL;
    *raw = NULL;
    if (!buf) return -1;

    while (!hdr_end) {
        if (len + 1 >= cap) {
            if (cap >= MAX_HEADER_BYTES) { free(buf); return 413; }
            cap *= 2;
            char *nb = realloc(buf, cap);
            if (!nb) { free(buf); return -1; }
            buf = nb;
        }
        ssize_t r = recv(fd, buf + len, cap - len - 1, 0);
        if (r < 0 && errno == EINTR) continue;
        if (r <= 0) { free(buf); return -1; }
        len += (size_t)r;
        buf[len] = '\0';
        hdr_end = strstr(buf, "\r\n\r\n");
    }
    size_t hdr_len = (size_t)(hdr_end - buf);
    *hdr_end = '\0';
    *raw = buf;

    char clbuf[32];
    size_t clen = 0;
    if (get_header(buf, "Content-Length", clbuf, sizeof clbuf) == 1) {
        char *e;
        unsigned long long v = strtoull(clbuf, &e, 10);
        if (*e || clbuf[0] == '-') return 400;
        if (v > MAX_BODY_BYTES) return 413;
        clen = (size_t)v;
    }
    size_t need = hdr_len + 4 + clen;
    if (need + 1 > cap) {
        char *nb = realloc(buf, need + 1);
        if (!nb) return -1;
        buf = nb;
        *raw = buf;
    }
    while (len < need) {
        ssize_t r = recv(fd, buf + len, need - len, 0);
        if (r < 0 && errno == EINTR) continue;
        if (r <= 0) return -1;
        len += (size_t)r;
    }
    buf[need] = '\0';

    char target[2048];
    if (sscanf(buf, "%15s %2047s", req->method, target) != 2) return 400;
    char *q = strchr(target, '?');
    if (q) *q = '\0';
    strcpy(req->path, target);
    req->headers = buf;
    req->body = buf + hdr_len + 4;
    req->body_len = clen;
    return 0;
}

static int hexval(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

static int url_decode(const char *s, char *out, size_t outlen) {
    size_t o = 0;
    for (; *s; s++) {
        int c = (unsigned char)*s;
        if (c == '%') {
            int hi = hexval(s[1]), lo = hi < 0 ? -1 : hexval(s[2]);
            if (hi < 0 || lo < 0) return -1;
            c = hi * 16 + lo;
            s += 2;
        } else if (c == '+') {
            c = ' ';
        }
        if (c == 0 || o + 1 >= outlen) return -1;
        out[o++] = (char)c;
    }
    out[o] = '\0';
    return 0;
}

/* ------------------------------------------------------------------ routes */

static int handle_list(int fd) {
    sqlite3_stmt *st;
    if (sqlite3_prepare_v2(g_db, "SELECT name, info1, info2, info3 FROM records ORDER BY name",
                           -1, &st, NULL) != SQLITE_OK) {
        respond_error(fd, 500, sqlite3_errmsg(g_db));
        return 500;
    }
    buf_t b = {0};
    int n = 0, rc;
    buf_puts(&b, "{\"records\":[");
    while ((rc = sqlite3_step(st)) == SQLITE_ROW) {
        if (n++) buf_puts(&b, ",");
        json_record_row(&b, st);
    }
    sqlite3_finalize(st);
    if (rc != SQLITE_DONE) {
        free(b.data);
        respond_error(fd, 500, sqlite3_errmsg(g_db));
        return 500;
    }
    char tail[48];
    snprintf(tail, sizeof tail, "],\"count\":%d}", n);
    buf_puts(&b, tail);
    respond(fd, 200, b.data);
    free(b.data);
    return 200;
}

static int handle_get(int fd, const char *name) {
    sqlite3_stmt *st;
    if (sqlite3_prepare_v2(g_db, "SELECT name, info1, info2, info3 FROM records WHERE name = ?",
                           -1, &st, NULL) != SQLITE_OK) {
        respond_error(fd, 500, sqlite3_errmsg(g_db));
        return 500;
    }
    sqlite3_bind_text(st, 1, name, -1, SQLITE_TRANSIENT);
    int status;
    if (sqlite3_step(st) == SQLITE_ROW) {
        buf_t b = {0};
        json_record_row(&b, st);
        respond(fd, 200, b.data);
        free(b.data);
        status = 200;
    } else {
        respond_error(fd, 404, "record not found");
        status = 404;
    }
    sqlite3_finalize(st);
    return status;
}

static int handle_delete(int fd, const char *name) {
    sqlite3_stmt *st;
    if (sqlite3_prepare_v2(g_db, "DELETE FROM records WHERE name = ?", -1, &st, NULL) != SQLITE_OK) {
        respond_error(fd, 500, sqlite3_errmsg(g_db));
        return 500;
    }
    sqlite3_bind_text(st, 1, name, -1, SQLITE_TRANSIENT);
    int rc = sqlite3_step(st);
    sqlite3_finalize(st);
    if (rc != SQLITE_DONE) { respond_error(fd, 500, sqlite3_errmsg(g_db)); return 500; }
    if (sqlite3_changes(g_db) == 0) { respond_error(fd, 404, "record not found"); return 404; }
    buf_t b = {0};
    buf_puts(&b, "{\"deleted\":");
    buf_json_str(&b, (const unsigned char *)name);
    buf_puts(&b, "}");
    respond(fd, 200, b.data);
    free(b.data);
    return 200;
}

/* Body: one record per line, NAME:INFO1:INFO2:INFO3. All-or-nothing. */
static int handle_upsert(int fd, char *body, size_t len) {
    if (memchr(body, '\0', len)) { respond_error(fd, 400, "body contains NUL bytes"); return 400; }

    sqlite3_stmt *st;
    if (sqlite3_prepare_v2(g_db,
            "INSERT INTO records(name, info1, info2, info3) VALUES(?, ?, ?, ?) "
            "ON CONFLICT(name) DO UPDATE SET info1 = excluded.info1, "
            "info2 = excluded.info2, info3 = excluded.info3",
            -1, &st, NULL) != SQLITE_OK) {
        respond_error(fd, 500, sqlite3_errmsg(g_db));
        return 500;
    }
    if (db_exec("BEGIN IMMEDIATE") != 0) {
        sqlite3_finalize(st);
        respond_error(fd, 500, "could not start transaction");
        return 500;
    }

    int count = 0, lineno = 0;
    char err[128] = "";
    char *line = body, *end = body + len;
    while (line < end && !err[0]) {
        char *nl = memchr(line, '\n', (size_t)(end - line));
        char *le = nl ? nl : end;
        lineno++;
        if (le > line && le[-1] == '\r') le--;
        *le = '\0';

        if (le > line) {
            char *f[4];
            f[0] = line;
            for (int i = 1; i < 4; i++) {
                char *c = strchr(f[i - 1], ':');
                if (!c) { f[0] = NULL; break; }
                *c = '\0';
                f[i] = c + 1;
            }
            if (!f[0]) {
                snprintf(err, sizeof err, "line %d: expected NAME:INFO1:INFO2:INFO3", lineno);
            } else if (!*f[0] || strlen(f[0]) > MAX_NAME_BYTES) {
                snprintf(err, sizeof err, "line %d: NAME must be 1-%d bytes", lineno, MAX_NAME_BYTES);
            } else {
                for (int i = 0; i < 4; i++) sqlite3_bind_text(st, i + 1, f[i], -1, SQLITE_TRANSIENT);
                if (sqlite3_step(st) != SQLITE_DONE)
                    snprintf(err, sizeof err, "line %d: %s", lineno, sqlite3_errmsg(g_db));
                sqlite3_reset(st);
                count++;
            }
        }
        line = nl ? nl + 1 : end;
    }
    sqlite3_finalize(st);

    if (!err[0] && count == 0) snprintf(err, sizeof err, "empty body: send NAME:INFO1:INFO2:INFO3");
    if (err[0]) {
        db_exec("ROLLBACK");
        respond_error(fd, 400, err);
        return 400;
    }
    if (db_exec("COMMIT") != 0) {
        db_exec("ROLLBACK");
        respond_error(fd, 500, "commit failed");
        return 500;
    }
    char out[64];
    snprintf(out, sizeof out, "{\"upserted\":%d}", count);
    respond(fd, 200, out);
    return 200;
}

static int route(int fd, request_t *req) {
    const char *m = req->method, *p = req->path;

    if (strcmp(p, "/health") == 0) {
        if (strcmp(m, "GET") != 0) { respond_error(fd, 405, "method not allowed"); return 405; }
        char out[96];
        snprintf(out, sizeof out, "{\"status\":\"ok\",\"sqlite\":\"%s\"}", sqlite3_libversion());
        respond(fd, 200, out);
        return 200;
    }

    char key[256] = "", auth[300];
    if (get_header(req->headers, "X-API-Key", key, sizeof key) != 1) {
        key[0] = '\0';
        if (get_header(req->headers, "Authorization", auth, sizeof auth) == 1 &&
            strncasecmp(auth, "Bearer ", 7) == 0 && strlen(auth + 7) < sizeof key)
            strcpy(key, auth + 7);
    }
    if (!db_key_valid(key)) { respond_error(fd, 401, "missing or invalid API key"); return 401; }

    if (strcmp(p, "/records") == 0 || strcmp(p, "/records/") == 0) {
        if (strcmp(m, "GET") == 0)  return handle_list(fd);
        if (strcmp(m, "POST") == 0) return handle_upsert(fd, req->body, req->body_len);
        respond_error(fd, 405, "method not allowed");
        return 405;
    }
    if (strncmp(p, "/records/", 9) == 0) {
        char name[MAX_NAME_BYTES + 1];
        if (url_decode(p + 9, name, sizeof name) != 0 || !name[0]) {
            respond_error(fd, 400, "invalid record name in path");
            return 400;
        }
        if (strcmp(m, "GET") == 0)    return handle_get(fd, name);
        if (strcmp(m, "DELETE") == 0) return handle_delete(fd, name);
        respond_error(fd, 405, "method not allowed");
        return 405;
    }
    respond_error(fd, 404, "not found");
    return 404;
}

static void handle_client(int fd, const char *peer) {
    struct timeval tv = { IO_TIMEOUT_SEC, 0 };
    int one = 1;
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv);
#ifdef SO_NOSIGPIPE
    setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof one);
#else
    (void)one;                          /* Linux: SIGPIPE is ignored in main() */
#endif

    request_t req = {0};
    char *raw = NULL;
    int status = read_request(fd, &req, &raw);
    if (status > 0) {
        respond_error(fd, status, status == 413 ? "request too large" : "malformed request");
        logmsg("%s - rejected (%d)", peer, status);
    } else if (status == 0) {
        status = route(fd, &req);
        logmsg("%s %s %s -> %d", peer, req.method, req.path, status);
    }
    free(raw);
    close(fd);
}

/* -------------------------------------------------------------------- main */

static void usage(const char *argv0) {
    fprintf(stderr,
            "usage: %s [--db PATH] [--port N] [--bind ADDR] [--key-file PATH] [--new-key]\n"
            "  --db PATH        SQLite file (default carryoverdata.db)\n"
            "  --port N         TCP port (default 8787)\n"
            "  --bind ADDR      listen address (default 127.0.0.1 = this Mac only)\n"
            "  --key-file PATH  where the first auto-generated API key is saved (default api_key.txt)\n"
            "  --new-key        create an additional API key, print it, and exit\n",
            argv0);
}

int main(int argc, char **argv) {
    const char *db_path = "carryoverdata.db", *bind_addr = "127.0.0.1", *key_file = "api_key.txt";
    int port = 8787, new_key = 0;

    for (int i = 1; i < argc; i++) {
        const char *a = argv[i];
        int has = i + 1 < argc;
        if (!strcmp(a, "--db") && has) db_path = argv[++i];
        else if (!strcmp(a, "--port") && has) port = atoi(argv[++i]);
        else if (!strcmp(a, "--bind") && has) bind_addr = argv[++i];
        else if (!strcmp(a, "--key-file") && has) key_file = argv[++i];
        else if (!strcmp(a, "--new-key")) new_key = 1;
        else { usage(argv[0]); return a[2] == 'h' ? 0 : 2; }
    }
    if (port <= 0 || port > 65535) { fprintf(stderr, "invalid --port\n"); return 2; }

    if (db_open(db_path) != 0) return 1;

    if (new_key) {
        char k[65];
        if (db_new_key(k) != 0) { fprintf(stderr, "could not create key: %s\n", sqlite3_errmsg(g_db)); return 1; }
        printf("%s\n", k);
        sqlite3_close(g_db);
        return 0;
    }

    int nkeys = db_count_keys();
    if (nkeys < 0) { logmsg("cannot read api_keys table: %s", sqlite3_errmsg(g_db)); return 1; }
    if (nkeys == 0) {
        char k[65];
        int kfd = open(key_file, O_WRONLY | O_CREAT | O_TRUNC, 0600);
        if (kfd < 0) { logmsg("cannot write key file %s: %s", key_file, strerror(errno)); return 1; }
        if (db_new_key(k) != 0) { logmsg("cannot create API key: %s", sqlite3_errmsg(g_db)); close(kfd); return 1; }
        k[64] = '\n';
        if (write(kfd, k, 65) != 65) { logmsg("cannot write key file %s", key_file); close(kfd); return 1; }
        close(kfd);
        logmsg("no API keys existed; generated one and saved it to %s", key_file);
    }

    struct sigaction sa = {0};
    sa.sa_handler = on_signal;          /* no SA_RESTART: accept() returns EINTR */
    sigaction(SIGTERM, &sa, NULL);
    sigaction(SIGINT, &sa, NULL);
    signal(SIGPIPE, SIG_IGN);

    int srv = socket(AF_INET, SOCK_STREAM, 0);
    int one = 1;
    setsockopt(srv, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    struct sockaddr_in addr = { .sin_family = AF_INET, .sin_port = htons((uint16_t)port) };
    if (inet_pton(AF_INET, bind_addr, &addr.sin_addr) != 1) { logmsg("invalid --bind address"); return 1; }
    if (bind(srv, (struct sockaddr *)&addr, sizeof addr) != 0 || listen(srv, 64) != 0) {
        logmsg("cannot listen on %s:%d: %s", bind_addr, port, strerror(errno));
        return 1;
    }
    logmsg("SQLite %s, database %s, listening on http://%s:%d", sqlite3_libversion(), db_path, bind_addr, port);

    while (!g_stop) {
        struct sockaddr_in peer;
        socklen_t plen = sizeof peer;
        int fd = accept(srv, (struct sockaddr *)&peer, &plen);
        if (fd < 0) {
            if (errno != EINTR) logmsg("accept: %s", strerror(errno));
            continue;
        }
        char ip[INET_ADDRSTRLEN] = "?";
        inet_ntop(AF_INET, &peer.sin_addr, ip, sizeof ip);
        handle_client(fd, ip);
    }

    logmsg("shutting down");
    close(srv);
    sqlite3_close(g_db);
    return 0;
}
