/*
 * Native frame-buffer builder for Melora's OpenGL galaxy.
 *
 * This is a line-for-line float32 translation of GLViz._build().
 * The Python implementation remains the reference and fallback.
 *
 * The pointer table is a flat ABI because it is called through ctypes:
 * a missing/mismatched DLL simply falls back to the Python path.
 */
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#ifdef _OPENMP
#include <omp.h>
#endif

#ifdef _WIN32
#define MEL_API __declspec(dllexport)
#else
#define MEL_API
#endif

/* Pointer-table indices. Keep in sync with native/melora_native.py. */
enum {
    P_R0 = 0, P_TH0, P_Z0, P_BANDK, P_GW,
    P_G_KICK_W, P_G_BASS_W, P_G_VOCAL_W, P_G_PIANO_W,
    P_G_CORE_K, P_G_BASE_K, P_G_OUTER_W, P_G_GR_RANK, P_G_R_CLIP,
    P_G_BAND_IDX,
    P_STAR_SX, P_STAR_SY, P_STAR_PH, P_STAR_SPD, P_STAR_SZ, P_STAR_COL,
    P_SP_R, P_SP_TH, P_SP_Z, P_SP_K, P_SP_PH, P_SP_SPD,
    P_SP_KICK_W, P_SP_BASS_W, P_SP_VOCAL_W, P_SP_PIANO_W, P_SP_BI,
    P_CO2, P_CO_RAD, P_CO_RAND, P_CO_HUE,
    P_FLARE_JY, P_FLARE_JX,
    P_G_PH1, P_G_PH2, P_G_RAND,
    P_RIB_R, P_RIB_ARM, P_RIB_BANDK, P_RIB_SCATTER, P_RIB_RJ, P_RIB_Z,
    P_RIB_KICK_W, P_RIB_BASS_W, P_RIB_VOCAL_W, P_RIB_PIANO_W, P_RIB_BI,
    P_BANDS,
    P_BUF, P_LBUF, P_PREV_SX, P_PREV_SY,
    P_G_S7, P_G_C7, P_G_SZZ, P_G_CZZ,
    P_G_SARM, P_G_CARM, P_G_SFL, P_G_CFL, P_G_SFLOW, P_G_CFLOW,
    P_COUNT
};

/* Scalar-table indices. Values are doubles for ctypes simplicity. */
enum {
    S_T = 0, S_ANG, S_W, S_H, S_DPR,
    S_VOC, S_MID_S, S_TREB_S, S_ENERGY, S_FLOW, S_WIDTH, S_BRIGHT,
    S_LOWSLOW, S_HIGH, S_PHRASE, S_VOCAL_SWELL, S_AIR_SLOW, S_PLUCK,
    S_ZOOM, S_KICK, S_BEAT_PULSE, S_BEAT_AGE, S_INTEN, S_SECTION,
    S_GAIN_KICK, S_GAIN_BASS, S_GAIN_VOCAL, S_GAIN_HIGH,
    S_GAIN_WIDTH, S_GAIN_CENTROID, S_GAIN_PLUCK,
    S_MID_A_R, S_MID_A_G, S_MID_A_B,
    S_MID_B_R, S_MID_B_G, S_MID_B_B,
    S_TREB_C_R, S_TREB_C_G, S_TREB_C_B,
    S_VOC_C_R, S_VOC_C_G, S_VOC_C_B,
    S_COUNT
};

static inline float clampf(float x, float lo, float hi) {
    return x < lo ? lo : (x > hi ? hi : x);
}

static inline float mixf(float a, float b, float k) {
    return a * (1.0f - k) + b * k;
}

static inline float soft_cap(float x, float cap, float knee) {
    if (x < 0.0f) x = 0.0f;
    if (cap < 1e-4f) cap = 1e-4f;
    float t = cap * knee;
    float span = cap - t;
    if (span < 1e-4f) span = 1e-4f;
    float over = x - t;
    if (over < 0.0f) over = 0.0f;
    return x <= t ? x : t + span * (1.0f - expf(-over / span));
}

typedef struct {
    float cxp, sxp, cam, scale, cr, sr, pan_x, pan_y;
    float cx, cy, aspect, roll;
} Camera;

