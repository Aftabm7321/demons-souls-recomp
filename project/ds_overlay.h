/* The renderer has one image overlay (ps3_overlay_image). Two things draw into it: the boss rush timer and the
 * trophy popup (ds_trophies.cpp). They go through ds_overlay_image(owner, ...), which shows the popup while it is up
 * and gives the timer its picture back after (NOTES fix 227). rgba NULL hides that owner's picture. */
#pragma once
enum { DS_OV_BOSSRUSH = 0, DS_OV_TROPHY = 1 };
#ifdef __cplusplus
extern "C" {
#endif
void ds_overlay_image(int owner, const void* rgba, int w, int h, float cx, float bottom, float height);
#ifdef __cplusplus
}
#endif
