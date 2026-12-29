// transcribe.c: CLI around libtinyasr's file API + tinylid.
// Modes:
//   transcribe <model.tzf> <silero_vad.onnx> <lang> <threads> <audio.f32>
//   langs      <model.tzf> <silero_vad.onnx>
//   lid        <tinylid.bin> <silero_vad.onnx> <candidates> <threads> <audio.f32>
// audio.f32 is raw 16 kHz mono float32 (ffmpeg -ar 16000 -ac 1 -f f32le).
// transcribe prints one JSON array of word objects per line to stdout.
// lid prints "lang probability" to stdout.
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "tinyasr.h"
#include "tinylid.h"

static double now(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec / 1e9;
}

static void *slurp(const char *path, size_t *len) {
    FILE *f = fopen(path, "rb");
    if (!f) { perror(path); exit(1); }
    fseek(f, 0, SEEK_END);
    *len = ftell(f);
    rewind(f);
    void *buf = malloc(*len);
    if (fread(buf, 1, *len, f) != *len) { perror(path); exit(1); }
    fclose(f);
    return buf;
}

int main(int argc, char **argv) {
    if (argc < 2) {
        fprintf(stderr, "usage: %s transcribe|langs|lid ...\n", argv[0]);
        return 2;
    }
    if (!strcmp(argv[1], "langs")) {
        if (argc != 4) { fprintf(stderr, "usage: %s langs model.tzf vad.onnx\n", argv[0]); return 2; }
        char err[512];
        tinyasr_models *m = tinyasr_load_file(argv[2], argv[3], err, sizeof err);
        if (!m) { fprintf(stderr, "load: %s\n", err); return 1; }
        for (uint32_t i = 0; i < tinyasr_lang_count(m); i++) {
            printf("%s%s", i ? "," : "", tinyasr_lang(m, i));
        }
        printf("\n");
        tinyasr_free(m);
        return 0;
    }
    if (!strcmp(argv[1], "lid")) {
        if (argc != 7) { fprintf(stderr, "usage: %s lid tinylid.bin vad.onnx candidates threads audio.f32\n", argv[0]); return 2; }
        size_t len;
        uint8_t *lid_bytes = slurp(argv[2], &len);
        TinylidModel *lid = tinylid_load(lid_bytes, len);
        if (!lid) { fprintf(stderr, "tinylid_load failed\n"); return 1; }
        size_t vad_len;
        uint8_t *vad_bytes = slurp(argv[3], &vad_len);
        tinylid_set_vad(lid, vad_bytes, vad_len);
        tinylid_set_threads(lid, (uint32_t)atoi(argv[5]));
        float *pcm = slurp(argv[6], &len);
        char lang[32] = "";
        float p = 0;
        int32_t rc = tinylid_detect(lid, pcm, len / sizeof(float), argv[4], lang, sizeof lang, &p);
        if (rc != 1) { fprintf(stderr, "tinylid_detect rc=%d lang='%s'\n", rc, lang); return 1; }
        printf("%s %.3f\n", lang, p);
        tinylid_free(lid);
        return 0;
    }
    if (!strcmp(argv[1], "transcribe")) {
        if (argc != 7) { fprintf(stderr, "usage: %s transcribe model.tzf vad.onnx lang threads audio.f32\n", argv[0]); return 2; }
        char err[512];
        double t0 = now();
        tinyasr_models *m = tinyasr_load_file(argv[2], argv[3], err, sizeof err);
        if (!m) { fprintf(stderr, "load: %s\n", err); return 1; }
        tinyasr_set_threads(m, (uint32_t)atoi(argv[5]));
        double t_load = now() - t0;
        size_t bytes;
        float *pcm = slurp(argv[6], &bytes);
        size_t n = bytes / sizeof(float);
        double secs = n / 16000.0;
        tinyasr_file *f = tinyasr_file_new(m, argv[4], 0, err, sizeof err);
        if (!f) { fprintf(stderr, "file_new: %s\n", err); return 1; }
        double t1 = now();
        const size_t chunk = 16000;
        const char *js;
        for (size_t off = 0; off < n; off += chunk) {
            tinyasr_file_push(f, pcm + off, off + chunk > n ? n - off : chunk);
            while ((js = tinyasr_file_next(f)) != NULL) printf("%s\n", js);
        }
        tinyasr_file_finish(f);
        while ((js = tinyasr_file_next(f)) != NULL) printf("%s\n", js);
        double t_dec = now() - t1;
        fprintf(stderr, "lib v%u | lang %s | threads %s | load %.2fs | audio %.1fs | decode %.2fs | RTF %.4f | %.0fx realtime\n",
                tinyasr_version(), argv[4], argv[5], t_load, secs, t_dec, t_dec / secs, secs / t_dec);
        tinyasr_file_free(f);
        tinyasr_free(m);
        free(pcm);
        return 0;
    }
    fprintf(stderr, "unknown mode: %s\n", argv[1]);
    return 2;
}