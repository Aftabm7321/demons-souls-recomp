// DES_SCREEN state (des_screen.c): run by ctest with the environment of each case, argv[1] = the case.
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
#include "des_screen.h"

int main(int argc, char** argv)
{
    const char* c = argc > 1 ? argv[1] : "off";
    int aw = 0, ah = 0;
    if (!strcmp(c, "off")) {                          // no DES_SCREEN: everything off, nothing hooked needed
        assert(g_des_screen_aspect == 0.0f && !g_des_screen_horplus);
        assert(des_screen_picture(&aw, &ah) == 0);
        des_screen_set_window(1024, 768);             // ignored
        assert(g_des_screen_aspect == 0.0f);
    } else if (!strcmp(c, "unhooked")) {              // DES_SCREEN=4:3 but the lifted code has no hunks: no picture change
        assert(fabsf(g_des_screen_aspect - 4.0f / 3.0f) < 1e-6f && !g_des_screen_hooked);
        assert(des_screen_picture(&aw, &ah) == 0);
    } else if (!strcmp(c, "fixed")) {                 // DES_SCREEN=4:3 DES_SCREEN_FOV=horplus DES_SCREEN_FORCE=1
        assert(fabsf(g_des_screen_aspect - 4.0f / 3.0f) < 1e-6f && g_des_screen_horplus && g_des_screen_hooked);
        assert(des_screen_picture(&aw, &ah) == 1 && aw == 4 && ah == 3);
        des_screen_set_window(1920, 1080);            // a fixed shape does not follow the window
        assert(fabsf(g_des_screen_aspect - 4.0f / 3.0f) < 1e-6f);
        assert(des_screen_picture(&aw, &ah) == 1 && aw == 4 && ah == 3);
    } else if (!strcmp(c, "window")) {                // DES_SCREEN=window DES_SCREEN_FORCE=1
        assert(g_des_screen_aspect == 0.0f);          // until the first window report: the game's own 16:9
        assert(des_screen_picture(&aw, &ah) == 2 && aw == 16 && ah == 9);
        des_screen_set_window(1024, 768);
        assert(fabsf(g_des_screen_aspect - 4.0f / 3.0f) < 1e-6f);
        assert(des_screen_picture(&aw, &ah) == 2 && aw == 1024 && ah == 768);
        des_screen_set_window(2560, 1080);
        assert(fabsf(g_des_screen_aspect - 2560.0f / 1080.0f) < 1e-6f);
        des_screen_set_window(0, 5);                  // garbage is ignored
        assert(fabsf(g_des_screen_aspect - 2560.0f / 1080.0f) < 1e-6f);
    } else { fprintf(stderr, "unknown case %s\n", c); return 2; }
    puts("des_screen: ok");
    return 0;
}