static inline void project_point(float x, float y, float z,
                                 const Camera *cm,
                                 float roll_sin,
                                 float *out_x, float *out_y,
                                 float *out_depth) {
    float y2 = y * cm->cxp - z * cm->sxp;
    float z3 = y * cm->sxp + z * cm->cxp + cm->cam;
    if (z3 < 0.5f) z3 = 0.5f;
    float f = cm->scale / z3;
    float sx = cm->cx + x * f / cm->aspect + cm->pan_x;
    float sy = cm->cy + y2 * f + cm->pan_y;
    if (fabsf(cm->roll) > 1e-6f) {
        float dx = sx - cm->cx;
        float dy = sy - cm->cy;
        sx = cm->cx + dx * cm->cr - dy * roll_sin;
        sy = cm->cy + dx * roll_sin + dy * cm->cr;
    }
    float dep = 1.18f - (z3 - cm->cam) * 0.42f;
    if (dep < 0.55f) dep = 0.55f;
    else if (dep > 1.25f) dep = 1.25f;
    *out_x = sx;
    *out_y = sy;
    *out_depth = dep;
}

static inline void write_point(float *seg, float sx, float sy,
                               float r, float g, float b,
                               float alpha, float size) {
    seg[0] = sx;
    seg[1] = sy;
    seg[2] = clampf(r, 0.0f, 1.0f);
    seg[3] = clampf(g, 0.0f, 1.0f);
    seg[4] = clampf(b, 0.0f, 1.0f);
    seg[5] = clampf(alpha, 0.0f, 1.0f);
    seg[6] = clampf(size, 0.8f, 220.0f);
}

