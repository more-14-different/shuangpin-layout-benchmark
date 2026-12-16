// Ultra-fast exact native 21x21 CKT v5.2 full-competition + ergonomics scorer.
// Uses per-pool generation-stamped open-addressing hash tables (zero memset per eval)
// and OpenMP batch parallelism with thread-local tables.
// Exact bit-for-bit match (< 1e-12) against tools/enumerate_f19_v52_policies.py.

#include <cmath>
#include <cstdint>
#include <cstring>
#include <vector>
#include <algorithm>
#include <omp.h>

#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C"
#endif

static constexpr double ERR_RECOVERY_MS = 782.2;
static constexpr int FINGERS[30] = {
    0,3,2,2,2,3,3,6,7,6,7,8,6,6,8,9,0,3,1,3,6,3,1,1,6,0,-1,-1,-1,-1
};
static constexpr uint8_t IS_HOME[30] = {
    1,0,0,1,0,1,1,1,0,1,1,1,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0
}; // ASDFGHJKL
static constexpr uint8_t IS_TYB[30] = {
    0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,1,0,0,0,0,1,0,0,0,0,0
}; // TYB

struct TemplateRow {
    int32_t kind;
    int32_t weight;
    int32_t base_len;
    int32_t base[4];
    int32_t aux[3]; // already reordered for 21/231/14 policy!
};

struct HashSlot {
    uint64_t code;
    uint32_t gen;
    uint32_t count;
};

struct ThreadWorkspace {
    std::vector<HashSlot> ht_char; // 16384
    std::vector<HashSlot> ht_w3;   // 262144
    std::vector<HashSlot> ht_w24;  // 524288
    uint32_t gen_char = 1;
    uint32_t gen_w3 = 1;
    uint32_t gen_w24 = 1;

    void init() {
        if (ht_char.empty()) {
            ht_char.assign(16384, {0, 0, 0});
            ht_w3.assign(262144, {0, 0, 0});
            ht_w24.assign(524288, {0, 0, 0});
        }
    }
};

struct CpuContext {
    std::vector<TemplateRow> rows_char;
    std::vector<TemplateRow> rows_w3;
    std::vector<TemplateRow> rows_w24;
    std::vector<float> m_l2, m_l3i1, m_l3i2, m_l4i1, m_l4i2, m_l4i3;
    std::vector<float> e_l2, e_l3i1, e_l3i2, e_l4i1, e_l4i2, e_l4i3;
    double ref_motor[4];
    double ref_cog[4];
    std::vector<ThreadWorkspace> tls;
};

static CpuContext* g_cpu = nullptr;

static inline double motor_cost_cpu(const int* idx, int len, const CpuContext& c) {
    int pair = idx[0] * 30 + idx[1];
    if (len == 2) return (double)c.m_l2[pair];
    if (len == 3) {
        int tri = pair * 30 + idx[2];
        return (double)c.m_l3i1[tri] + (double)c.m_l3i2[tri];
    }
    int first_tri = pair * 30 + idx[2];
    int last_tri = (idx[len - 3] * 30 + idx[len - 2]) * 30 + idx[len - 1];
    double val = (double)c.m_l4i1[first_tri] + (double)c.m_l4i3[last_tri];
    double roll = (double)c.e_l4i1[first_tri] + (double)c.e_l4i3[last_tri];
    for (int s = 0; s < len - 3; ++s) {
        int win = ((idx[s] * 30 + idx[s + 1]) * 30 + idx[s + 2]) * 30 + idx[s + 3];
        val += (double)c.m_l4i2[win];
        roll += (double)c.e_l4i2[win];
    }
    if (len > 4) {
        double e1 = (double)c.e_l4i1[first_tri];
        double e2 = (double)c.e_l4i2[first_tri * 30 + idx[3]];
        double e3 = (double)c.e_l4i3[(idx[1] * 30 + idx[2]) * 30 + idx[3]];
        double tail = (len == 5)
            ? (double)c.e_l2[idx[3] * 30 + idx[4]]
            : (1.0 - (1.0 - (double)c.e_l3i1[last_tri]) * (1.0 - (double)c.e_l3i2[last_tri]));
        val += ERR_RECOVERY_MS * (e1 + e2 + e3 + (1.0 - e1) * (1.0 - e2) * (1.0 - e3) * tail - roll);
    }
    return val;
}

struct TrackAccum {
    double totals[10];
    double weight;
    double finger[10];
    double home_hits;
    double tyb_hits;
    double trans_total;
    double trans_sfb;
    void clear() {
        std::memset(this, 0, sizeof(*this));
    }
};

