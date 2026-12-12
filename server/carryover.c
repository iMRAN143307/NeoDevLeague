/*
 * carryover.c - Carryover backend: SQLite-backed HTTP API + static web app.
 *
 * Carryover is an evidence-based hiring platform (see docs/SPEC.md):
 *   Sprint         paid hiring challenge posted by an employer
 *   Curveball      standardized twist every candidate receives N minutes into a Sprint
 *   Proof Card     verified, reusable credential issued for every reviewed Sprint
 *   Evidence Vault a candidate's private collection of Proof Cards
 *   Mutual Reveal  identities stay hidden until the employer asks AND the candidate agrees
 *
 * Build:  make
 * Run:    ./carryover [--db carryover.db] [--port 8787] [--bind 127.0.0.1]
 *                     [--web web] [--secure-cookies]
 *
 * API conventions
 *   - Request bodies are application/x-www-form-urlencoded, responses are JSON.
 *   - Auth is a session cookie (HttpOnly, SameSite=Strict). Passwords are stored
 *     as PBKDF2-HMAC-SHA256; session tokens are stored only as SHA-256 hashes.
 *   - Every POST to /api/ must carry "X-Requested-With: carryover" (CSRF guard),
 *     and a cross-origin Origin header is rejected.
 *   - Each connection gets its own thread and its own SQLite connection.
 *
 * Routes: see docs/API.md.
 */
#define _GNU_SOURCE
#include <sqlite3.h>

#include <arpa/inet.h>
#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

#define MAX_HEADER_BYTES     (16 * 1024)
#define MAX_BODY_BYTES       (256 * 1024)
#define MAX_STATIC_BYTES     (2 * 1024 * 1024)
#define IO_TIMEOUT_SEC       5
#define REQUEST_DEADLINE_SEC 15
#define MAX_CLIENTS          64
#define SESSION_TTL_SEC      (14 * 24 * 3600)
#define PBKDF2_ITERATIONS    100000
#define MAX_FORM_FIELDS      32
#define MAX_SKILLS           20
#define MAX_SKILL_BYTES      40
#define MAX_ATTACHED_CARDS   10
#define CARD_CODE_LEN        12
#define ERRLEN               192

static volatile sig_atomic_t g_stop = 0;
static atomic_int g_active = 0;
static const char *g_db_path = "carryover.db";
static const char *g_web_dir = "web";
static int g_secure_cookies = 0;
static pthread_mutex_t g_log_mu = PTHREAD_MUTEX_INITIALIZER;

static const char CODE_ALPHABET[] = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"; /* 32 symbols */

/* ------------------------------------------------------------------ utils */

static void logmsg(const char *fmt, ...) {
    char ts[32], line[1024];
    time_t now = time(NULL);
    struct tm tm;
    localtime_r(&now, &tm);
    strftime(ts, sizeof ts, "%Y-%m-%d %H:%M:%S", &tm);
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(line, sizeof line, fmt, ap);
    va_end(ap);
    pthread_mutex_lock(&g_log_mu);
    fprintf(stderr, "[%s] %s\n", ts, line);
    fflush(stderr);
    pthread_mutex_unlock(&g_log_mu);
}

static void on_signal(int sig) { (void)sig; g_stop = 1; }

typedef struct { char *data; size_t len, cap; } buf_t;

static void buf_reserve(buf_t *b, size_t extra) {
    if (b->len + extra + 1 <= b->cap) return;
    size_t cap = b->cap ? b->cap : 256;
    while (cap < b->len + extra + 1) cap *= 2;
    char *p = realloc(b->data, cap);
    if (!p) { logmsg("out of memory"); abort(); }
    b->data = p;
    b->cap = cap;
}

static void buf_append(buf_t *b, const char *s, size_t n) {
    buf_reserve(b, n);
    memcpy(b->data + b->len, s, n);
    b->len += n;
    b->data[b->len] = '\0';
}

static void buf_puts(buf_t *b, const char *s) { buf_append(b, s, strlen(s)); }

static void buf_printf(buf_t *b, const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(NULL, 0, fmt, ap);
    va_end(ap);
    if (n < 0) return;
    buf_reserve(b, (size_t)n);
    va_start(ap, fmt);
    vsnprintf(b->data + b->len, (size_t)n + 1, fmt, ap);
    va_end(ap);
    b->len += (size_t)n;
}

/* Input is validated as UTF-8 before it reaches the database, so only
 * quotes, backslashes and control characters need escaping. */
static void buf_json_str(buf_t *b, const char *str) {
    if (!str) { buf_puts(b, "null"); return; }
    const unsigned char *s = (const unsigned char *)str;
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
            if (*s < 0x20 || *s == 0x7f) {
                snprintf(esc, sizeof esc, "\\u%04x", (unsigned)*s);
                buf_puts(b, esc);
            } else {
                buf_append(b, (const char *)s, 1);
            }
        }
    }
    buf_puts(b, "\"");
}

/* ---------------------------------------------------------------- SHA-256 */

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

typedef struct { uint32_t h[8]; unsigned char buf[64]; size_t buflen; uint64_t total; } sha256_ctx;

static void sha256_init(sha256_ctx *c) {
    static const uint32_t iv[8] = {0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,
                                   0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19};
    memcpy(c->h, iv, sizeof iv);
    c->buflen = 0;
    c->total = 0;
}

static void sha256_update(sha256_ctx *c, const void *data, size_t n) {
    const unsigned char *p = data;
    c->total += n;
    if (c->buflen) {
        size_t take = 64 - c->buflen;
        if (take > n) take = n;
        memcpy(c->buf + c->buflen, p, take);
        c->buflen += take;
        p += take;
        n -= take;
        if (c->buflen < 64) return;
        sha256_block(c->h, c->buf);
        c->buflen = 0;
    }
    for (; n >= 64; n -= 64, p += 64) sha256_block(c->h, p);
    if (n) { memcpy(c->buf, p, n); c->buflen = n; }
}

static void sha256_final(sha256_ctx *c, unsigned char out[32]) {
    uint64_t bits = c->total * 8;
    c->buf[c->buflen++] = 0x80;
    if (c->buflen > 56) {
        memset(c->buf + c->buflen, 0, 64 - c->buflen);
        sha256_block(c->h, c->buf);
        c->buflen = 0;
    }
    memset(c->buf + c->buflen, 0, 56 - c->buflen);
    for (int i = 0; i < 8; i++) c->buf[56 + i] = (unsigned char)(bits >> (56 - 8 * i));
    sha256_block(c->h, c->buf);
    for (int i = 0; i < 8; i++) {
        out[i*4]   = (unsigned char)(c->h[i] >> 24);
        out[i*4+1] = (unsigned char)(c->h[i] >> 16);
        out[i*4+2] = (unsigned char)(c->h[i] >> 8);
        out[i*4+3] = (unsigned char)(c->h[i]);
    }
}

static void hex_encode(const unsigned char *in, size_t n, char *out) {
    static const char hx[] = "0123456789abcdef";
    for (size_t i = 0; i < n; i++) { out[2*i] = hx[in[i] >> 4]; out[2*i+1] = hx[in[i] & 15]; }
    out[2*n] = '\0';
}

static int hex_decode(const char *in, unsigned char *out, size_t n) {
    if (strlen(in) != 2 * n) return -1;
    for (size_t i = 0; i < n; i++) {
        int v = 0;
        for (int j = 0; j < 2; j++) {
            char ch = in[2*i + j];
            int d = (ch >= '0' && ch <= '9') ? ch - '0' : (ch >= 'a' && ch <= 'f') ? ch - 'a' + 10 : -1;
            if (d < 0) return -1;
            v = v * 16 + d;
        }
        out[i] = (unsigned char)v;
    }
    return 0;
}

static void sha256_hex(const char *in, size_t n, char out[65]) {
    sha256_ctx c;
    unsigned char d[32];
    sha256_init(&c);
    sha256_update(&c, in, n);
    sha256_final(&c, d);
    hex_encode(d, 32, out);
}

/* PBKDF2-HMAC-SHA256 producing one 32-byte block (RFC 8018). */
static void pbkdf2_sha256(const char *pw, size_t pwlen, const unsigned char *salt, size_t saltlen,
                          unsigned iter, unsigned char out[32]) {
    unsigned char key[64] = {0}, ipad[64], opad[64], u[32];
    sha256_ctx ictx, octx, c;
    if (pwlen > 64) {
        sha256_init(&c);
        sha256_update(&c, pw, pwlen);
        sha256_final(&c, key);
    } else {
        memcpy(key, pw, pwlen);
    }
    for (int i = 0; i < 64; i++) { ipad[i] = key[i] ^ 0x36; opad[i] = key[i] ^ 0x5c; }
    sha256_init(&ictx); sha256_update(&ictx, ipad, 64);
    sha256_init(&octx); sha256_update(&octx, opad, 64);

    static const unsigned char block1[4] = {0, 0, 0, 1};
    c = ictx; sha256_update(&c, salt, saltlen); sha256_update(&c, block1, 4); sha256_final(&c, u);
    c = octx; sha256_update(&c, u, 32); sha256_final(&c, u);
    memcpy(out, u, 32);
    for (unsigned i = 1; i < iter; i++) {
        c = ictx; sha256_update(&c, u, 32); sha256_final(&c, u);
        c = octx; sha256_update(&c, u, 32); sha256_final(&c, u);
        for (int j = 0; j < 32; j++) out[j] ^= u[j];
    }
}

static int ct_equal(const char *a, const char *b) {
    size_t la = strlen(a), lb = strlen(b);
    unsigned char d = (unsigned char)(la != lb);
    size_t n = la < lb ? la : lb;
    for (size_t i = 0; i < n; i++) d |= (unsigned char)(a[i] ^ b[i]);
    return d == 0;
}

