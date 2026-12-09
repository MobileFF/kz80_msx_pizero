/*
 * core1: TMS9918A (stage 7: V9938) rendering + DVI output on the RP2350-PiZero mini-HDMI
 * (GPIO32-39, PIO + DMA via libdvi), plus the USB console in idle time.
 *
 * 640x480p60. libdvi repeats every TMDS line twice, so we produce 240
 * logical lines of 320 doubled pixels:
 *   - TMS9918A image 256x192 -> 512x384, centred (32 words border left and
 *     right, 24 logical lines top and bottom), border = backdrop colour.
 *   - Only 16 colours and every pixel is doubled horizontally, so each
 *     pixel is one pre-encoded, DC-balanced 2-symbol TMDS word per lane
 *     (PicoDVI's tmds_table): no per-pixel TMDS encoding at run time.
 *
 * SPDX-License-Identifier: MIT
 */
#include <string.h>
#include "pico/stdlib.h"
#include "pico/multicore.h"
#include "hardware/irq.h"
#include "hardware/pio.h"
#include "hardware/sync.h"

#include "dvi.h"
#include "dvi_serialiser.h"

#include "config.h"
#include "shared.h"
#include "msx2.h"
#if KZ80_V9938
#include "v9938.h"
#endif

#define LINE_WORDS      320             // 640 px / 2 symbols per word
#define LOGICAL_LINES   240
#define TMS_TOP         24
#define TMS_LEFT_WORDS  32

static struct dvi_inst dvi0;

static const struct dvi_serialiser_cfg pizero_dvi_cfg = {
    .pio = pio0,
    .sm_tmds = {0, 1, 2},
    .pins_tmds = {DVI_PIN_D0, DVI_PIN_D1, DVI_PIN_D2},
    .pins_clk = DVI_PIN_CLK,
    .invert_diffpairs = false,          // P on the lower GPIO of each pair
};

// 6-bit channel value -> pair of TMDS symbols with zero net DC balance
static const uint32_t tmds_pair_table[] = {
#include "tmds_table.h"
};

// TMS9918A palette (0xRRGGBB). Index 0 (transparent) shows as black.
static const uint32_t tms_rgb[16] = {
    0x000000, 0x000000, 0x21c842, 0x5edc78,
    0x5455ed, 0x7d76fc, 0xd4524d, 0x42ebf5,
    0xfc5554, 0xff7978, 0xd4c154, 0xe6ce80,
    0x21b03b, 0xc95bba, 0xcccccc, 0xffffff,
};

// lut[lane][colour]: lane 0 = blue, 1 = green, 2 = red
static uint32_t lut[3][16];

static uint8_t pix[256];

static void build_lut(void) {
    for (int c = 0; c < 16; ++c) {
        uint32_t rgb = tms_rgb[c];
        lut[0][c] = tmds_pair_table[(rgb >> 2) & 0x3f];          // B
        lut[1][c] = tmds_pair_table[(rgb >> 10) & 0x3f];         // G
        lut[2][c] = tmds_pair_table[(rgb >> 18) & 0x3f];         // R
    }
}

#if KZ80_V9938
// V9938 palette entry (3 bits per channel) -> TMDS words. 0-7 -> 0-63.
static void __not_in_flash_func(update_palette)(void) {
    uint32_t dirty = g_v9938.pal_dirty;
    if (!dirty)
        return;
    g_v9938.pal_dirty = 0;              // a write after this marks it again
    for (int c = 0; c < 16; ++c) {
        if (!(dirty & (1u << c)))
            continue;
        uint32_t p = g_v9938.palette[c];
        lut[0][c] = tmds_pair_table[(p & 7) * 9];                // B
        lut[1][c] = tmds_pair_table[((p >> 8) & 7) * 9];         // G
        lut[2][c] = tmds_pair_table[((p >> 4) & 7) * 9];         // R
    }
}
#endif

static inline void fill_words(uint32_t *buf, uint start, uint n, uint c) {
    for (int lane = 0; lane < 3; ++lane) {
        uint32_t w = lut[lane][c];
        uint32_t *p = buf + lane * LINE_WORDS + start;
        for (uint i = 0; i < n; ++i)
            p[i] = w;
    }
}

// Colour bars (16 TMS colours) shown while the VDP is disabled
static void render_test_line(uint32_t *buf, uint ly) {
    for (uint bar = 0; bar < 16; ++bar)
        fill_words(buf, bar * 20, 20, (ly < 200) ? bar : (bar & 1 ? 15 : 1));
}