static inline void eval_pool(
    const std::vector<TemplateRow>& rows,
    const int32_t* phys,
    const CpuContext& c,
    std::vector<HashSlot>& ht,
    uint32_t& gen,
    uint32_t mask,
    uint64_t pool_id,
    TrackAccum* acc) {
    if (++gen == 0) {
        std::memset(ht.data(), 0, ht.size() * sizeof(HashSlot));
        gen = 1;
    }
    const uint32_t cur_gen = gen;
    HashSlot* __restrict htp = ht.data();
    int idx[6];

    for (const TemplateRow& row : rows) {
        const int kind = row.kind;
        const double w = (double)row.weight;
        const int bl = row.base_len;
        for (int j = 0; j < bl; ++j) idx[j] = phys[row.base[j]];
        const int al = (kind == 2) ? 3 : 2;
        for (int j = 0; j < al; ++j) idx[bl + j] = row.aux[j];

        uint64_t packed = pool_id;
        int j = 0;
        uint32_t rank = 1;
        const int max_len = bl + al;
        for (; j < max_len; ++j) {
            packed = (packed << 5) | (uint64_t)idx[j];
            if (j + 1 >= bl) {
                uint32_t slot = (uint32_t)(((packed * 2654435761ULL) ^ (packed >> 12)) & mask);
                while (htp[slot].gen == cur_gen && htp[slot].code != packed) {
                    slot = (slot + 1) & mask;
                }
                if (htp[slot].gen != cur_gen) {
                    htp[slot].gen = cur_gen;
                    htp[slot].code = packed;
                    htp[slot].count = 1;
                    rank = 1;
                } else {
                    rank = ++htp[slot].count;
                }
                if (rank == 1 || j + 1 == max_len) break;
            }
        }
        const int length = j + 1;
        const int aux = length - bl;
        TrackAccum& ta = acc[kind];
        ta.totals[0] += w * motor_cost_cpu(idx, length, c);
        if (aux >= 1) ta.totals[1] += w;
        if (aux >= 2) ta.totals[2] += w;
        if (aux >= 3) ta.totals[3] += w;
        if (rank > 1) {
            ta.totals[4] += w;
            ta.totals[5] += w * (double)(rank - 1);
            ta.totals[6] += w * (double)((rank - 1) / 6);
        }
        ta.totals[7] += w * (double)length;
        for (int p = 0; p < length; ++p) {
            int k = idx[p];
            if (k == 16 || k == 0 || k == 25) ta.totals[8] += w;
            if (k == 15) ta.totals[9] += w;
            ta.finger[FINGERS[k]] += w;
            if (IS_HOME[k]) ta.home_hits += w;
            if (IS_TYB[k]) ta.tyb_hits += w;
        }
        ta.trans_total += w * (double)(length - 1);
        for (int p = 1; p < length; ++p) {
            if (idx[p - 1] != idx[p] && FINGERS[idx[p - 1]] == FINGERS[idx[p]]) {
                ta.trans_sfb += w;
            }
        }
        ta.weight += w;
    }
}

static inline void finalize_metrics(const TrackAccum acc[4], const CpuContext& c, double* out) {
    static constexpr double W[4] = {1.0, 3.0, 1.0, 1.0};
    double s1 = 0.0, s2 = 0.0;
    double pinky = 0.0, rpinky = 0.0, maxf = 0.0;
    double home_floor = 1.0, tyb_peak = 0.0, sfb_mean = 0.0;
    double eff[4];

    for (int k = 0; k < 4; ++k) {
        const TrackAccum& t = acc[k];
        const double inv_w = 1.0 / t.weight;
        const double motor = t.totals[0] * inv_w;
        const double cog = (300.0 * (t.totals[1] + t.totals[2] + t.totals[3])
                          + 600.0 * t.totals[4]
                          + 50.0 * t.totals[5]
                          + 300.0 * t.totals[6]) * inv_w;
        eff[k] = motor + cog;
        double r1 = (motor + cog) / (c.ref_motor[k] + c.ref_cog[k]);
        double r2 = (motor + 2.0 * cog) / (c.ref_motor[k] + 2.0 * c.ref_cog[k]);
        double r1_2 = r1 * r1;
        double r2_2 = r2 * r2;
        s1 += W[k] * r1_2 * r1_2;
        s2 += W[k] * r2_2 * r2_2;

        const double inv_hits = 1.0 / t.totals[7];
        pinky = std::max(pinky, t.totals[8] * inv_hits);
        rpinky = std::max(rpinky, t.totals[9] * inv_hits);
        for (int f = 0; f < 10; ++f) {
            maxf = std::max(maxf, t.finger[f] * inv_hits);
        }
        home_floor = std::min(home_floor, t.home_hits * inv_hits);
        tyb_peak = std::max(tyb_peak, t.tyb_hits * inv_hits);
        sfb_mean += W[k] * (t.trans_sfb / t.trans_total);
    }

    out[0] = 10.0 * std::pow(s1 / 6.0, 0.25);
    out[1] = 10.0 * std::pow(s2 / 6.0, 0.25);
    out[2] = pinky;
    out[3] = rpinky;
    out[4] = maxf;
    out[5] = acc[0].trans_sfb / acc[0].trans_total;
    out[6] = sfb_mean / 6.0;
    out[7] = acc[0].home_hits / acc[0].totals[7];
    out[8] = home_floor;
    out[9] = tyb_peak;
    out[10] = eff[0];
    out[11] = eff[1];
    out[12] = eff[2];
    out[13] = eff[3];
}

