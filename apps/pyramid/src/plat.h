// The outside world: a window on the Mac, the glass and the screen of the phone.
#pragma once
#include "game.h"
int plat_init(int *w, int *h, int *turn);       // the output's size and how it is turned; < 0: no screen
void plat_poll(Input *in);                      // sideways coordinates, 1334 x 750
void plat_show(const uint8_t *bgra, int stride);
int plat_done(void);                            // asked to end
int plat_paused(void);                          // the phone has other business (Home, sleep)
void plat_event(const char *line);              // tell the arcade
const char *plat_save(void);                    // where the record is kept
int plat_threads(void);
void plat_turned(int turns);                     // the player turned the picture round
float plat_target(void);                        // milliseconds a frame may take, 0: any
extern int plat_alone;                          // nobody is in charge: do not wait for word from the arcade, keep no record
void stand_before(int what);                     // main.c, for tests