static int random_bytes(unsigned char *buf, size_t n) {
    int fd = open("/dev/urandom", O_RDONLY | O_CLOEXEC);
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

static int random_code(char *out, size_t len) {
    unsigned char raw[64];
    if (len > sizeof raw || random_bytes(raw, len) != 0) return -1;
    for (size_t i = 0; i < len; i++) out[i] = CODE_ALPHABET[raw[i] & 31];
    out[len] = '\0';
    return 0;
}

/* -------------------------------------------------------------- text checks */

/* Strict UTF-8: no overlongs, no surrogates, nothing above U+10FFFF. */
static int utf8_valid(const char *str) {
    const unsigned char *s = (const unsigned char *)str;
    while (*s) {
        unsigned c = *s;
        if (c < 0x80) { s++; continue; }
        int n;
        uint32_t cp;
        if (c >= 0xC2 && c <= 0xDF)      { n = 1; cp = c & 0x1F; }
        else if (c >= 0xE0 && c <= 0xEF) { n = 2; cp = c & 0x0F; }
        else if (c >= 0xF0 && c <= 0xF4) { n = 3; cp = c & 0x07; }
        else return 0;
        for (int i = 1; i <= n; i++) {
            if ((s[i] & 0xC0) != 0x80) return 0;
            cp = (cp << 6) | (s[i] & 0x3F);
        }
        if ((n == 2 && cp < 0x800) || (n == 3 && (cp < 0x10000 || cp > 0x10FFFF)) ||
            (cp >= 0xD800 && cp <= 0xDFFF))
            return 0;
        s += n + 1;
    }
    return 1;
}

static size_t utf8_chars(const char *s) {
    size_t n = 0;
    for (; *s; s++) if (((unsigned char)*s & 0xC0) != 0x80) n++;
    return n;
}

/* Removes \r, trims surrounding whitespace in place. */
static void normalize_text(char *s) {
    char *w = s;
    for (char *r = s; *r; r++) if (*r != '\r') *w++ = *r;
    *w = '\0';
    size_t n = strlen(s);
    while (n && (s[n-1] == ' ' || s[n-1] == '\t' || s[n-1] == '\n')) s[--n] = '\0';
    size_t lead = strspn(s, " \t\n");
    if (lead) memmove(s, s + lead, n - lead + 1);
}

static int has_bad_controls(const char *str, int multiline) {
    for (const unsigned char *s = (const unsigned char *)str; *s; s++) {
        if (*s == 0x7f) return 1;
        if (*s < 0x20 && !(multiline && (*s == '\n' || *s == '\t'))) return 1;
    }
    return 0;
}

static int valid_date(const char *s) {
    if (strlen(s) != 10 || s[4] != '-' || s[7] != '-') return 0;
    for (int i = 0; i < 10; i++) if (i != 4 && i != 7 && !isdigit((unsigned char)s[i])) return 0;
    int y = atoi(s), m = atoi(s + 5), d = atoi(s + 8);
    static const int dm[12] = {31,28,31,30,31,30,31,31,30,31,30,31};
    if (y < 2000 || y > 2100 || m < 1 || m > 12 || d < 1) return 0;
    int leap = (y % 4 == 0 && y % 100 != 0) || y % 400 == 0;
    return d <= dm[m-1] + (m == 2 && leap);
}

static void utc_date(time_t t, char out[11]) {
    struct tm tm;
    gmtime_r(&t, &tm);
    strftime(out, 11, "%Y-%m-%d", &tm);
}

static int valid_card_code(const char *s) {
    if (strlen(s) != CARD_CODE_LEN) return 0;
    for (; *s; s++) if (!strchr(CODE_ALPHABET, *s)) return 0;
    return 1;
}

/* ------------------------------------------------------------- form bodies */

typedef struct { int n; char *k[MAX_FORM_FIELDS]; char *v[MAX_FORM_FIELDS]; } form_t;

static int hexval(char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

/* Decodes n bytes of s into out (capacity >= n + 1). Rejects bad escapes and NUL. */
static int url_decode_n(const char *s, size_t n, char *out) {
    size_t o = 0;
    for (size_t i = 0; i < n; i++) {
        int c = (unsigned char)s[i];
        if (c == '%') {
            if (i + 2 >= n) return -1;            /* need two hex digits */
            int hi = hexval(s[i+1]), lo = hexval(s[i+2]);
            if (hi < 0 || lo < 0) return -1;
            c = hi * 16 + lo;
            i += 2;
        } else if (c == '+') {
            c = ' ';
        }
        if (c == 0) return -1;
        out[o++] = (char)c;
    }
    out[o] = '\0';
    return 0;
}

static void form_free(form_t *f) {
    for (int i = 0; i < f->n; i++) { free(f->k[i]); free(f->v[i]); }
    f->n = 0;
}

static int form_parse(const char *body, size_t len, form_t *f) {
    f->n = 0;
    const char *p = body, *end = body + len;
    while (p < end) {
        const char *amp = memchr(p, '&', (size_t)(end - p));
        const char *e = amp ? amp : end;
        if (e > p) {
            if (f->n == MAX_FORM_FIELDS) return -1;
            const char *eq = memchr(p, '=', (size_t)(e - p));
            const char *ke = eq ? eq : e;
            const char *vs = eq ? eq + 1 : e;
            size_t kl = (size_t)(ke - p), vl = (size_t)(e - vs);
            char *k = malloc(kl + 1), *v = malloc(vl + 1);
            if (!k || !v || url_decode_n(p, kl, k) != 0 || url_decode_n(vs, vl, v) != 0) {
                free(k);
                free(v);
                return -1;
            }
            f->k[f->n] = k;
            f->v[f->n] = v;
            f->n++;
        }
        p = amp ? amp + 1 : end;
    }
    return 0;
}

static char *form_get(form_t *f, const char *name) {
    for (int i = 0; i < f->n; i++) if (strcmp(f->k[i], name) == 0) return f->v[i];
    return NULL;
}

/* ------------------------------------------------------------ request ctx */

typedef struct {
    int fd;
    sqlite3 *db;
    char method[16];
    char path[1024];
    char *raw;
    const char *headers;
    char *body;
    size_t body_len;
    form_t form;
    sqlite3_int64 uid;
    char role[16];
    char set_cookie[256];
    sqlite3_int64 now;
    char today[11];
} ctx_t;

#define IS_CANDIDATE(c) (strcmp((c)->role, "candidate") == 0)
#define IS_EMPLOYER(c)  (strcmp((c)->role, "employer") == 0)

/* Returns a validated, normalized form field, or NULL with err set.
 * Missing fields are treated as empty. */
static const char *field(ctx_t *c, const char *name, size_t minc, size_t maxc, int multiline, char *err) {
    char *v = form_get(&c->form, name);
    static char empty[1] = "";
    if (!v) v = empty;
    if (!utf8_valid(v)) { snprintf(err, ERRLEN, "%s is not valid UTF-8 text", name); return NULL; }
    if (v != empty) normalize_text(v);
    if (has_bad_controls(v, multiline)) { snprintf(err, ERRLEN, "%s contains invalid characters", name); return NULL; }
    size_t n = utf8_chars(v);
    if (n < minc || n > maxc) {
        if (minc > 0 && n == 0) snprintf(err, ERRLEN, "%s is required", name);
        else snprintf(err, ERRLEN, "%s must be %zu-%zu characters", name, minc, maxc);
        return NULL;
    }
    return v;
}

static int field_int(ctx_t *c, const char *name, long min, long max, long *out, char *err) {
    const char *v = form_get(&c->form, name);
    if (!v || !*v) { snprintf(err, ERRLEN, "%s is required", name); return -1; }
    size_t n = strlen(v);
    if (n > 9) { snprintf(err, ERRLEN, "%s must be a whole number between %ld and %ld", name, min, max); return -1; }
    for (size_t i = 0; i < n; i++)
        if (!isdigit((unsigned char)v[i])) { snprintf(err, ERRLEN, "%s must be a whole number between %ld and %ld", name, min, max); return -1; }
    long x = strtol(v, NULL, 10);
    if (x < min || x > max) { snprintf(err, ERRLEN, "%s must be a whole number between %ld and %ld", name, min, max); return -1; }
    *out = x;
    return 0;
}

/* Lower-cases, trims, de-duplicates a comma separated skill list. */
static int normalize_skills(const char *in, char *out, size_t outlen, int min_items, char *err) {
    char items[MAX_SKILLS][MAX_SKILL_BYTES + 1];
    int n = 0;
    const char *p = in;
    while (1) {
        const char *comma = strchr(p, ',');
        size_t l = comma ? (size_t)(comma - p) : strlen(p);
        const char *s = p;
        while (l && (*s == ' ' || *s == '\t')) { s++; l--; }
        while (l && (s[l-1] == ' ' || s[l-1] == '\t')) l--;
        if (l) {
            if (l > MAX_SKILL_BYTES) { snprintf(err, ERRLEN, "each skill must be at most %d characters", MAX_SKILL_BYTES); return -1; }
            char tmp[MAX_SKILL_BYTES + 1];
            for (size_t i = 0; i < l; i++) {
                unsigned char ch = (unsigned char)s[i];
                tmp[i] = (char)(ch < 0x80 ? tolower(ch) : ch);
            }
            tmp[l] = '\0';
            int dup = 0;
            for (int i = 0; i < n; i++) if (strcmp(items[i], tmp) == 0) dup = 1;
            if (!dup) {
                if (n == MAX_SKILLS) { snprintf(err, ERRLEN, "at most %d skills", MAX_SKILLS); return -1; }
                memcpy(items[n++], tmp, l + 1);
            }
        }
        if (!comma) break;
        p = comma + 1;
    }
    if (n < min_items) { snprintf(err, ERRLEN, "add at least %d skill", min_items); return -1; }
    size_t o = 0;
    out[0] = '\0';
    for (int i = 0; i < n; i++) {
        size_t l = strlen(items[i]);
        if (o + l + 2 > outlen) { snprintf(err, ERRLEN, "skill list is too long"); return -1; }
        if (i) out[o++] = ',';
        memcpy(out + o, items[i], l);
        o += l;
        out[o] = '\0';
    }
    return 0;
}

/* ------------------------------------------------------------------ sqlite */

/* types: 'i' = int, 'L' = sqlite3_int64, 't' = const char * (NULL binds NULL) */
static sqlite3_stmt *qv(sqlite3 *db, const char *sql, const char *types, va_list ap) {
    sqlite3_stmt *st;
    if (sqlite3_prepare_v2(db, sql, -1, &st, NULL) != SQLITE_OK) {
        logmsg("sqlite prepare failed: %s | %.100s", sqlite3_errmsg(db), sql);
        return NULL;
    }
    for (int i = 0; types[i]; i++) {
        int rc;
        if (types[i] == 'i') {
            rc = sqlite3_bind_int64(st, i + 1, (sqlite3_int64)va_arg(ap, int));
        } else if (types[i] == 'L') {
            rc = sqlite3_bind_int64(st, i + 1, va_arg(ap, sqlite3_int64));
        } else if (types[i] == 't') {
            const char *s = va_arg(ap, const char *);
            rc = s ? sqlite3_bind_text(st, i + 1, s, -1, SQLITE_TRANSIENT) : sqlite3_bind_null(st, i + 1);
        } else {
            rc = SQLITE_MISUSE;
        }
        if (rc != SQLITE_OK) {
            logmsg("sqlite bind %d failed: %s", i + 1, sqlite3_errmsg(db));
            sqlite3_finalize(st);
            return NULL;
        }
    }
    return st;
}

static sqlite3_stmt *q(sqlite3 *db, const char *sql, const char *types, ...) {
    va_list ap;
    va_start(ap, types);
    sqlite3_stmt *st = qv(db, sql, types, ap);
    va_end(ap);
    return st;
}

/* Runs a statement to completion. Returns SQLITE_DONE on success or the error code. */
static int x(sqlite3 *db, const char *sql, const char *types, ...) {
    va_list ap;
    va_start(ap, types);
    sqlite3_stmt *st = qv(db, sql, types, ap);
    va_end(ap);
    if (!st) return SQLITE_ERROR;
    int rc;
    while ((rc = sqlite3_step(st)) == SQLITE_ROW) {}
    if (rc != SQLITE_DONE && rc != SQLITE_CONSTRAINT)
        logmsg("sqlite step failed: %s | %.100s", sqlite3_errmsg(db), sql);
    sqlite3_finalize(st);
    return rc;
}

static void json_row(buf_t *b, sqlite3_stmt *st) {
    int n = sqlite3_column_count(st);
    buf_puts(b, "{");
    for (int i = 0; i < n; i++) {
        if (i) buf_puts(b, ",");
        buf_json_str(b, sqlite3_column_name(st, i));
        buf_puts(b, ":");
        switch (sqlite3_column_type(st, i)) {
        case SQLITE_INTEGER: buf_printf(b, "%lld", (long long)sqlite3_column_int64(st, i)); break;
        case SQLITE_FLOAT:   buf_printf(b, "%.2f", sqlite3_column_double(st, i)); break;
        case SQLITE_NULL:    buf_puts(b, "null"); break;
        default:             buf_json_str(b, (const char *)sqlite3_column_text(st, i));
        }
    }
    buf_puts(b, "}");
}

/* Appends a JSON array of all rows and finalizes st. Returns 0 or -1. */
static int json_rows(buf_t *b, sqlite3_stmt *st) {
    int rc, n = 0;
    buf_puts(b, "[");
    while ((rc = sqlite3_step(st)) == SQLITE_ROW) {
        if (n++) buf_puts(b, ",");
        json_row(b, st);
    }
    buf_puts(b, "]");
    sqlite3_finalize(st);
    return rc == SQLITE_DONE ? 0 : -1;
}

static const char *SCHEMA =
    "CREATE TABLE IF NOT EXISTS users ("
    "  id           INTEGER PRIMARY KEY,"
    "  role         TEXT NOT NULL CHECK (role IN ('candidate','employer')),"
    "  email        TEXT NOT NULL UNIQUE COLLATE NOCASE,"
    "  pw_salt      TEXT NOT NULL,"
    "  pw_hash      TEXT NOT NULL,"
    "  pw_iter      INTEGER NOT NULL,"
    "  display_name TEXT NOT NULL,"
    "  headline     TEXT NOT NULL DEFAULT '',"
    "  skills       TEXT NOT NULL DEFAULT '',"
    "  company      TEXT NOT NULL DEFAULT '',"
    "  created_at   INTEGER NOT NULL);"
    "CREATE TABLE IF NOT EXISTS sessions ("
    "  token_hash TEXT PRIMARY KEY,"
    "  user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,"
    "  expires_at INTEGER NOT NULL);"
    "CREATE TABLE IF NOT EXISTS sprints ("
    "  id                  INTEGER PRIMARY KEY,"
    "  employer_id         INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,"
    "  title               TEXT NOT NULL,"
    "  role_title          TEXT NOT NULL,"
    "  brief               TEXT NOT NULL,"
    "  curveball           TEXT NOT NULL,"
    "  curveball_after_min INTEGER NOT NULL CHECK (curveball_after_min BETWEEN 0 AND 10080),"
    "  skills              TEXT NOT NULL,"
    "  salary_min          INTEGER NOT NULL CHECK (salary_min > 0),"
    "  salary_max          INTEGER NOT NULL CHECK (salary_max >= salary_min),"
    "  stipend             INTEGER NOT NULL CHECK (stipend > 0),"
    "  deadline            TEXT NOT NULL,"
    "  closed              INTEGER NOT NULL DEFAULT 0,"
    "  created_at          INTEGER NOT NULL);"
    "CREATE TABLE IF NOT EXISTS submissions ("
    "  id           INTEGER PRIMARY KEY,"
    "  sprint_id    INTEGER NOT NULL REFERENCES sprints(id) ON DELETE CASCADE,"
    "  candidate_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,"
    "  anon_label   TEXT NOT NULL,"
    "  started_at   INTEGER NOT NULL,"
    "  submitted_at INTEGER,"
    "  work         TEXT,"
    "  link         TEXT,"
    "  cards        TEXT NOT NULL DEFAULT '',"
    "  score        INTEGER CHECK (score BETWEEN 1 AND 5),"
    "  feedback     TEXT,"
    "  reviewed_at  INTEGER,"
    "  paid_at      INTEGER,"
    "  reveal       TEXT NOT NULL DEFAULT 'none' CHECK (reveal IN ('none','requested','accepted','declined')),"
    "  UNIQUE (sprint_id, candidate_id));"
    "CREATE TABLE IF NOT EXISTS proof_cards ("
    "  id            INTEGER PRIMARY KEY,"
    "  code          TEXT NOT NULL UNIQUE,"
    "  submission_id INTEGER NOT NULL UNIQUE REFERENCES submissions(id) ON DELETE CASCADE,"
    "  candidate_id  INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,"
    "  is_public     INTEGER NOT NULL DEFAULT 0,"
    "  issued_at     INTEGER NOT NULL);"
    "CREATE TABLE IF NOT EXISTS messages ("
    "  id            INTEGER PRIMARY KEY,"
    "  submission_id INTEGER NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,"
    "  sender_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,"
    "  body          TEXT NOT NULL,"
    "  created_at    INTEGER NOT NULL);"
    "CREATE INDEX IF NOT EXISTS idx_sessions_user    ON sessions(user_id);"
    "CREATE INDEX IF NOT EXISTS idx_sprints_employer ON sprints(employer_id);"
    "CREATE INDEX IF NOT EXISTS idx_sub_candidate    ON submissions(candidate_id);"
    "CREATE INDEX IF NOT EXISTS idx_cards_candidate  ON proof_cards(candidate_id);"
    "CREATE INDEX IF NOT EXISTS idx_messages_sub     ON messages(submission_id);";

static sqlite3 *db_connect(void) {
    sqlite3 *db = NULL;
    if (sqlite3_open_v2(g_db_path, &db, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE, NULL) != SQLITE_OK) {
        logmsg("cannot open database %s: %s", g_db_path, db ? sqlite3_errmsg(db) : "?");
        sqlite3_close(db);
        return NULL;
    }
    sqlite3_busy_timeout(db, 5000);
    if (sqlite3_exec(db, "PRAGMA foreign_keys=ON;", NULL, NULL, NULL) != SQLITE_OK) {
        sqlite3_close(db);
        return NULL;
    }
    return db;
}

static int db_init(void) {
    sqlite3 *db = db_connect();
    if (!db) return -1;
    char *err = NULL;
    if (sqlite3_exec(db, "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;", NULL, NULL, &err) != SQLITE_OK ||
        sqlite3_exec(db, SCHEMA, NULL, NULL, &err) != SQLITE_OK) {
        logmsg("schema setup failed: %s", err ? err : "?");
        sqlite3_free(err);
        sqlite3_close(db);
        return -1;
    }
    sqlite3_close(db);
    return 0;
}

/* -------------------------------------------------------------------- http */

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
    case 201: return "Created";
    case 400: return "Bad Request";
    case 401: return "Unauthorized";
    case 403: return "Forbidden";
    case 404: return "Not Found";
    case 405: return "Method Not Allowed";
    case 409: return "Conflict";
    case 413: return "Payload Too Large";
    case 503: return "Service Unavailable";
    default:  return "Internal Server Error";
    }
}