API int cpu_v52_init(
    const int32_t* raw_rows, int n_rows,
    const float* m_l2, const float* m_l3i1, const float* m_l3i2,
    const float* m_l4i1, const float* m_l4i2, const float* m_l4i3,
    const float* e_l2, const float* e_l3i1, const float* e_l3i2,
    const float* e_l4i1, const float* e_l4i2, const float* e_l4i3,
    const double* ref_motor, const double* ref_cog,
    int max_threads) {
    if (g_cpu) { delete g_cpu; g_cpu = nullptr; }
    auto* c = new CpuContext();
    // Policy 21 / 231 / 14 orders
    static constexpr int ORDERS[4][3] = {{0, 1, 0}, {1, 0, 0}, {1, 2, 0}, {0, 3, 0}};
    c->rows_char.reserve(8000);
    c->rows_w3.reserve(80000);
    c->rows_w24.reserve(220000);
    for (int i = 0; i < n_rows; ++i) {
        const int32_t* r = raw_rows + (size_t)i * 11;
        TemplateRow tr{};
        tr.kind = r[0];
        tr.weight = r[1];
        tr.base_len = r[2];
        for (int j = 0; j < 4; ++j) tr.base[j] = r[3 + j];
        int al = (tr.kind == 2) ? 3 : 2;
        for (int j = 0; j < al; ++j) tr.aux[j] = r[7 + ORDERS[tr.kind][j]];
        if (tr.kind == 0) c->rows_char.push_back(tr);
        else if (tr.kind == 2) c->rows_w3.push_back(tr);
        else c->rows_w24.push_back(tr);
    }
    c->m_l2.assign(m_l2, m_l2 + 900);
    c->m_l3i1.assign(m_l3i1, m_l3i1 + 27000);
    c->m_l3i2.assign(m_l3i2, m_l3i2 + 27000);
    c->m_l4i1.assign(m_l4i1, m_l4i1 + 27000);
    c->m_l4i2.assign(m_l4i2, m_l4i2 + 810000);
    c->m_l4i3.assign(m_l4i3, m_l4i3 + 27000);
    c->e_l2.assign(e_l2, e_l2 + 900);
    c->e_l3i1.assign(e_l3i1, e_l3i1 + 27000);
    c->e_l3i2.assign(e_l3i2, e_l3i2 + 27000);
    c->e_l4i1.assign(e_l4i1, e_l4i1 + 27000);
    c->e_l4i2.assign(e_l4i2, e_l4i2 + 810000);
    c->e_l4i3.assign(e_l4i3, e_l4i3 + 27000);
    for (int k = 0; k < 4; ++k) {
        c->ref_motor[k] = ref_motor[k];
        c->ref_cog[k] = ref_cog[k];
    }
    if (max_threads < 1) max_threads = 1;
    if (max_threads > 16) max_threads = 16;
    c->tls.resize(max_threads);
    for (int t = 0; t < max_threads; ++t) c->tls[t].init();
    g_cpu = c;
    return 0;
}

API int cpu_v52_eval_batch(
    const int32_t* phys_batch, int n_batch, int n_threads,
    int shared_first_keys, double* out_14) {
    if (!g_cpu || n_batch <= 0) return -1;
    auto& c = *g_cpu;
    if (n_threads < 1) n_threads = 1;
    if (n_threads > (int)c.tls.size()) n_threads = (int)c.tls.size();

    // If all states in this batch share identical firstKeys, compute word3 ONCE!
    TrackAccum shared_w3;
    if (shared_first_keys) {
        shared_w3.clear();
        TrackAccum tmp[4];
        tmp[2].clear();
        eval_pool(c.rows_w3, phys_batch, c, c.tls[0].ht_w3, c.tls[0].gen_w3, 262143, 2ULL, tmp);
        shared_w3 = tmp[2];
    }

    #pragma omp parallel for schedule(dynamic, 1) num_threads(n_threads)
    for (int i = 0; i < n_batch; ++i) {
        int tid = omp_get_thread_num();
        ThreadWorkspace& ws = c.tls[tid];
        const int32_t* phys = phys_batch + (size_t)i * 80;
        TrackAccum acc[4];
        for (int k = 0; k < 4; ++k) acc[k].clear();
        eval_pool(c.rows_char, phys, c, ws.ht_char, ws.gen_char, 16383, 1ULL, acc);
        if (shared_first_keys) {
            acc[2] = shared_w3;
        } else {
            eval_pool(c.rows_w3, phys, c, ws.ht_w3, ws.gen_w3, 262143, 2ULL, acc);
        }
        eval_pool(c.rows_w24, phys, c, ws.ht_w24, ws.gen_w24, 524287, 3ULL, acc);
        finalize_metrics(acc, c, out_14 + (size_t)i * 14);
    }
    return 0;
}

API void cpu_v52_shutdown() {
    if (g_cpu) { delete g_cpu; g_cpu = nullptr; }
}
