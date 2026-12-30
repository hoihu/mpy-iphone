// hear PAK SECONDS OUT [option=value...]: a drive without pictures or a speaker, its sound
// as 32 bit float samples (hear.sh makes a .wav of it). Options: at (station),
// bot (skill, %), hour (0..3), crash (at which second it runs into a wall), solo (sound.h), aid, wet, talk
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "sound.h"

static float opt(int c, char **v, const char *name, float def) {
    size_t n = strlen(name);
    for (int i = 4; i < c; i++) if (!strncmp(v[i], name, n) && v[i][n] == '=') return atof(v[i] + n + 1);
    return def;
}

int main(int argc, char **argv) {
    static World w;
    static Car c;
    if (argc < 4 || world_open(&w, argv[1])) return 1;
    FILE *f = fopen(argv[3], "wb");
    if (!f) { perror(argv[3]); return 1; }
    float seconds = atof(argv[2]), hour = opt(argc, argv, "hour", -1), wall = opt(argc, argv, "crash", -1), bot = opt(argc, argv, "bot", 90) / 100;
    sound_solo = opt(argc, argv, "solo", 0);
    c.seed = opt(argc, argv, "seed", 4711); c.aid = opt(argc, argv, "aid", 0.4f); c.heat = 0.5f; c.wet = opt(argc, argv, "wet", 0);
    car_place(&c, &w, opt(argc, argv, "at", 0));
    traffic_place(&c, &w);
    sound_init();
    Hear h = {.gain = 1, .mood = 0.6f};
    float y[SOUND_B], peak = 0, said = -9, dt = 1 / 38.f, frame = 0;
    double sum = 0, busy = 0;
    int scold = 0, crashes = 0;
    for (int b = 0; b < seconds * 100; b++) {
        float t = b * 0.01f;
        for (; frame <= t; frame += dt) {
            Input in = {0};
            memset(h.fx, 0, sizeof h.fx); h.line[0] = 0;
            int n = (int)(3 - frame), m = (int)(3 - frame + dt);
            if (frame > 0 && frame < 3 && n != m) h.fx[0] = FX_BIP;
            if (frame >= 3 && h.phase == AT_START) h.phase = DRIVING, h.fx[0] = FX_GO;
            if (h.phase == DRIVING) car_bot(&c, &w, bot, &in);
            if (seconds - frame < 2.6f && opt(argc, argv, "end", 0)) { if (h.phase != OVER) h.fx[0] = FX_LOST; h.phase = OVER; in = (Input){0, 0, 0.6f}; }
            if (wall > 0 && frame > wall && frame < wall + 1.6f && !scold) in = (Input){1, 1, 0};
            car_step(&c, &w, &in, dt);
            h.grade = hour < 0 ? clampf(frame / 40, 0, 3) : hour;
#define LINE(s, st) (snprintf(h.line, sizeof h.line, "%s", s), h.style = st, said = frame)
            if (c.crashed) LINE("AAAAAAAH!", SAY_SCREAM), scold = 1, crashes++;
            else if (scold && c.fly <= 0) LINE(crashes % 2 ? "WHO GAVE YOU A LICENSE?" : "MY HAIR! ARE YOU INSANE?!", SAY_ANGRY), scold = 0;
            else if (c.near && frame - said > 3) LINE("TOO CLOSE!", SAY_ANGRY);
            else if (c.kick && frame - said > 3) LINE("WHEEE! AGAIN! AGAIN!", SAY_HAPPY);
            if (opt(argc, argv, "talk", 0) > 0) {        // the two voices, one line after the other (with solo=32)
                static const char *const SAID[8] = {"AAAAAAAH!", "WHO GAVE YOU A LICENSE?", "OH, LOOK AT THAT VIEW!", "THAT'S IT. MOVE OVER!",
                    "WAAAAAH!", "AND I WAS THE BAD DRIVER?!", "NICE DAY TO BE ALIVE. STILL.", "BUT IT'S MY CAR!"};
                static const int HOW[8] = {SAY_SCREAM, SAY_ANGRY, SAY_HAPPY, SAY_ANGRY, SAY_SCREAM, SAY_ANGRY, SAY_HAPPY, SAY_CALM};
                int at = (int)(frame / 2.6f), new_ = at != (int)((frame - dt) / 2.6f) || frame == 0;
                h.line[0] = 0;
                if (new_ && at < 8) LINE(SAID[at], HOW[at] + (at > 3 ? SAY_HIM : 0));
            }
            if (c.gate >= 0 && c.g.s > 100) h.fx[1] = FX_GATE;
            sound_tell(&h, &c, &w);
        }
        clock_t t0 = clock();
        sound_make(y);
        busy += clock() - t0;
        for (int i = 0; i < SOUND_B; i++) { if (!(fabsf(y[i]) <= 1)) { printf("broken at %.2f s: %g\n", t, y[i]); return 1; } peak = fmaxf(peak, fabsf(y[i])); sum += y[i] * y[i]; }
        fwrite(y, sizeof y, 1, f);
    }
    printf("%.0f s, peak %.2f, loudness %.1f dB, %.1f %% of this computer's core, %d big crashes\n", seconds, peak, 10 * log10(sum / (seconds * SOUND_FS) + 1e-12), busy / CLOCKS_PER_SEC / seconds * 100, crashes);
    return fclose(f);
}