static void send_response(ctx_t *c, int status, const char *ctype, const char *body, size_t n, int is_static) {
    buf_t h = {0};
    buf_printf(&h,
               "HTTP/1.1 %d %s\r\n"
               "Content-Type: %s\r\n"
               "Content-Length: %zu\r\n"
               "Connection: close\r\n"
               "X-Content-Type-Options: nosniff\r\n"
               "X-Frame-Options: DENY\r\n"
               "Referrer-Policy: no-referrer\r\n"
               "Cache-Control: %s\r\n",
               status, reason(status), ctype, n, is_static ? "no-cache" : "no-store");
    if (is_static)
        buf_puts(&h, "Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self'; "
                     "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
                     "form-action 'self'\r\n");
    if (c->set_cookie[0]) buf_printf(&h, "Set-Cookie: %s\r\n", c->set_cookie);
    buf_puts(&h, "\r\n");
    send_all(c->fd, h.data, h.len);
    if (n) send_all(c->fd, body, n);
    free(h.data);
}

static int reply(ctx_t *c, int status, buf_t *b) {
    send_response(c, status, "application/json; charset=utf-8", b->data ? b->data : "", b->len, 0);
    free(b->data);
    b->data = NULL;
    b->len = b->cap = 0;
    return status;
}

static int fail(ctx_t *c, int status, const char *msg) {
    buf_t b = {0};
    buf_puts(&b, "{\"error\":");
    buf_json_str(&b, msg);
    buf_puts(&b, "}");
    return reply(c, status, &b);
}

static int db_fail(ctx_t *c) { return fail(c, 500, "database error, please try again"); }

static int ok(ctx_t *c) {
    buf_t b = {0};
    buf_puts(&b, "{\"ok\":true}");
    return reply(c, 200, &b);
}

/* 1 = found, 0 = absent, -1 = present but longer than outlen allows. */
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

static int get_cookie(const char *headers, const char *name, char *out, size_t outlen) {
    char ck[4096];
    if (get_header(headers, "Cookie", ck, sizeof ck) != 1) return 0;
    size_t nl = strlen(name);
    char *p = ck;
    while (*p) {
        while (*p == ' ' || *p == ';') p++;
        char *e = strchr(p, ';');
        size_t l = e ? (size_t)(e - p) : strlen(p);
        if (l > nl && strncmp(p, name, nl) == 0 && p[nl] == '=') {
            size_t vl = l - nl - 1;
            if (vl >= outlen) return 0;
            memcpy(out, p + nl + 1, vl);
            out[vl] = '\0';
            return 1;
        }
        if (!e) break;
        p = e + 1;
    }
    return 0;
}