#if KZ80_V9938
static void __not_in_flash_func(render_line)(uint32_t *buf, uint ly) {
    if (g_v9938.reset_req) {
        g_v9938.reset_req = false;
        v9938_reset();
    }
    update_palette();

    // 192 or 212 lines, centred in the 240 logical lines
    uint lines = v9938_lines();
    uint top = (LOGICAL_LINES - lines) / 2;
    g_v9938.vblank = ly < top || ly >= top + lines;

    if (!g_state.vdp_en) {
        render_test_line(buf, ly);
        return;
    }

    uint bg = v9938_backdrop();
    if (g_v9938.vblank) {
        fill_words(buf, 0, LINE_WORDS, bg);
        return;
    }

    uint y = ly - top;
    v9938_render_line(y, pix);

    fill_words(buf, 0, TMS_LEFT_WORDS, bg);
    fill_words(buf, TMS_LEFT_WORDS + 256, LINE_WORDS - TMS_LEFT_WORDS - 256, bg);

    uint32_t *b = buf + TMS_LEFT_WORDS;
    uint32_t *g = b + LINE_WORDS;
    uint32_t *r = g + LINE_WORDS;
    for (uint x = 0; x < 256; ++x) {
        uint c = pix[x] & 0x0f;
        b[x] = lut[0][c];
        g[x] = lut[1][c];
        r[x] = lut[2][c];
    }

    v9938_line_events(y);               // line / vertical interrupt
}
#else
static void __not_in_flash_func(render_line)(uint32_t *buf, uint ly) {
    if (!g_state.vdp_en) {
        render_test_line(buf, ly);
        return;
    }

    uint bg = vrEmuTms9918RegValue(g_vdp, TMS_REG_FG_BG_COLOR) & 0x0f;

    if (ly < TMS_TOP || ly >= TMS_TOP + TMS9918_PIXELS_Y) {
        fill_words(buf, 0, LINE_WORDS, bg);
        return;
    }

    uint y = ly - TMS_TOP;
    vrEmuTms9918ScanLine(g_vdp, (uint8_t)y, pix);

    fill_words(buf, 0, TMS_LEFT_WORDS, bg);
    fill_words(buf, TMS_LEFT_WORDS + TMS9918_PIXELS_X,
               LINE_WORDS - TMS_LEFT_WORDS - TMS9918_PIXELS_X, bg);

    uint32_t *b = buf + TMS_LEFT_WORDS;
    uint32_t *g = b + LINE_WORDS;
    uint32_t *r = g + LINE_WORDS;
    for (uint x = 0; x < TMS9918_PIXELS_X; ++x) {
        uint c = pix[x] & 0x0f;
        b[x] = lut[0][c];
        g[x] = lut[1][c];
        r[x] = lut[2][c];
    }
}

#endif

void __not_in_flash_func(core1_main)(void) {
    build_lut();                        // V9938: replaced by its palette

    dvi0.timing = &dvi_timing_640x480p_60hz;
    dvi0.ser_cfg = pizero_dvi_cfg;
    // TMDS pins are GPIO32-39: let PIO0 see GPIO16-47.
    pio_set_gpio_base(dvi0.ser_cfg.pio, 16);
    dvi_init(&dvi0, next_striped_spin_lock_num(), next_striped_spin_lock_num());

    // The DVI DMA IRQ must never be delayed by USB.
    irq_set_priority(DMA_IRQ_0, 0);
    dvi_register_irqs_this_core(&dvi0, DMA_IRQ_0);

    console_init();                     // TinyUSB, IRQ on this core

    dvi_start(&dvi0);

    // Tell core0 that video is up; it then starts serving the bus.
    multicore_fifo_push_blocking(1);

    uint ly = 0;
    for (;;) {
        uint32_t *buf;
        while (!queue_try_remove_u32(&dvi0.q_tmds_free, &buf))
            console_poll();

        render_line(buf, ly);
        queue_add_blocking_u32(&dvi0.q_tmds_valid, &buf);

#if !KZ80_V9938
        // F flag is set at the end of TMS line 191; keep the INT pin in
        // step with F/IE every few lines (also heals any cross-core race).
        if ((ly & 7) == 0 || ly == TMS_TOP + TMS9918_PIXELS_Y - 1)
            int_update();
#endif

        if (++ly == LOGICAL_LINES) {
            ly = 0;
            g_state.frames++;
#if KZ80_MSX2_MEM
            rtc_poll();
#endif
        }
    }
}