MEL_API void melora_build(const float *const *p, const double *s,
                           int n_gal, int n_star, int n_rib_per, int n_spark,
                           int n_nuc, int n_flare, int n_glow,
                           int n_b, int have_prev, int preset_changed) {
    const float *r0 = p[P_R0];
    const float *th0 = p[P_TH0];
    const float *z0 = p[P_Z0];
    const float *bandk = p[P_BANDK];
    const float *gw = p[P_GW];
    const float *g_kick_w = p[P_G_KICK_W];
    const float *g_bass_w = p[P_G_BASS_W];
    const float *g_vocal_w = p[P_G_VOCAL_W];
    const float *g_piano_w = p[P_G_PIANO_W];
    const float *g_core_k = p[P_G_CORE_K];
    const float *g_base_k = p[P_G_BASE_K];
    const float *g_outer_w = p[P_G_OUTER_W];
    const float *g_gr_rank = p[P_G_GR_RANK];
    const float *g_r_clip = p[P_G_R_CLIP];
    const float *g_s7 = p[P_G_S7];
    const float *g_c7 = p[P_G_C7];
    const float *g_szz = p[P_G_SZZ];
    const float *g_czz = p[P_G_CZZ];
    const float *g_sarm = p[P_G_SARM];
    const float *g_carm = p[P_G_CARM];
    const float *g_sfl = p[P_G_SFL];
    const float *g_cfl = p[P_G_CFL];
    const float *g_sflow = p[P_G_SFLOW];
    const float *g_cflow = p[P_G_CFLOW];
    const int32_t *g_band_idx = (const int32_t *)p[P_G_BAND_IDX];
    const float *bands = p[P_BANDS];
    float *buf = (float *)p[P_BUF];
    float *lbuf = (float *)p[P_LBUF];
    float *prev_sx = (float *)p[P_PREV_SX];
    float *prev_sy = (float *)p[P_PREV_SY];

    const int32_t n_ribbon = 2 * n_rib_per;
    const int32_t n_rib_per_i = n_rib_per;
    const int32_t G0 = 0;
    const int32_t G1 = n_gal;
    const int32_t T0 = G1;
    const int32_t T1 = T0 + n_star;
    const int32_t E0 = T1;
    const int32_t E1 = E0 + n_ribbon;
    const int32_t S0 = E1;
    const int32_t S1 = S0 + n_spark;
    const int32_t C0i = S1;
    (void)G0; (void)G1; (void)T1; (void)E1; (void)S1;

    const double t = s[S_T];
    const double ang = s[S_ANG];
    const float w = (float)s[S_W];
    const float h = (float)s[S_H];
    const float dpr = (float)s[S_DPR];
    const float voc = clampf((float)s[S_VOC], 0.0f, 1.0f);
    const float mid_s = (float)s[S_MID_S];
    const float treb_s = (float)s[S_TREB_S];
    const float energy = clampf((float)s[S_ENERGY], 0.0f, 1.0f);
    const float flow = clampf((float)s[S_FLOW], 0.0f, 1.5f);
    const float bright = clampf((float)s[S_BRIGHT], 0.0f, 1.0f);
    const float inten = clampf((float)s[S_INTEN], 0.0f, 1.0f);

    /* gain block — same order as GLViz._build */
    float zoom = clampf((float)s[S_ZOOM] * (float)s[S_GAIN_KICK], 0.0f, 2.0f);
    float kick = clampf((float)s[S_KICK] * (float)s[S_GAIN_KICK], 0.0f, 1.5f);
    float beat_pulse = clampf((float)s[S_BEAT_PULSE] * (float)s[S_GAIN_KICK], 0.0f, 1.5f);
    float lowslow = clampf((float)s[S_LOWSLOW] * (float)s[S_GAIN_BASS], 0.0f, 1.5f);
    float flow_g = clampf(flow * (float)s[S_GAIN_VOCAL], 0.0f, 1.5f);
    float high = clampf((float)s[S_HIGH] * (float)s[S_GAIN_HIGH], 0.0f, 1.5f);
    float air_slow = clampf((float)s[S_AIR_SLOW] * (float)s[S_GAIN_HIGH], 0.0f, 1.5f);
    float pluck = clampf((float)s[S_PLUCK] * (float)s[S_GAIN_PLUCK], 0.0f, 1.5f);
    float width = clampf((float)s[S_WIDTH] * (float)s[S_GAIN_WIDTH], 0.0f, 1.0f);
    float bright_g = clampf((float)s[S_BRIGHT] * (float)s[S_GAIN_CENTROID], 0.0f, 1.0f);
    float phrase = (float)s[S_PHRASE];
    float vocal_swell = (float)s[S_VOCAL_SWELL];
    float ring_swell = clampf((0.70f * phrase + 0.45f * vocal_swell)
                              * (float)s[S_GAIN_VOCAL], 0.0f, 1.5f);
    float pulse = fminf(1.0f, 0.40f * lowslow + 0.75f * kick);
    float center_light = energy * (1.0f - width);
    float side_light = energy * width;
    float drive = 1.0f - expf(-2.4f * fmaxf(0.0f, fminf(1.0f, 0.35f * inten + 0.65f * energy)));
    float kick_scale = 0.012f + 0.008f * drive;
    float kick_rr = 0.050f + 0.022f * drive;
    float pluck_rr = 0.050f;
    float pluck_scale = 0.016f;
    float bass_rr = 0.026f;
    float vocal_rr = 0.050f;
    float core_lum = 0.95f + 0.32f * pulse + 0.55f * center_light;
    float macro = clampf((float)s[S_SECTION], 0.0f, 1.0f);
    float macro_drift = macro - 0.5f;
    float beat_age = (float)s[S_BEAT_AGE];
    float pulse_front = 0.16f + beat_age * 1.30f;
    int pulse_on = pulse_front <= 1.12f;
    float beat_pulse_local = beat_pulse;
    (void)beat_pulse_local;

    float aspect = fmaxf(0.2f, w / fmaxf(1.0f, h));
    float cx_n = aspect > 1.45f ? 0.425f : 0.5f;
    float cy_n = 0.365f;
    float cx = cx_n * 2.0f - 1.0f;
    float cy = 1.0f - cy_n * 2.0f;
    double pitch = 0.91 + (0.018 + 0.006 * macro_drift) * sin(t * 0.055)
        + (0.004 + 0.002 * macro_drift) * sin(t * 0.13);
    Camera cm;
    const double roll = (0.007 + 0.003 * macro_drift) * sin(t * 0.031 + 0.4);
    cm.cxp = (float)cos(pitch);
    cm.sxp = (float)sin(pitch);
    cm.cam = (float)(2.55 + (0.025 + 0.010 * macro_drift) * sin(t * 0.04));
    cm.scale = (float)(1.72 * (1.0 + kick_scale * zoom + pluck_scale * pluck));
    cm.roll = (float)roll;
    cm.cr = (float)cos(roll);
    cm.sr = (float)sin(roll);
    cm.pan_x = (float)((0.006 + 0.003 * macro_drift) * sin(t * 0.027 + 0.8));
    cm.pan_y = (float)((0.005 + 0.0025 * macro_drift) * sin(t * 0.021 + 0.2));
    cm.cx = cx;
    cm.cy = cy;
    cm.aspect = aspect;
    float unit_px = (cm.scale / cm.cam) * (h * 0.5f);

    const float mid_a[3] = {(float)s[S_MID_A_R], (float)s[S_MID_A_G], (float)s[S_MID_A_B]};
    const float mid_b[3] = {(float)s[S_MID_B_R], (float)s[S_MID_B_G], (float)s[S_MID_B_B]};
    const float treb_c[3] = {(float)s[S_TREB_C_R], (float)s[S_TREB_C_G], (float)s[S_TREB_C_B]};
    const float voc_c[3] = {(float)s[S_VOC_C_R], (float)s[S_VOC_C_G], (float)s[S_VOC_C_B]};
    const float white[3] = {1.0f, 1.0f, 1.0f};
    float spark_sr0;
    {
        const float *sp_r0 = p[P_SP_R];
        spark_sr0 = sp_r0[0] * (1.0f + kick_rr * zoom * p[P_SP_KICK_W][0]
                                + bass_rr * lowslow * p[P_SP_BASS_W][0]
                                + vocal_rr * ring_swell * p[P_SP_VOCAL_W][0]
                                + pluck_rr * pluck * p[P_SP_PIANO_W][0])
            + 0.012f * sinf((float)t * 0.30f + p[P_SP_PH][0]);
    }

#ifdef _OPENMP
    static int configured_workers = 0;
    if (configured_workers == 0) {
        // The renderer only needs enough workers to stay inside a 16.7 ms
        // 60 Hz frame.  Extra workers add scheduling latency and CPU burn,
        // especially while OBS/a DAW/other apps are already using the CPU.
        int procs = omp_get_num_procs();
        int n = procs >= 6 ? 3 : (procs >= 3 ? 2 : 1);
        const char *env_workers = getenv("MELORA_NATIVE_THREADS");
        if (env_workers) {
            int requested = atoi(env_workers);
            if (requested >= 1 && requested <= 32) n = requested;
        }
        configured_workers = n;
    }
    int n_workers = configured_workers;
#else
    int n_workers = 1;
#endif
    #pragma omp parallel num_threads(n_workers)
    {
    /* ============ background stars (screen space) ============ */
    {
        const float *ssx = p[P_STAR_SX];
        const float *ssy = p[P_STAR_SY];
        const float *sph = p[P_STAR_PH];
        const float *sspd = p[P_STAR_SPD];
        const float *ssz = p[P_STAR_SZ];
        const float *scol = p[P_STAR_COL];
        #pragma omp for schedule(static) nowait
        for (int i = 0; i < n_star; ++i) {
            float sin_v = sinf((float)(t * (float)sspd[i] * (0.5f + 2.2f * bright_g)
                                       + sph[i]));
            float tw = clampf(0.5f + 0.5f * sin_v, 0.0f, 1.0f);
            tw = powf(tw, 1.6f);
            float sx = ssx[i] + 0.004f * sinf((float)(t * 0.017) + sph[i]);
            float sy = ssy[i] + 0.003f * cosf((float)(t * 0.013) + sph[i] * 1.3f);
            float cool[3];
            for (int c = 0; c < 3; ++c) {
                float basec = (c == 0 ? 0.62f : (c == 1 ? 0.74f : 1.0f));
                cool[c] = mixf(basec, mid_a[c], scol[i] * 0.35f);
                cool[c] *= (0.55f + 0.45f * tw);
            }
            float alpha = (0.045f + 0.18f * tw) * (0.65f + 0.35f * energy);
            float star_vis = clampf((0.55f + 0.45f * macro - scol[i]) / 0.10f,
                                    0.0f, 1.0f);
            alpha *= (0.40f + 0.60f * star_vis);
            float size = (0.75f + 1.05f * tw) * ssz[i] * dpr;
            write_point(buf + (size_t)(T0 + i) * 7, sx, sy,
                        cool[0], cool[1], cool[2], alpha, size);
        }
    }

    /* ============ spiral galaxy ============ */
    {
        float core_col[3];
        float voc_mix[3];
        for (int c = 0; c < 3; ++c) {
            core_col[c] = mixf(voc_c[c], white[c], 0.12f);
            voc_mix[c] = mixf(voc_c[c], white[c], 0.22f);
        }
        float vocal_k = 0.14f * voc;
        const float ct024 = cosf((float)t * 0.24f);
        const float st024 = sinf((float)t * 0.24f);
        const float ct033 = cosf((float)t * 0.33f);
        const float st033 = sinf((float)t * 0.33f);
        const float ct010 = cosf((float)t * 0.10f);
        const float st010 = sinf((float)t * 0.10f);
        const float flick_ang = (float)t * (2.0f + 7.0f * bright_g);
        const float ctflick = cosf(flick_ang);
        const float stflick = sinf(flick_ang);
        const float flow_ang = (float)t * (1.6f + 2.8f * flow_g);
        const float ctflow = cosf(flow_ang);
        const float stflow = sinf(flow_ang);
        #pragma omp for schedule(static) nowait
        for (int i = 0; i < n_gal; ++i) {
            float r = r0[i];
            float sin7 = g_s7[i] * ct024 + g_c7[i] * st024;
            float theta = th0[i] + (float)ang * (1.0f - 0.16f * r)
                + 0.028f * sin7;
            float pulse_gal = 0.0f;
            if (pulse_on) {
                float z = (r - pulse_front) / 0.13f;
                pulse_gal = beat_pulse_local * expf(-z * z);
            }
            float rr = r * (1.0f + kick_rr * zoom * g_kick_w[i]
                           + bass_rr * lowslow * g_bass_w[i]
                           + vocal_rr * ring_swell * g_vocal_w[i]
                           + pluck_rr * pluck * g_piano_w[i]);
            float sinzz = g_szz[i] * ct033 + g_czz[i] * st033;
            float zz = z0[i] + (0.018f + 0.020f * inten)
                * sinzz * r;
            float x = rr * cosf(theta);
            float y = rr * sinf(theta);
            float sx, sy, depth;
            project_point(x, y, zz, &cm, cm.sr, &sx, &sy, &depth);

            float k1 = g_base_k[i];
            float k2 = g_core_k[i];
            float sinarm = g_sarm[i] * ct010 + g_carm[i] * st010;
            float arm_phase = 0.5f + 0.5f * sinarm;
            float k_arm = arm_phase * 0.16f;
            float cols[3];
            for (int c = 0; c < 3; ++c) {
                float base = mixf(mid_b[c], mid_a[c], k1);
                float col = mixf(base, core_col[c], k2);
                col = mixf(col, voc_c[c], k_arm);
                col = mixf(col, voc_mix[c], vocal_k);
                col = mixf(col, white[c], 0.065f * pulse_gal);
                cols[c] = col;
            }
            const float gr = p[P_G_RAND][i];
            const float outer_w = g_outer_w[i];
            const float gr_rank = g_gr_rank[i];
            const float side_k = side_light * outer_w;
            const float flick = 0.5f + 0.5f * (g_sfl[i] * ctflick
                                                + g_cfl[i] * stflick);
            const float flow_wave = 0.5f + 0.5f * (g_sflow[i] * ctflow
                                                    - g_cflow[i] * stflow);
            float lum = 1.05f + 0.32f * bands[g_band_idx[i]]
                + 0.20f * pulse_gal + 0.12f * (depth - 0.9f)
                + 0.10f * ring_swell * g_vocal_w[i]
                + 0.08f * pluck * g_piano_w[i]
                + 0.08f * air_slow * outer_w
                + 0.12f * side_k
                + (flick - 0.5f) * (0.10f + 0.28f * bright_g
                                    + 0.18f * high * outer_w)
                + (flow_wave - 0.5f) * (0.14f + 0.10f * flow_g);
            lum = soft_cap(lum, core_lum * (1.0f - 0.34f * outer_w), 0.78f);
            const float dust_vis = clampf(
                (0.55f + 0.45f * macro - gr_rank) / 0.10f, 0.0f, 1.0f);
            const float wlum = 0.55f + 0.45f * gw[i];
            const float walpha = 0.45f + 0.55f * gw[i];
            const float wsize = 0.65f + 0.35f * gw[i];
            const float row_scale =
                (0.86f - 0.20f * g_r_clip[i]) * (lum * wlum)
                * (0.76f + 0.36f * gr);
            float alpha = (0.070f + 0.32f * bands[g_band_idx[i]]
                           + 0.10f * pulse_gal + 0.06f * side_k
                           + 0.04f * air_slow * outer_w)
                * depth * (1.16f - 0.50f * g_r_clip[i]) * walpha
                * (0.72f + 0.42f * gr)
                * (1.0f + (flick - 0.5f) * (0.30f * bright_g
                                            + 0.16f * high * outer_w))
                * (1.0f + (flow_wave - 0.5f) * 0.26f * flow_g)
                * (1.0f + 0.12f * ring_swell * g_vocal_w[i])
                * (1.0f + 0.06f * pluck * g_piano_w[i])
                * (1.0f - 0.14f * outer_w)
                * (1.0f - 0.35f * outer_w * (1.0f - dust_vis));
            float size = (1.20f + 1.40f * bands[g_band_idx[i]]
                          + 0.25f * pulse_gal)
                * (0.72f + 0.42f * depth) * (0.82f + 0.30f * gr)
                * wsize * dpr;
            write_point(buf + (size_t)(G0 + i) * 7, sx, sy,
                        cols[0] * row_scale, cols[1] * row_scale,
                        cols[2] * row_scale, alpha, size);
        }
    }

    /* ============ arm-centred audio ribbons ============ */
    {
        const float *rib_r = p[P_RIB_R];
        const float *rib_arm = p[P_RIB_ARM];
        const float *rib_rj = p[P_RIB_RJ];
        const float *rib_z = p[P_RIB_Z];
        const int32_t *rib_bi = (const int32_t *)p[P_RIB_BI];
        const float *rib_kick_w = p[P_RIB_KICK_W];
        const float *rib_bass_w = p[P_RIB_BASS_W];
        const float *rib_vocal_w = p[P_RIB_VOCAL_W];
        const float *rib_piano_w = p[P_RIB_PIANO_W];
        float inner_c[3];
        for (int c = 0; c < 3; ++c) inner_c[c] = mixf(voc_c[c], white[c], 0.26f);
        float inner_k = 0.0f;
        #pragma omp for schedule(static) nowait
        for (int i = 0; i < n_ribbon; ++i) {
            float rr = rib_r[i];
            float th = rib_arm[i] + rr * 4.0f
                + (float)ang * (1.0f - 0.16f * rr)
                + p[P_RIB_SCATTER][i] * (0.075f + 0.135f * rr)
                + 0.025f * sinf(rr * 7.0f + (float)t * 0.24f + rib_arm[i] * 0.7f);
            float rr2 = rr * (1.0f + kick_rr * zoom * rib_kick_w[i]
                              + bass_rr * lowslow * rib_bass_w[i]
                              + vocal_rr * ring_swell * rib_vocal_w[i]
                              + pluck_rr * pluck * rib_piano_w[i])
                + rib_rj[i] * (0.022f + 0.035f * rr);
            float rx = rr2 * cosf(th);
            float ry = rr2 * sinf(th);
            float rz = rib_z[i] + 0.012f * sinf(
                rr * 14.0f - (float)t * 1.5f + rib_arm[i] * 2.1f);
            float sxa, sya, da;
            project_point(rx, ry, rz, &cm, cm.sr, &sxa, &sya, &da);
            float travel = powf(
                0.5f + 0.5f * sinf(rr * 10.0f
                                    - (float)t * (2.8f + 2.0f * flow_g)
                                    + rib_arm[i] * 1.7f), 2.2f);
            float aw = clampf(bands[rib_bi[i]] * (0.16f + 0.84f * travel),
                              0.0f, 1.25f);
            float tc = clampf((rr - 0.16f) / 0.91f, 0.0f, 1.0f);
            float mid_mix = clampf(tc / 0.45f, 0.0f, 1.0f);
            float outer_mix = clampf((tc - 0.38f) / 0.62f, 0.0f, 1.0f);
            float rcol[3];
            for (int c = 0; c < 3; ++c) {
                float col = mixf(inner_c[c], mid_b[c], mid_mix);
                col = mixf(col, mid_a[c], outer_mix);
                col = mixf(col, white[c], clampf(aw * 0.20f, 0.0f, 0.70f));
                rcol[c] = col;
            }
            float side_rib = side_light * outer_mix;
            float rflick = 0.5f + 0.5f * sinf(
                (float)t * (2.2f + 7.0f * bright_g) + rib_rj[i] * 6.283f + rr * 6.0f);
            float rib_factor = 0.84f + 0.55f * aw + 0.12f * side_rib
                + 0.08f * ring_swell * (1.0f - outer_mix)
                + (rflick - 0.5f) * (0.10f + 0.26f * bright_g
                                      + 0.16f * high * outer_mix);
            rib_factor = soft_cap(
                rib_factor, core_lum * (1.0f - 0.30f * outer_mix), 0.78f);
            float ralpha = clampf(
                (0.13f + 0.55f * aw + 0.08f * side_rib
                 + 0.06f * ring_swell * (1.0f - outer_mix))
                * (0.72f + 0.28f * mid_s) * da, 0.0f, 0.92f);
            ralpha *= (1.0f - 0.14f * outer_mix);
            float rsize = (1.35f + 1.40f * aw) * (0.80f + 0.35f * da) * dpr;
            write_point(buf + (size_t)(E0 + i) * 7, sxa, sya,
                        rcol[0] * rib_factor, rcol[1] * rib_factor,
                        rcol[2] * rib_factor, ralpha, rsize);
        }
        (void)inner_k;
    }

    /* ============ treble fireflies ============ */
    {
        const float *sp_r = p[P_SP_R];
        const float *sp_th = p[P_SP_TH];
        const float *sp_z = p[P_SP_Z];
        const float *sp_k = p[P_SP_K];
        const float *sp_ph = p[P_SP_PH];
        const float *sp_spd = p[P_SP_SPD];
        const float *sp_kick_w = p[P_SP_KICK_W];
        const float *sp_bass_w = p[P_SP_BASS_W];
        const float *sp_vocal_w = p[P_SP_VOCAL_W];
        const float *sp_piano_w = p[P_SP_PIANO_W];
        const int32_t *sp_bi = (const int32_t *)p[P_SP_BI];
        #pragma omp for schedule(static) nowait
        for (int i = 0; i < n_spark; ++i) {
            float r = sp_r[i];
            float sr = r * (1.0f + kick_rr * zoom * sp_kick_w[i]
                            + bass_rr * lowslow * sp_bass_w[i]
                            + vocal_rr * ring_swell * sp_vocal_w[i]
                            + pluck_rr * pluck * sp_piano_w[i])
                + 0.012f * sinf((float)t * 0.30f + sp_ph[i]);
            float sth = sp_th[i] + (float)ang * (1.0f - 0.16f * r)
                + 0.018f * sinf((float)t * 0.21f + sp_ph[i] * 0.7f);
            float sz = sp_z[i] + 0.012f * sinf((float)t * 0.50f + sp_ph[i]);
            float sx, sy, dsp;
            /* The reference Python closure captures the name `sr`, which is
               reassigned to the spark-radius vector before this layer.  Keep
               that quirk so the rendered galaxies stay pixel-for-pixel alike. */
            project_point(sr * cosf(sth), sr * sinf(sth), sz, &cm,
                          (double)sr, &sx, &sy, &dsp);
            float sb_amp = bands[sp_bi[i]];
            float tw_raw = sinf((float)t * sp_spd[i] * (0.5f + 2.4f * bright_g)
                                + sp_ph[i]);
            float tw = powf(clampf(
                0.5f + (0.5f + 0.22f * high) * tw_raw, 0.0f, 1.0f), 2.4f);
            float fcol[3];
            for (int c = 0; c < 3; ++c) fcol[c] = mixf(treb_c[c], voc_c[c], 0.20f * sp_k[i]);
            float outer = clampf((r - 0.3f) / 0.7f, 0.0f, 1.0f);
            float side_sp = side_light * outer;
            float sp_vis = clampf((0.50f + 0.50f * macro - sp_k[i]) / 0.12f,
                                  0.0f, 1.0f);
            float sp_factor = (0.72f + 0.28f * tw) * (0.86f + 0.24f * sb_amp)
                + 0.08f * air_slow * outer;
            sp_factor = soft_cap(
                sp_factor, core_lum * (1.0f - 0.24f * outer), 0.78f);
            float alpha = (0.040f + 0.44f * tw * (0.35f + 0.65f * treb_s)
                           + 0.08f * side_sp)
                * (0.75f + 0.25f * treb_s) * dsp
                * (0.45f + 0.55f * sp_vis);
            float size = (0.90f + 1.35f * tw * (0.55f + 0.45f * sp_k[i])) * dpr;
            write_point(buf + (size_t)(S0 + i) * 7, sx, sy,
                        fcol[0] * sp_factor, fcol[1] * sp_factor,
                        fcol[2] * sp_factor, alpha, size);
        }
    }

    /* ============ glowing core ============ */
    {
        float zx, zy, zd;
        project_point(0.0f, 0.0f, 0.0f, &cm, spark_sr0, &zx, &zy, &zd);
        const int core0 = C0i + n_glow;
        const float *co2 = p[P_CO2];
        const float *co_rad = p[P_CO_RAD];
        const float *co_rand = p[P_CO_RAND];
        const float *co_hue = p[P_CO_HUE];
        float vw[3];
        for (int c = 0; c < 3; ++c) vw[c] = mixf(voc_c[c], white[c], 0.16f);
        #pragma omp for schedule(static) nowait
        for (int i = 0; i < n_nuc; ++i) {
            float rad_px = unit_px * (0.008f + 0.030f * co_rad[i]
                * (1.0f + 0.12f * lowslow + 0.18f * kick));
            float sx = zx + co2[2 * i + 0] * rad_px / (w / 2.0f);
            float sy = zy + co2[2 * i + 1] * rad_px / (h / 2.0f);
            float ncol[3];
            for (int c = 0; c < 3; ++c) {
                ncol[c] = mixf(mid_a[c], vw[c], co_hue[i] * 0.72f);
            }
            float core_raw = 0.70f + 0.30f * pulse + 0.22f * co_rand[i]
                + 0.55f * center_light;
            float lum = soft_cap(core_raw, core_lum, 0.78f);
            float alpha = clampf(0.06f + 0.11f * co_rand[i] + 0.06f * pulse
                                 + 0.16f * center_light, 0.0f, 0.56f);
            float size = (0.95f + 1.30f * co_rand[i] + 0.25f * lowslow
                          + 0.35f * kick + 0.45f * center_light) * dpr;
            write_point(buf + (size_t)(core0 + i) * 7, sx, sy,
                        ncol[0] * lum, ncol[1] * lum, ncol[2] * lum,
                        alpha, size);
        }
        const int nh = (int)(n_flare * 0.56);
        const int nv = n_flare - nh;
        const float *flare_jy = p[P_FLARE_JY];
        const float *flare_jx = p[P_FLARE_JX];
        float span_x = unit_px * (0.28f + 0.16f * lowslow + 0.14f * kick);
        float span_y = unit_px * (0.16f + 0.10f * lowslow + 0.09f * kick);
        float ray_c[3];
        for (int c = 0; c < 3; ++c) ray_c[c] = mixf(mid_a[c], voc_c[c], 0.35f);
        #pragma omp for schedule(static) nowait
        for (int i = 0; i < n_flare; ++i) {
            int is_h = i < nh;
            double u = is_h
                ? (-1.0 + 2.0 * (double)i / (double)(nh > 1 ? nh - 1 : 1))
                : (-1.0 + 2.0 * (double)(i - nh) / (double)(nv > 1 ? nv - 1 : 1));
            float sx, sy;
            if (is_h) {
                sx = zx + (float)u * span_x / (w / 2.0f);
                sy = zy + flare_jy[i] * dpr / (h / 2.0f);
            } else {
                sx = zx + flare_jx[i - nh] * dpr / (w / 2.0f);
                sy = zy + (float)u * span_y / (h / 2.0f);
            }
            float taper = powf(fmaxf(0.0f, 1.0f - powf((float)(u < 0 ? -u : u), 1.5f)), 1.8f);
            float alpha = soft_cap(taper * (0.085f + 0.12f * lowslow
                                             + 0.14f * kick + 0.26f * center_light),
                                   0.44f, 0.78f);
            float size = (1.0f + 1.6f * taper) * dpr;
            write_point(buf + (size_t)(core0 + n_nuc + i) * 7, sx, sy,
                        ray_c[0] * (0.70f + 0.30f * taper),
                        ray_c[1] * (0.70f + 0.30f * taper),
                        ray_c[2] * (0.70f + 0.30f * taper), alpha, size);
        }
    }

        #pragma omp barrier
        /* ============ galaxy silk trails ============ */
        if (have_prev && !preset_changed) {
        #pragma omp for schedule(static)
        for (int i = 0; i < n_gal; ++i) {
            const float *cur = buf + (size_t)(G0 + i) * 7;
            float cx0 = cur[0], cy0 = cur[1];
            float dx = cx0 - prev_sx[i];
            float dy = cy0 - prev_sy[i];
            float ok = (dx * dx + dy * dy < 0.012f) ? 1.0f : 0.0f;
            float *a = lbuf + (size_t)(2 * i) * 7;
            float *b = lbuf + (size_t)(2 * i + 1) * 7;
            a[0] = prev_sx[i]; a[1] = prev_sy[i];
            a[2] = cur[2] * 0.30f; a[3] = cur[3] * 0.30f; a[4] = cur[4] * 0.30f;
            a[5] = cur[5] * 0.24f * ok; a[6] = 1.0f;
            b[0] = cur[0]; b[1] = cur[1];
            b[2] = cur[2] * 0.30f; b[3] = cur[3] * 0.30f; b[4] = cur[4] * 0.30f;
            b[5] = cur[5] * 0.24f * ok; b[6] = 1.0f;
            prev_sx[i] = cur[0];
            prev_sy[i] = cur[1];
        }
        } else {
        #pragma omp for schedule(static)
        for (int i = 0; i < n_gal; ++i) {
            float *a = lbuf + (size_t)(2 * i) * 7;
            float *b = lbuf + (size_t)(2 * i + 1) * 7;
            a[5] = 0.0f;
            b[5] = 0.0f;
            const float *cur = buf + (size_t)(G0 + i) * 7;
            prev_sx[i] = cur[0];
            prev_sy[i] = cur[1];
        }
        }
    }
    }