/* Returns 0 on success, an HTTP status to reply with, or -1 to drop the connection. */
static int read_request(ctx_t *c) {
    size_t cap = 4096, len = 0;
    char *buf = malloc(cap);
    char *hdr_end = NULL;
    time_t start = time(NULL);
    if (!buf) return -1;
    c->raw = buf;

    while (!hdr_end) {
        if (time(NULL) - start > REQUEST_DEADLINE_SEC) return -1;
        if (len + 1 >= cap) {
            if (cap >= MAX_HEADER_BYTES) return 413;
            cap *= 2;
            char *nb = realloc(buf, cap);
            if (!nb) return -1;
            buf = c->raw = nb;
        }
        ssize_t r = recv(c->fd, buf + len, cap - len - 1, 0);
        if (r < 0 && errno == EINTR) continue;
        if (r <= 0) return -1;
        len += (size_t)r;
        buf[len] = '\0';
        hdr_end = strstr(buf, "\r\n\r\n");
    }
    size_t hdr_len = (size_t)(hdr_end - buf);
    *hdr_end = '\0';
    c->headers = buf;

    /* request line: METHOD SP target SP HTTP/1.x */
    const char *eol = strstr(buf, "\r\n");
    size_t rl = eol ? (size_t)(eol - buf) : strlen(buf);
    char line[1200];
    if (rl >= sizeof line) return 400;
    memcpy(line, buf, rl);
    line[rl] = '\0';
    char *sp1 = strchr(line, ' ');
    if (!sp1) return 400;
    *sp1 = '\0';
    char *target = sp1 + 1;
    char *sp2 = strchr(target, ' ');
    if (!sp2) return 400;
    *sp2 = '\0';
    const char *version = sp2 + 1;
    if (!line[0] || strlen(line) >= sizeof c->method) return 400;
    if (strncmp(version, "HTTP/1.", 7) != 0 || strlen(version) != 8) return 400;
    if (target[0] != '/') return 400;
    char *qs = strchr(target, '?');
    if (qs) *qs = '\0';
    for (const unsigned char *t = (const unsigned char *)target; *t; t++)
        if (*t <= 0x20 || *t >= 0x7f) return 400;
    if (strlen(target) >= sizeof c->path) return 400;
    strcpy(c->method, line);
    strcpy(c->path, target);

    char tmp[32];
    if (get_header(buf, "Transfer-Encoding", tmp, sizeof tmp) != 0) return 400;
    size_t clen = 0;
    int hv = get_header(buf, "Content-Length", tmp, sizeof tmp);
    if (hv == -1) return 400;
    if (hv == 1) {
        size_t n = strlen(tmp);
        if (n == 0) return 400;
        for (size_t i = 0; i < n; i++) if (!isdigit((unsigned char)tmp[i])) return 400;
        if (n > 9) return 413;
        clen = (size_t)strtoul(tmp, NULL, 10);
        if (clen > MAX_BODY_BYTES) return 413;
    }
    size_t need = hdr_len + 4 + clen;
    if (need + 1 > cap) {
        char *nb = realloc(buf, need + 1);
        if (!nb) return -1;
        buf = c->raw = nb;
        c->headers = buf;
        cap = need + 1;
    }
    while (len < need) {
        if (time(NULL) - start > REQUEST_DEADLINE_SEC) return -1;
        ssize_t r = recv(c->fd, buf + len, need - len, 0);
        if (r < 0 && errno == EINTR) continue;
        if (r <= 0) return -1;
        len += (size_t)r;
    }
    buf[need] = '\0';
    c->body = buf + hdr_len + 4;
    c->body_len = clen;
    return 0;
}

/* Rejects cross-site POSTs: custom header + same-origin check. */
static int csrf_ok(ctx_t *c) {
    char xr[32], origin[300], host[256];
    if (get_header(c->headers, "X-Requested-With", xr, sizeof xr) != 1 || strcmp(xr, "carryover") != 0) return 0;
    int ho = get_header(c->headers, "Origin", origin, sizeof origin);
    if (ho == -1) return 0;
    if (ho == 1) {
        if (get_header(c->headers, "Host", host, sizeof host) != 1) return 0;
        const char *o = strstr(origin, "://");
        if (!o || strcmp(o + 3, host) != 0) return 0;
    }
    return 1;
}

/* ---------------------------------------------------------------- sessions */

static void load_session(ctx_t *c) {
    char tok[80], h[65];
    if (!get_cookie(c->headers, "co_session", tok, sizeof tok) || strlen(tok) != 64) return;
    sha256_hex(tok, 64, h);
    sqlite3_stmt *st = q(c->db,
        "SELECT u.id, u.role FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token_hash = ? AND s.expires_at > ?", "tL", h, c->now);
    if (!st) return;
    if (sqlite3_step(st) == SQLITE_ROW) {
        c->uid = sqlite3_column_int64(st, 0);
        snprintf(c->role, sizeof c->role, "%s", (const char *)sqlite3_column_text(st, 1));
    }
    sqlite3_finalize(st);
}

static int create_session(ctx_t *c, sqlite3_int64 uid) {
    unsigned char raw[32];
    char tok[65], h[65];
    if (random_bytes(raw, sizeof raw) != 0) return -1;
    hex_encode(raw, sizeof raw, tok);
    sha256_hex(tok, 64, h);
    x(c->db, "DELETE FROM sessions WHERE expires_at <= ?", "L", c->now);
    if (x(c->db, "INSERT INTO sessions(token_hash, user_id, expires_at) VALUES (?, ?, ?)", "tLL",
          h, uid, c->now + (sqlite3_int64)SESSION_TTL_SEC) != SQLITE_DONE)
        return -1;
    snprintf(c->set_cookie, sizeof c->set_cookie,
             "co_session=%s; Path=/; HttpOnly; SameSite=Strict; Max-Age=%d%s",
             tok, SESSION_TTL_SEC, g_secure_cookies ? "; Secure" : "");
    c->uid = uid;
    return 0;
}

/* ------------------------------------------------------------------ routes */

static const char *USER_COLS = "SELECT id, role, email, display_name, headline, skills, company, created_at FROM users WHERE id = ?";

static int reply_me(ctx_t *c, int status) {
    sqlite3_stmt *st = q(c->db, USER_COLS, "L", c->uid);
    if (!st) return db_fail(c);
    if (sqlite3_step(st) != SQLITE_ROW) { sqlite3_finalize(st); return fail(c, 401, "please log in"); }
    buf_t b = {0};
    buf_puts(&b, "{\"user\":");
    json_row(&b, st);
    buf_puts(&b, "}");
    sqlite3_finalize(st);
    return reply(c, status, &b);
}

static int valid_email(const char *e) {
    const char *at = strchr(e, '@');
    if (!at || at == e || strchr(at + 1, '@')) return 0;
    const char *dot = strrchr(at, '.');
    if (!dot || dot == at + 1 || !dot[1]) return 0;
    for (; *e; e++) if (*e == ' ' || *e == '\t' || (unsigned char)*e < 0x21) return 0;
    return 1;
}

static int h_register(ctx_t *c) {
    char err[ERRLEN];
    const char *role = form_get(&c->form, "role");
    if (!role || (strcmp(role, "candidate") != 0 && strcmp(role, "employer") != 0))
        return fail(c, 400, "role must be candidate or employer");
    const char *email = field(c, "email", 3, 254, 0, err);
    if (!email) return fail(c, 400, err);
    if (!valid_email(email)) return fail(c, 400, "email address looks invalid");
    const char *pw = form_get(&c->form, "password");
    if (!pw || !utf8_valid(pw) || strlen(pw) < 8 || strlen(pw) > 128)
        return fail(c, 400, "password must be 8-128 characters");
    const char *name = field(c, "display_name", 1, 80, 0, err);
    if (!name) return fail(c, 400, err);
    const char *company = "";
    if (strcmp(role, "employer") == 0) {
        company = field(c, "company", 1, 120, 0, err);
        if (!company) return fail(c, 400, err);
    }

    sqlite3_stmt *st = q(c->db, "SELECT 1 FROM users WHERE email = ?", "t", email);
    if (!st) return db_fail(c);
    int exists = sqlite3_step(st) == SQLITE_ROW;
    sqlite3_finalize(st);
    if (exists) return fail(c, 409, "an account with that email already exists");

    unsigned char salt[16], dk[32];
    char salt_hex[33], dk_hex[65];
    if (random_bytes(salt, sizeof salt) != 0) return fail(c, 500, "randomness unavailable");
    pbkdf2_sha256(pw, strlen(pw), salt, sizeof salt, PBKDF2_ITERATIONS, dk);
    hex_encode(salt, sizeof salt, salt_hex);
    hex_encode(dk, sizeof dk, dk_hex);

    int rc = x(c->db,
        "INSERT INTO users(role, email, pw_salt, pw_hash, pw_iter, display_name, company, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", "ttttittL",
        role, email, salt_hex, dk_hex, PBKDF2_ITERATIONS, name, company, c->now);
    if (rc == SQLITE_CONSTRAINT) return fail(c, 409, "an account with that email already exists");
    if (rc != SQLITE_DONE) return db_fail(c);
    if (create_session(c, sqlite3_last_insert_rowid(c->db)) != 0) return db_fail(c);
    return reply_me(c, 201);
}

static int h_login(ctx_t *c) {
    char err[ERRLEN];
    const char *email = field(c, "email", 1, 254, 0, err);
    const char *pw = form_get(&c->form, "password");
    if (!email || !pw || strlen(pw) > 128) return fail(c, 401, "wrong email or password");

    sqlite3_stmt *st = q(c->db, "SELECT id, pw_salt, pw_hash, pw_iter FROM users WHERE email = ?", "t", email);
    if (!st) return db_fail(c);
    sqlite3_int64 uid = 0;
    char salt_hex[33] = "00000000000000000000000000000000", hash_hex[65] = "";
    int iter = PBKDF2_ITERATIONS;
    if (sqlite3_step(st) == SQLITE_ROW) {
        uid = sqlite3_column_int64(st, 0);
        snprintf(salt_hex, sizeof salt_hex, "%s", (const char *)sqlite3_column_text(st, 1));
        snprintf(hash_hex, sizeof hash_hex, "%s", (const char *)sqlite3_column_text(st, 2));
        iter = sqlite3_column_int(st, 3);
    }
    sqlite3_finalize(st);
    if (iter < 1 || iter > 10000000) iter = PBKDF2_ITERATIONS;

    unsigned char salt[16], dk[32];
    char dk_hex[65];
    if (hex_decode(salt_hex, salt, sizeof salt) != 0) memset(salt, 0, sizeof salt);
    /* Always derive, even for unknown emails, so timing does not reveal accounts. */
    pbkdf2_sha256(pw, strlen(pw), salt, sizeof salt, (unsigned)iter, dk);
    hex_encode(dk, sizeof dk, dk_hex);
    if (!uid || !ct_equal(dk_hex, hash_hex)) return fail(c, 401, "wrong email or password");
    if (create_session(c, uid) != 0) return db_fail(c);
    return reply_me(c, 200);
}

static int h_logout(ctx_t *c) {
    char tok[80], h[65];
    if (get_cookie(c->headers, "co_session", tok, sizeof tok) && strlen(tok) == 64) {
        sha256_hex(tok, 64, h);
        x(c->db, "DELETE FROM sessions WHERE token_hash = ?", "t", h);
    }
    snprintf(c->set_cookie, sizeof c->set_cookie,
             "co_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0%s", g_secure_cookies ? "; Secure" : "");
    return ok(c);
}

static int h_profile(ctx_t *c) {
    char err[ERRLEN], skills[1100] = "";
    const char *name = field(c, "display_name", 1, 80, 0, err);
    if (!name) return fail(c, 400, err);
    const char *headline = field(c, "headline", 0, 160, 0, err);
    if (!headline) return fail(c, 400, err);
    const char *company = "";
    if (IS_CANDIDATE(c)) {
        const char *raw = field(c, "skills", 0, 1000, 0, err);
        if (!raw) return fail(c, 400, err);
        if (normalize_skills(raw, skills, sizeof skills, 0, err) != 0) return fail(c, 400, err);
    } else {
        company = field(c, "company", 1, 120, 0, err);
        if (!company) return fail(c, 400, err);
    }
    if (x(c->db, "UPDATE users SET display_name = ?, headline = ?, skills = ?, company = ? WHERE id = ?",
          "ttttL", name, headline, skills, company, c->uid) != SQLITE_DONE)
        return db_fail(c);
    return reply_me(c, 200);
}

/* Employer accountability numbers, computed from real activity. */
#define EMPLOYER_STATS_CTE \
    "WITH es AS (SELECT p.employer_id AS eid," \
    "  SUM(s.submitted_at IS NOT NULL) AS submitted," \
    "  SUM(s.reviewed_at IS NOT NULL) AS reviewed," \
    "  SUM(s.paid_at IS NOT NULL) AS paid," \
    "  AVG(CASE WHEN s.reviewed_at IS NOT NULL THEN (s.reviewed_at - s.submitted_at) / 3600.0 END) AS avg_review_hours" \
    "  FROM sprints p JOIN submissions s ON s.sprint_id = p.id GROUP BY p.employer_id) "

/* ?1 = today, ?2 = uid */
#define SPRINT_SELECT \
    EMPLOYER_STATS_CTE \
    "SELECT p.id, p.title, p.role_title, p.brief, p.skills, p.salary_min, p.salary_max, p.stipend," \
    "  p.deadline, p.curveball_after_min, p.closed, p.created_at," \
    "  (p.closed = 0 AND p.deadline >= ?1) AS is_open," \
    "  e.company, (p.employer_id = ?2) AS is_mine," \
    "  CASE WHEN p.employer_id = ?2 THEN p.curveball END AS curveball," \
    "  (SELECT COUNT(*) FROM submissions s WHERE s.sprint_id = p.id AND s.submitted_at IS NOT NULL) AS submitted_count," \
    "  (SELECT COUNT(*) FROM submissions s WHERE s.sprint_id = p.id AND s.submitted_at IS NULL) AS in_progress_count," \
    "  (SELECT COUNT(*) FROM submissions s WHERE s.sprint_id = p.id AND s.submitted_at IS NOT NULL AND s.reviewed_at IS NULL) AS pending_review_count," \
    "  (SELECT s.id FROM submissions s WHERE s.sprint_id = p.id AND s.candidate_id = ?2) AS my_submission_id," \
    "  COALESCE(es.submitted, 0) AS employer_submissions," \
    "  COALESCE(es.reviewed, 0) AS employer_reviewed," \
    "  COALESCE(es.paid, 0) AS employer_paid," \
    "  es.avg_review_hours AS employer_avg_review_hours " \
    "FROM sprints p JOIN users e ON e.id = p.employer_id LEFT JOIN es ON es.eid = p.employer_id "

#define SPRINT_VISIBLE \
    "((p.closed = 0 AND p.deadline >= ?1) OR p.employer_id = ?2 OR " \
    " EXISTS (SELECT 1 FROM submissions s WHERE s.sprint_id = p.id AND s.candidate_id = ?2))"

static int h_sprints_list(ctx_t *c) {
    sqlite3_stmt *st = q(c->db,
        SPRINT_SELECT "WHERE " SPRINT_VISIBLE " ORDER BY is_open DESC, p.deadline ASC, p.id DESC LIMIT 500",
        "tL", c->today, c->uid);
    if (!st) return db_fail(c);
    buf_t b = {0};
    buf_puts(&b, "{\"sprints\":");
    if (json_rows(&b, st) != 0) { free(b.data); return db_fail(c); }
    buf_puts(&b, "}");
    return reply(c, 200, &b);
}

static int h_sprint_get(ctx_t *c, sqlite3_int64 id) {
    sqlite3_stmt *st = q(c->db, SPRINT_SELECT "WHERE " SPRINT_VISIBLE " AND p.id = ?3", "tLL", c->today, c->uid, id);
    if (!st) return db_fail(c);
    int rc = sqlite3_step(st);
    if (rc != SQLITE_ROW) { sqlite3_finalize(st); return rc == SQLITE_DONE ? fail(c, 404, "sprint not found") : db_fail(c); }
    buf_t b = {0};
    buf_puts(&b, "{\"sprint\":");
    json_row(&b, st);
    buf_puts(&b, "}");
    sqlite3_finalize(st);
    return reply(c, 200, &b);
}

static int h_sprint_create(ctx_t *c) {
    if (!IS_EMPLOYER(c)) return fail(c, 403, "only employers can post Sprints");
    char err[ERRLEN], skills[1100], maxdate[11];
    long cb_after, smin, smax, stipend;
    const char *title = field(c, "title", 3, 120, 0, err);
    if (!title) return fail(c, 400, err);
    const char *role_title = field(c, "role_title", 2, 120, 0, err);
    if (!role_title) return fail(c, 400, err);
    const char *brief = field(c, "brief", 20, 8000, 1, err);
    if (!brief) return fail(c, 400, err);
    const char *curveball = field(c, "curveball", 10, 4000, 1, err);
    if (!curveball) return fail(c, 400, err);
    if (field_int(c, "curveball_after_min", 0, 10080, &cb_after, err)) return fail(c, 400, err);
    const char *raw_skills = field(c, "skills", 1, 1000, 0, err);
    if (!raw_skills) return fail(c, 400, err);
    if (normalize_skills(raw_skills, skills, sizeof skills, 1, err) != 0) return fail(c, 400, err);
    if (field_int(c, "salary_min", 1, 10000000, &smin, err)) return fail(c, 400, err);
    if (field_int(c, "salary_max", 1, 10000000, &smax, err)) return fail(c, 400, err);
    if (smax < smin) return fail(c, 400, "salary_max must be at least salary_min");
    if (field_int(c, "stipend", 1, 100000, &stipend, err)) return fail(c, 400, err);
    const char *deadline = field(c, "deadline", 10, 10, 0, err);
    if (!deadline) return fail(c, 400, "deadline must be a date (YYYY-MM-DD)");
    if (!valid_date(deadline)) return fail(c, 400, "deadline must be a real date (YYYY-MM-DD)");
    utc_date((time_t)c->now + 366 * 86400, maxdate);
    if (strcmp(deadline, c->today) < 0) return fail(c, 400, "deadline cannot be in the past");
    if (strcmp(deadline, maxdate) > 0) return fail(c, 400, "deadline must be within a year");

    if (x(c->db,
          "INSERT INTO sprints(employer_id, title, role_title, brief, curveball, curveball_after_min, skills,"
          " salary_min, salary_max, stipend, deadline, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
          "LttttLtLLLtL",
          c->uid, title, role_title, brief, curveball, (sqlite3_int64)cb_after, skills,
          (sqlite3_int64)smin, (sqlite3_int64)smax, (sqlite3_int64)stipend, deadline, c->now) != SQLITE_DONE)
        return db_fail(c);
    return h_sprint_get(c, sqlite3_last_insert_rowid(c->db));
}

static int h_sprint_close(ctx_t *c, sqlite3_int64 id) {
    if (!IS_EMPLOYER(c)) return fail(c, 403, "only employers can close Sprints");
    if (x(c->db, "UPDATE sprints SET closed = 1 WHERE id = ? AND employer_id = ?", "LL", id, c->uid) != SQLITE_DONE)
        return db_fail(c);
    if (sqlite3_changes(c->db) == 0) return fail(c, 404, "sprint not found");
    return h_sprint_get(c, id);
}

static int h_sprint_start(ctx_t *c, sqlite3_int64 id) {
    if (!IS_CANDIDATE(c)) return fail(c, 403, "only candidates can take Sprints");
    sqlite3_stmt *st = q(c->db, "SELECT closed, deadline FROM sprints WHERE id = ?", "L", id);
    if (!st) return db_fail(c);
    if (sqlite3_step(st) != SQLITE_ROW) { sqlite3_finalize(st); return fail(c, 404, "sprint not found"); }
    int is_open = sqlite3_column_int(st, 0) == 0 && strcmp((const char *)sqlite3_column_text(st, 1), c->today) >= 0;
    sqlite3_finalize(st);
    if (!is_open) return fail(c, 409, "this Sprint is closed");

    char label[16] = "Candidate ";
    if (random_code(label + 10, 5) != 0) return fail(c, 500, "randomness unavailable");
    int rc = x(c->db, "INSERT INTO submissions(sprint_id, candidate_id, anon_label, started_at) VALUES (?, ?, ?, ?)",
               "LLtL", id, c->uid, label, c->now);
    if (rc == SQLITE_CONSTRAINT) return fail(c, 409, "you already started this Sprint");
    if (rc != SQLITE_DONE) return db_fail(c);
    buf_t b = {0};
    buf_printf(&b, "{\"submission_id\":%lld}", (long long)sqlite3_last_insert_rowid(c->db));
    return reply(c, 201, &b);
}

static int h_my_submissions(ctx_t *c) {
    if (!IS_CANDIDATE(c)) return fail(c, 403, "only candidates have Sprint submissions");
    sqlite3_stmt *st = q(c->db,
        "SELECT s.id AS submission_id, p.id AS sprint_id, p.title, p.role_title, p.brief, p.skills,"
        "  p.stipend, p.salary_min, p.salary_max, p.deadline, e.company, s.anon_label,"
        "  s.started_at, s.started_at + p.curveball_after_min * 60 AS curveball_at,"
        "  CASE WHEN ?2 >= s.started_at + p.curveball_after_min * 60 THEN p.curveball END AS curveball,"
        "  s.submitted_at, s.work, s.link, s.cards, s.score, s.feedback, s.reviewed_at, s.paid_at, s.reveal,"
        "  (p.deadline >= ?3) AS before_deadline,"
        "  CASE WHEN s.reveal = 'accepted' THEN e.display_name END AS employer_contact_name,"
        "  CASE WHEN s.reveal = 'accepted' THEN e.email END AS employer_contact_email,"
        "  (SELECT pc.code FROM proof_cards pc WHERE pc.submission_id = s.id) AS card_code "
        "FROM submissions s JOIN sprints p ON p.id = s.sprint_id JOIN users e ON e.id = p.employer_id "
        "WHERE s.candidate_id = ?1 ORDER BY s.started_at DESC, s.id DESC",
        "LLt", c->uid, c->now, c->today);
    if (!st) return db_fail(c);
    buf_t b = {0};
    buf_printf(&b, "{\"now\":%lld,\"submissions\":", (long long)c->now);
    if (json_rows(&b, st) != 0) { free(b.data); return db_fail(c); }
    buf_puts(&b, "}");
    return reply(c, 200, &b);
}

static int h_submit(ctx_t *c, sqlite3_int64 id) {
    if (!IS_CANDIDATE(c)) return fail(c, 403, "only candidates can submit work");
    sqlite3_stmt *st = q(c->db,
        "SELECT s.submitted_at IS NOT NULL, s.started_at + p.curveball_after_min * 60, p.deadline "
        "FROM submissions s JOIN sprints p ON p.id = s.sprint_id WHERE s.id = ? AND s.candidate_id = ?",
        "LL", id, c->uid);
    if (!st) return db_fail(c);
    if (sqlite3_step(st) != SQLITE_ROW) { sqlite3_finalize(st); return fail(c, 404, "submission not found"); }
    int submitted = sqlite3_column_int(st, 0);
    sqlite3_int64 cb_at = sqlite3_column_int64(st, 1);
    int late = strcmp((const char *)sqlite3_column_text(st, 2), c->today) < 0;
    sqlite3_finalize(st);
    if (submitted) return fail(c, 409, "you already submitted this Sprint");
    if (late) return fail(c, 409, "the deadline for this Sprint has passed");
    if (c->now < cb_at) return fail(c, 409, "your Curveball has not arrived yet; you must address it before submitting");

    char err[ERRLEN];
    const char *work = field(c, "work", 20, 20000, 1, err);
    if (!work) return fail(c, 400, err);
    const char *link = field(c, "link", 0, 500, 0, err);
    if (!link) return fail(c, 400, err);
    if (*link && ((strncmp(link, "https://", 8) != 0 && strncmp(link, "http://", 7) != 0) || strchr(link, ' ')))
        return fail(c, 400, "link must be an http(s) URL");
    const char *cards_raw = field(c, "cards", 0, 400, 0, err);
    if (!cards_raw) return fail(c, 400, err);

    /* Validate attached Proof Cards: each must belong to this candidate. */
    char cards[MAX_ATTACHED_CARDS * (CARD_CODE_LEN + 1) + 1] = "";
    int ncards = 0;
    const char *p = cards_raw;
    while (*p) {
        const char *comma = strchr(p, ',');
        size_t l = comma ? (size_t)(comma - p) : strlen(p);
        char code[CARD_CODE_LEN + 1];
        while (l && *p == ' ') { p++; l--; }
        while (l && p[l-1] == ' ') l--;
        if (l) {
            if (l != CARD_CODE_LEN) return fail(c, 400, "invalid Proof Card code");
            memcpy(code, p, l);
            code[l] = '\0';
            if (!valid_card_code(code)) return fail(c, 400, "invalid Proof Card code");
            if (!strstr(cards, code)) {
                if (ncards == MAX_ATTACHED_CARDS) return fail(c, 400, "attach at most 10 Proof Cards");
                sqlite3_stmt *cs = q(c->db, "SELECT 1 FROM proof_cards WHERE code = ? AND candidate_id = ?", "tL", code, c->uid);
                if (!cs) return db_fail(c);
                int mine = sqlite3_step(cs) == SQLITE_ROW;
                sqlite3_finalize(cs);
                if (!mine) return fail(c, 400, "you can only attach your own Proof Cards");
                if (ncards) strcat(cards, ",");
                strcat(cards, code);
                ncards++;
            }
        }
        if (!comma) break;
        p = comma + 1;
    }

    if (x(c->db, "UPDATE submissions SET submitted_at = ?, work = ?, link = ?, cards = ? "
                 "WHERE id = ? AND candidate_id = ? AND submitted_at IS NULL",
          "LtttLL", c->now, work, link, cards, id, c->uid) != SQLITE_DONE)
        return db_fail(c);
    if (sqlite3_changes(c->db) == 0) return fail(c, 409, "you already submitted this Sprint");
    return ok(c);
}

/* Loads the employer + candidate of a submission. Returns 1 if found. */
static int submission_owners(ctx_t *c, sqlite3_int64 id, sqlite3_int64 *employer, sqlite3_int64 *candidate,
                             int *submitted, int *reviewed, int *paid, char reveal[16]) {
    sqlite3_stmt *st = q(c->db,
        "SELECT p.employer_id, s.candidate_id, s.submitted_at IS NOT NULL, s.reviewed_at IS NOT NULL,"
        " s.paid_at IS NOT NULL, s.reveal FROM submissions s JOIN sprints p ON p.id = s.sprint_id WHERE s.id = ?",
        "L", id);
    if (!st) return -1;
    int found = sqlite3_step(st) == SQLITE_ROW;
    if (found) {
        *employer = sqlite3_column_int64(st, 0);
        *candidate = sqlite3_column_int64(st, 1);
        *submitted = sqlite3_column_int(st, 2);
        *reviewed = sqlite3_column_int(st, 3);
        *paid = sqlite3_column_int(st, 4);
        snprintf(reveal, 16, "%s", (const char *)sqlite3_column_text(st, 5));
    }
    sqlite3_finalize(st);
    return found;
}

static int h_sprint_submissions(ctx_t *c, sqlite3_int64 id) {
    if (!IS_EMPLOYER(c)) return fail(c, 403, "only employers can review Sprints");
    sqlite3_stmt *st = q(c->db, "SELECT 1 FROM sprints WHERE id = ? AND employer_id = ?", "LL", id, c->uid);
    if (!st) return db_fail(c);
    int mine = sqlite3_step(st) == SQLITE_ROW;
    sqlite3_finalize(st);
    if (!mine) return fail(c, 404, "sprint not found");
    /* Blind review: only the per-submission anonymous label is exposed until Mutual Reveal. */
    st = q(c->db,
        "SELECT s.id AS submission_id, s.anon_label AS candidate, s.started_at, s.submitted_at, s.work, s.link,"
        "  s.cards, s.score, s.feedback, s.reviewed_at, s.paid_at, s.reveal,"
        "  CASE WHEN s.reveal = 'accepted' THEN u.display_name END AS candidate_name,"
        "  CASE WHEN s.reveal = 'accepted' THEN u.email END AS candidate_email,"
        "  (SELECT pc.code FROM proof_cards pc WHERE pc.submission_id = s.id) AS card_code "
        "FROM submissions s JOIN users u ON u.id = s.candidate_id "
        "WHERE s.sprint_id = ? AND s.submitted_at IS NOT NULL ORDER BY s.submitted_at, s.id",
        "L", id);
    if (!st) return db_fail(c);
    buf_t b = {0};
    buf_puts(&b, "{\"submissions\":");
    if (json_rows(&b, st) != 0) { free(b.data); return db_fail(c); }
    buf_puts(&b, "}");
    return reply(c, 200, &b);
}

#define CARD_SELECT \
    "SELECT pc.code, pc.is_public, pc.issued_at, p.title AS sprint_title, p.role_title, p.skills," \
    "  e.company, s.score, s.feedback, s.submitted_at, s.started_at " \
    "FROM proof_cards pc JOIN submissions s ON s.id = pc.submission_id " \
    "JOIN sprints p ON p.id = s.sprint_id JOIN users e ON e.id = p.employer_id "

/* Proof Cards a candidate attached to a submission, for the reviewing employer. */
static int h_attached_cards(ctx_t *c, sqlite3_int64 id) {
    sqlite3_int64 emp, cand;
    int submitted, reviewed, paid;
    char reveal[16];
    int r = submission_owners(c, id, &emp, &cand, &submitted, &reviewed, &paid, reveal);
    if (r < 0) return db_fail(c);
    if (!r || emp != c->uid || !submitted) return fail(c, 404, "submission not found");
    sqlite3_stmt *st = q(c->db,
        CARD_SELECT "JOIN submissions att ON att.id = ?1 "
        "WHERE pc.candidate_id = att.candidate_id AND instr(',' || att.cards || ',', ',' || pc.code || ',') > 0 "
        "ORDER BY pc.issued_at DESC", "L", id);
    if (!st) return db_fail(c);
    buf_t b = {0};
    buf_puts(&b, "{\"cards\":");
    if (json_rows(&b, st) != 0) { free(b.data); return db_fail(c); }
    buf_puts(&b, "}");
    return reply(c, 200, &b);
}

static int h_review(ctx_t *c, sqlite3_int64 id) {
    sqlite3_int64 emp, cand;
    int submitted, reviewed, paid;
    char reveal[16], err[ERRLEN];
    int r = submission_owners(c, id, &emp, &cand, &submitted, &reviewed, &paid, reveal);
    if (r < 0) return db_fail(c);
    if (!r || emp != c->uid || !submitted) return fail(c, 404, "submission not found");
    if (reviewed) return fail(c, 409, "this submission was already reviewed");
    long score;
    if (field_int(c, "score", 1, 5, &score, err)) return fail(c, 400, err);
    const char *feedback = field(c, "feedback", 20, 4000, 1, err);
    if (!feedback) return fail(c, 400, err);

    if (x(c->db, "BEGIN IMMEDIATE", "") != SQLITE_DONE) return db_fail(c);
    if (x(c->db, "UPDATE submissions SET score = ?, feedback = ?, reviewed_at = ? WHERE id = ? AND reviewed_at IS NULL",
          "LtLL", (sqlite3_int64)score, feedback, c->now, id) != SQLITE_DONE) {
        x(c->db, "ROLLBACK", "");
        return db_fail(c);
    }
    if (sqlite3_changes(c->db) == 0) {
        x(c->db, "ROLLBACK", "");
        return fail(c, 409, "this submission was already reviewed");
    }
    char code[CARD_CODE_LEN + 1];
    int rc = SQLITE_ERROR;
    for (int attempt = 0; attempt < 5; attempt++) {
        if (random_code(code, CARD_CODE_LEN) != 0) break;
        rc = x(c->db, "INSERT INTO proof_cards(code, submission_id, candidate_id, issued_at) VALUES (?, ?, ?, ?)",
               "tLLL", code, id, cand, c->now);
        if (rc != SQLITE_CONSTRAINT) break;
    }
    if (rc != SQLITE_DONE || x(c->db, "COMMIT", "") != SQLITE_DONE) {
        x(c->db, "ROLLBACK", "");
        return db_fail(c);
    }
    buf_t b = {0};
    buf_puts(&b, "{\"card_code\":");
    buf_json_str(&b, code);
    buf_puts(&b, "}");
    return reply(c, 200, &b);
}

static int h_paid(ctx_t *c, sqlite3_int64 id) {
    sqlite3_int64 emp, cand;
    int submitted, reviewed, paid;
    char reveal[16];
    int r = submission_owners(c, id, &emp, &cand, &submitted, &reviewed, &paid, reveal);
    if (r < 0) return db_fail(c);
    if (!r || emp != c->uid || !submitted) return fail(c, 404, "submission not found");
    if (x(c->db, "UPDATE submissions SET paid_at = ? WHERE id = ? AND paid_at IS NULL", "LL", c->now, id) != SQLITE_DONE)
        return db_fail(c);
    if (sqlite3_changes(c->db) == 0) return fail(c, 409, "stipend was already marked as paid");
    return ok(c);
}

static int h_reveal_request(ctx_t *c, sqlite3_int64 id) {
    sqlite3_int64 emp, cand;
    int submitted, reviewed, paid;
    char reveal[16];
    int r = submission_owners(c, id, &emp, &cand, &submitted, &reviewed, &paid, reveal);
    if (r < 0) return db_fail(c);
    if (!r || emp != c->uid || !submitted) return fail(c, 404, "submission not found");
    if (strcmp(reveal, "none") != 0) {
        if (!strcmp(reveal, "declined")) return fail(c, 409, "the candidate declined to reveal their identity");
        return fail(c, 409, !strcmp(reveal, "accepted") ? "identities are already revealed" : "reveal already requested");
    }
    if (x(c->db, "UPDATE submissions SET reveal = 'requested' WHERE id = ? AND reveal = 'none'", "L", id) != SQLITE_DONE)
        return db_fail(c);
    if (sqlite3_changes(c->db) == 0) return fail(c, 409, "reveal already requested");
    return ok(c);
}

static int h_reveal_respond(ctx_t *c, sqlite3_int64 id) {
    sqlite3_int64 emp, cand;
    int submitted, reviewed, paid;
    char reveal[16];
    int r = submission_owners(c, id, &emp, &cand, &submitted, &reviewed, &paid, reveal);
    if (r < 0) return db_fail(c);
    if (!r || cand != c->uid) return fail(c, 404, "submission not found");
    if (strcmp(reveal, "requested") != 0) return fail(c, 409, "there is no pending reveal request");
    const char *accept = form_get(&c->form, "accept");
    if (!accept || (strcmp(accept, "1") != 0 && strcmp(accept, "0") != 0)) return fail(c, 400, "accept must be 1 or 0");
    const char *next = accept[0] == '1' ? "accepted" : "declined";
    if (x(c->db, "UPDATE submissions SET reveal = ? WHERE id = ? AND reveal = 'requested'", "tL", next, id) != SQLITE_DONE)
        return db_fail(c);
    if (sqlite3_changes(c->db) == 0) return fail(c, 409, "there is no pending reveal request");
    return ok(c);
}

static int h_messages(ctx_t *c, sqlite3_int64 id, int is_post) {
    sqlite3_int64 emp, cand;
    int submitted, reviewed, paid;
    char reveal[16], err[ERRLEN];
    int r = submission_owners(c, id, &emp, &cand, &submitted, &reviewed, &paid, reveal);
    if (r < 0) return db_fail(c);
    if (!r || (c->uid != emp && c->uid != cand)) return fail(c, 404, "submission not found");
    if (strcmp(reveal, "accepted") != 0) return fail(c, 403, "messaging unlocks after Mutual Reveal");
    if (is_post) {
        const char *body = field(c, "body", 1, 4000, 1, err);
        if (!body) return fail(c, 400, err);
        if (x(c->db, "INSERT INTO messages(submission_id, sender_id, body, created_at) VALUES (?, ?, ?, ?)",
              "LLtL", id, c->uid, body, c->now) != SQLITE_DONE)
            return db_fail(c);
    }
    sqlite3_stmt *st = q(c->db,
        "SELECT m.id, m.body, m.created_at, (m.sender_id = ?2) AS mine, u.display_name AS sender "
        "FROM messages m JOIN users u ON u.id = m.sender_id WHERE m.submission_id = ?1 ORDER BY m.id LIMIT 1000",
        "LL", id, c->uid);
    if (!st) return db_fail(c);
    buf_t b = {0};
    buf_puts(&b, "{\"messages\":");
    if (json_rows(&b, st) != 0) { free(b.data); return db_fail(c); }
    buf_puts(&b, "}");
    return reply(c, is_post ? 201 : 200, &b);
}

static int h_vault(ctx_t *c) {
    if (!IS_CANDIDATE(c)) return fail(c, 403, "only candidates have an Evidence Vault");
    sqlite3_stmt *st = q(c->db, CARD_SELECT "WHERE pc.candidate_id = ? ORDER BY pc.issued_at DESC, pc.id DESC", "L", c->uid);
    if (!st) return db_fail(c);
    buf_t b = {0};
    buf_puts(&b, "{\"cards\":");
    if (json_rows(&b, st) != 0) { free(b.data); return db_fail(c); }
    buf_puts(&b, "}");
    return reply(c, 200, &b);
}

static int h_card_visibility(ctx_t *c, const char *code) {
    const char *v = form_get(&c->form, "public");
    if (!v || (strcmp(v, "1") != 0 && strcmp(v, "0") != 0)) return fail(c, 400, "public must be 1 or 0");
    if (x(c->db, "UPDATE proof_cards SET is_public = ? WHERE code = ? AND candidate_id = ?",
          "itL", v[0] == '1', code, c->uid) != SQLITE_DONE)
        return db_fail(c);
    if (sqlite3_changes(c->db) == 0) return fail(c, 404, "Proof Card not found");
    return ok(c);
}

static int h_verify(ctx_t *c, const char *code) {
    sqlite3_stmt *st = q(c->db,
        "SELECT pc.code, pc.issued_at, p.title AS sprint_title, p.role_title, p.skills, e.company,"
        "  s.score, s.feedback, s.submitted_at, u.display_name AS candidate_name "
        "FROM proof_cards pc JOIN submissions s ON s.id = pc.submission_id "
        "JOIN sprints p ON p.id = s.sprint_id JOIN users e ON e.id = p.employer_id "
        "JOIN users u ON u.id = pc.candidate_id WHERE pc.code = ? AND pc.is_public = 1", "t", code);
    if (!st) return db_fail(c);
    int rc = sqlite3_step(st);
    if (rc != SQLITE_ROW) {
        sqlite3_finalize(st);
        return rc == SQLITE_DONE ? fail(c, 404, "no public Proof Card with that code") : db_fail(c);
    }
    buf_t b = {0};
    buf_puts(&b, "{\"card\":");
    json_row(&b, st);
    buf_puts(&b, "}");
    sqlite3_finalize(st);
    return reply(c, 200, &b);
}

/* ------------------------------------------------------------ static files */

static int serve_static(ctx_t *c) {
    static const struct { const char *url, *file, *ctype; } files[] = {
        {"/",            "index.html",  "text/html; charset=utf-8"},
        {"/index.html",  "index.html",  "text/html; charset=utf-8"},
        {"/app.js",      "app.js",      "text/javascript; charset=utf-8"},
        {"/style.css",   "style.css",   "text/css; charset=utf-8"},
        {"/favicon.svg", "favicon.svg", "image/svg+xml"},
    };
    for (size_t i = 0; i < sizeof files / sizeof files[0]; i++) {
        if (strcmp(c->path, files[i].url) != 0) continue;
        if (strcmp(c->method, "GET") != 0) return fail(c, 405, "method not allowed");
        char path[4096];
        if ((size_t)snprintf(path, sizeof path, "%s/%s", g_web_dir, files[i].file) >= sizeof path)
            return fail(c, 500, "web path too long");
        FILE *f = fopen(path, "rb");
        if (!f) return fail(c, 404, "not found");
        buf_t b = {0};
        char chunk[8192];
        size_t n;
        while ((n = fread(chunk, 1, sizeof chunk, f)) > 0) {
            buf_append(&b, chunk, n);
            if (b.len > MAX_STATIC_BYTES) break;
        }
        int bad = ferror(f) || b.len > MAX_STATIC_BYTES;
        fclose(f);
        if (bad) { free(b.data); return fail(c, 500, "could not read file"); }
        send_response(c, 200, files[i].ctype, b.data ? b.data : "", b.len, 1);
        free(b.data);
        return 200;
    }
    return fail(c, 404, "not found");
}

/* "/api/sprints/" + digits + suffix */
static int match_id(const char *path, const char *prefix, const char *suffix, sqlite3_int64 *id) {
    size_t pl = strlen(prefix);
    if (strncmp(path, prefix, pl) != 0) return 0;
    const char *p = path + pl;
    sqlite3_int64 v = 0;
    int digits = 0;
    while (isdigit((unsigned char)*p)) {
        if (++digits > 15) return 0;
        v = v * 10 + (*p - '0');
        p++;
    }
    if (!digits || strcmp(p, suffix) != 0) return 0;
    *id = v;
    return 1;
}

static int match_code(const char *path, const char *prefix, const char *suffix, char out[CARD_CODE_LEN + 1]) {
    size_t pl = strlen(prefix);
    if (strncmp(path, prefix, pl) != 0) return 0;
    const char *p = path + pl;
    if (strlen(p) != CARD_CODE_LEN + strlen(suffix) || strcmp(p + CARD_CODE_LEN, suffix) != 0) return 0;
    memcpy(out, p, CARD_CODE_LEN);
    out[CARD_CODE_LEN] = '\0';
    return valid_card_code(out);
}

static int route(ctx_t *c) {
    const char *p = c->path;
    if (strcmp(p, "/health") == 0) {
        if (strcmp(c->method, "GET") != 0) return fail(c, 405, "method not allowed");
        buf_t b = {0};
        buf_puts(&b, "{\"status\":\"ok\",\"sqlite\":");
        buf_json_str(&b, sqlite3_libversion());
        buf_puts(&b, "}");
        return reply(c, 200, &b);
    }
    if (strncmp(p, "/api/", 5) != 0) return serve_static(c);

    int is_get = strcmp(c->method, "GET") == 0, is_post = strcmp(c->method, "POST") == 0;
    if (!is_get && !is_post) return fail(c, 405, "method not allowed");
    if (is_post) {
        if (!csrf_ok(c)) return fail(c, 403, "cross-site request rejected");
        if (memchr(c->body, '\0', c->body_len)) return fail(c, 400, "body contains NUL bytes");
        if (form_parse(c->body, c->body_len, &c->form) != 0) return fail(c, 400, "malformed form body");
    }
    load_session(c);

    sqlite3_int64 id;
    char code[CARD_CODE_LEN + 1];

    /* public */
    if (is_post && !strcmp(p, "/api/register")) return h_register(c);
    if (is_post && !strcmp(p, "/api/login"))    return h_login(c);
    if (is_post && !strcmp(p, "/api/logout"))   return h_logout(c);
    if (is_get && strncmp(p, "/api/verify/", 12) == 0)
        return match_code(p, "/api/verify/", "", code) ? h_verify(c, code) : fail(c, 404, "no public Proof Card with that code");

    if (!c->uid) return fail(c, 401, "please log in");

    if (is_get) {
        if (!strcmp(p, "/api/me"))                                  return reply_me(c, 200);
        if (!strcmp(p, "/api/sprints"))                             return h_sprints_list(c);
        if (match_id(p, "/api/sprints/", "", &id))                  return h_sprint_get(c, id);
        if (match_id(p, "/api/sprints/", "/submissions", &id))      return h_sprint_submissions(c, id);
        if (!strcmp(p, "/api/my/submissions"))                      return h_my_submissions(c);
        if (match_id(p, "/api/submissions/", "/messages", &id))     return h_messages(c, id, 0);
        if (match_id(p, "/api/submissions/", "/cards", &id))        return h_attached_cards(c, id);
        if (!strcmp(p, "/api/vault"))                               return h_vault(c);
    } else {
        if (!strcmp(p, "/api/profile"))                             return h_profile(c);
        if (!strcmp(p, "/api/sprints"))                             return h_sprint_create(c);
        if (match_id(p, "/api/sprints/", "/close", &id))            return h_sprint_close(c, id);
        if (match_id(p, "/api/sprints/", "/start", &id))            return h_sprint_start(c, id);
        if (match_id(p, "/api/submissions/", "/submit", &id))       return h_submit(c, id);
        if (match_id(p, "/api/submissions/", "/review", &id))       return h_review(c, id);
        if (match_id(p, "/api/submissions/", "/paid", &id))         return h_paid(c, id);
        if (match_id(p, "/api/submissions/", "/reveal", &id))       return h_reveal_request(c, id);
        if (match_id(p, "/api/submissions/", "/reveal-response", &id)) return h_reveal_respond(c, id);
        if (match_id(p, "/api/submissions/", "/messages", &id))     return h_messages(c, id, 1);
        if (match_code(p, "/api/cards/", "/visibility", code))      return h_card_visibility(c, code);
    }
    return fail(c, 404, "not found");
}

/* ------------------------------------------------------------------ server */

typedef struct { int fd; char ip[INET_ADDRSTRLEN]; } conn_t;

static void handle_client(int fd, const char *peer) {
    struct timeval tv = { IO_TIMEOUT_SEC, 0 };
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv);
#ifdef SO_NOSIGPIPE
    int one = 1;
    setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, sizeof one);
#endif
    ctx_t c;
    memset(&c, 0, sizeof c);
    c.fd = fd;
    c.now = (sqlite3_int64)time(NULL);
    utc_date((time_t)c.now, c.today);

    int status = read_request(&c);
    if (status > 0) {
        fail(&c, status, status == 413 ? "request too large" : "malformed request");
        logmsg("%s - rejected (%d)", peer, status);
        /* The client may still be sending. Closing with unread data makes the
         * kernel send RST, which can destroy our error response before the
         * client reads it, so half-close and drain briefly first. */
        shutdown(fd, SHUT_WR);
        struct timeval drain_tv = { 1, 0 };
        setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &drain_tv, sizeof drain_tv);
        char sink[8192];
        size_t drained = 0;
        time_t drain_start = time(NULL);
        while (drained < MAX_BODY_BYTES * 4 && time(NULL) - drain_start < 2) {
            ssize_t r = recv(fd, sink, sizeof sink, 0);
            if (r < 0 && errno == EINTR) continue;
            if (r <= 0) break;
            drained += (size_t)r;
        }
    } else if (status == 0) {
        c.db = db_connect();
        status = c.db ? route(&c) : fail(&c, 503, "database unavailable");
        logmsg("%s %s %s -> %d", peer, c.method, c.path, status);
    }
    form_free(&c.form);
    if (c.db) sqlite3_close(c.db);
    free(c.raw);
    close(fd);
}

static void *client_thread(void *arg) {
    conn_t *cn = arg;
    handle_client(cn->fd, cn->ip);
    free(cn);
    atomic_fetch_sub(&g_active, 1);
    return NULL;
}

static void usage(const char *argv0) {
    fprintf(stderr,
            "usage: %s [--db PATH] [--port N] [--bind ADDR] [--web DIR] [--secure-cookies]\n"
            "  --db PATH          SQLite file (default carryover.db)\n"
            "  --port N           TCP port (default 8787)\n"
            "  --bind ADDR        IPv4 listen address (default 127.0.0.1 = this machine only)\n"
            "  --web DIR          directory with index.html, app.js, style.css (default web)\n"
            "  --secure-cookies   mark the session cookie Secure (use behind HTTPS)\n",
            argv0);
}

int main(int argc, char **argv) {
    const char *bind_addr = "127.0.0.1";
    int port = 8787;

    for (int i = 1; i < argc; i++) {
        const char *a = argv[i];
        int has = i + 1 < argc;
        if (!strcmp(a, "--db") && has) g_db_path = argv[++i];
        else if (!strcmp(a, "--bind") && has) bind_addr = argv[++i];
        else if (!strcmp(a, "--web") && has) g_web_dir = argv[++i];
        else if (!strcmp(a, "--secure-cookies")) g_secure_cookies = 1;
        else if (!strcmp(a, "--port") && has) {
            const char *v = argv[++i];
            char *end;
            errno = 0;
            long pv = strtol(v, &end, 10);
            if (errno || !*v || *end || pv <= 0 || pv > 65535) { fprintf(stderr, "invalid --port\n"); return 2; }
            port = (int)pv;
        } else if (!strcmp(a, "--help") || !strcmp(a, "-h")) { usage(argv[0]); return 0; }
        else { usage(argv[0]); return 2; }
    }

    if (sqlite3_libversion_number() < 3024000) {
        fprintf(stderr, "SQLite %s is too old (need >= 3.24)\n", sqlite3_libversion());
        return 1;
    }
    if (!sqlite3_threadsafe()) {
        fprintf(stderr, "this SQLite build is not thread-safe\n");
        return 1;
    }
    if (db_init() != 0) return 1;

    struct sigaction sa;
    memset(&sa, 0, sizeof sa);
    sa.sa_handler = on_signal;
    sigaction(SIGTERM, &sa, NULL);
    sigaction(SIGINT, &sa, NULL);
    signal(SIGPIPE, SIG_IGN);

    int srv = socket(AF_INET, SOCK_STREAM, 0);
    if (srv < 0) { logmsg("socket: %s", strerror(errno)); return 1; }
    int one = 1;
    setsockopt(srv, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one);
    struct sockaddr_in addr;
    memset(&addr, 0, sizeof addr);
    addr.sin_family = AF_INET;
    addr.sin_port = htons((uint16_t)port);
    if (inet_pton(AF_INET, bind_addr, &addr.sin_addr) != 1) { logmsg("invalid --bind address"); close(srv); return 1; }
    if (bind(srv, (struct sockaddr *)&addr, sizeof addr) != 0 || listen(srv, 128) != 0) {
        logmsg("cannot listen on %s:%d: %s", bind_addr, port, strerror(errno));
        close(srv);
        return 1;
    }
    logmsg("Carryover on http://%s:%d (SQLite %s, db %s, web %s)", bind_addr, port, sqlite3_libversion(),
           g_db_path, g_web_dir);

    pthread_attr_t attr;
    pthread_attr_init(&attr);
    pthread_attr_setdetachstate(&attr, PTHREAD_CREATE_DETACHED);

    while (!g_stop) {
        struct pollfd pfd = { srv, POLLIN, 0 };
        int pr = poll(&pfd, 1, 500);
        if (pr <= 0) continue;
        struct sockaddr_in peer;
        socklen_t plen = sizeof peer;
        int fd = accept(srv, (struct sockaddr *)&peer, &plen);
        if (fd < 0) {
            if (errno != EINTR && errno != EAGAIN) logmsg("accept: %s", strerror(errno));
            continue;
        }
        if (atomic_load(&g_active) >= MAX_CLIENTS) {
            static const char busy[] = "HTTP/1.1 503 Service Unavailable\r\nContent-Type: application/json\r\n"
                                       "Content-Length: 27\r\nConnection: close\r\n\r\n{\"error\":\"server is busy\"}\n";
            struct timeval tv = { 1, 0 };
            setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv);
            send_all(fd, busy, sizeof busy - 1);
            close(fd);
            continue;
        }
        conn_t *cn = malloc(sizeof *cn);
        if (!cn) { close(fd); continue; }
        cn->fd = fd;
        if (!inet_ntop(AF_INET, &peer.sin_addr, cn->ip, sizeof cn->ip)) strcpy(cn->ip, "?");
        atomic_fetch_add(&g_active, 1);
        pthread_t th;
        if (pthread_create(&th, &attr, client_thread, cn) != 0) {
            atomic_fetch_sub(&g_active, 1);
            close(fd);
            free(cn);
        }
    }

    logmsg("shutting down");
    close(srv);
    for (int i = 0; i < 100 && atomic_load(&g_active) > 0; i++) usleep(100000);
    pthread_attr_destroy(&attr);
    return 0;
}
