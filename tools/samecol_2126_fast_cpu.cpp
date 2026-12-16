// Ultra-fast exact native 21x26 CKT v5.2 + doubleScore + v5.1 + 4-track ergonomics scorer.
// Mirrors tools/toned_2126_v52_load_kernel.py & tools/enumerate_toned_2126_v52.py bit-for-bit:
//   - Fixed 冰雪鹮道 word auxiliary policy: word2="21", word3="12", word4="23"
//   - Character pool (kind=0, len 2..4) independent from shared word pool (kind=1,2,3, len 3..6)
//   - Exact 120-candidate block, 6-slot soft page balancing (balanced()) at word len >= 4
//   - Generation-stamped open-addressing hash tables (zero memset per evaluation)
//   - OpenMP batch parallelism with thread-local workspaces.

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <vector>
#include <omp.h>

#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C"
#endif

static constexpr double ERR_RECOVERY_MS = 782.2;
static constexpr int N_TOKENS = 1407;
static constexpr int FINGERS[30] = {
    0,3,2,2,2,3,3,6,7,6,7,8,6,6,8,9,0,3,1,3,6,3,1,1,6,0,-1,-1,-1,-1
};
static constexpr uint8_t IS_HOME[30] = {
    1,0,0,1,0,1,1,1,0,1,1,1,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0
}; // ASDFGHJKL
static constexpr uint8_t IS_LEFT_PINKY[30] = {
    1,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,1,0,0,0,0
}; // Q(16), A(0), Z(25)
static constexpr uint8_t IS_RIGHT_PINKY[30] = {
    0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,1,0,0,0,0,0,0,0,0,0,0,0,0,0,0
}; // P(15)
static constexpr uint8_t IS_LEFT_INDEX[30] = {
    0,1,0,0,0,1,1,0,0,0,0,0,0,0,0,0,0,1,0,1,0,1,0,0,0,0,0,0,0,0
}; // R(17),T(19),F(5),G(6),V(21),B(1)
static constexpr uint8_t IS_RIGHT_INDEX[30] = {
    0,0,0,0,0,0,0,1,0,1,0,0,1,1,0,0,0,0,0,0,1,0,0,0,1,0,0,0,0,0
}; // Y(24),U(20),H(7),J(9),N(13),M(12)

// Compact finger group 0..7 matching toned_2126_v52_load_kernel.py:
// 0:QAZ, 1:WSX, 2:EDC, 3:RTFGVB, 4:YUHJNM, 5:IK, 6:OL, 7:P
static constexpr int FGROUP[30] = {
    0,3,2,2,2,3,3,4,5,4,5,6,4,4,6,7,0,3,1,3,4,3,1,1,4,0,-1,-1,-1,-1
};

struct RawRow {
    int32_t kind;
    int32_t weight;
    int32_t tok[4];
    int32_t aux[4]; // already physical 0..25 or -1
};

struct BucketSlot {
    uint64_t code;
    uint32_t gen;
    int32_t head;
    int32_t tail;
    int32_t size;
};

struct SimpleSlot {
    uint64_t code;
    uint32_t gen;
    int32_t count;
};

static constexpr uint32_t HT_CHAR_SIZE = 16384;
static constexpr uint32_t HT_CHAR_MASK = HT_CHAR_SIZE - 1;
static constexpr uint32_t HT_W3_SIZE = 131072;
static constexpr uint32_t HT_W3_MASK = HT_W3_SIZE - 1;
static constexpr uint32_t HT_WORD_SIZE = 524288;
static constexpr uint32_t HT_WORD_MASK = HT_WORD_SIZE - 1;

struct ThreadWorkspace {
    std::vector<SimpleSlot> ht_char;
    std::vector<SimpleSlot> ht_w3;
    std::vector<BucketSlot> ht_word;
    uint32_t gen_char = 1;
    uint32_t gen_w3 = 1;
    uint32_t gen_word = 1;

    std::vector<uint8_t> word_idx; // n_words * 6
    std::vector<uint8_t> word_fin; // n_words
    std::vector<int32_t> next_row; // n_words
    std::vector<int32_t> active_a;
    std::vector<int32_t> active_b;
    std::vector<int32_t> visited;
    std::vector<int32_t> bucket_rows;
    std::vector<int32_t> ranked_rows;
    std::vector<int32_t> rem_rows;
    std::vector<uint8_t> sel_flags;

    void init(size_t n_words) {
        if (ht_char.empty()) {
            ht_char.assign(HT_CHAR_SIZE, {0, 0, 0});
            ht_w3.assign(HT_W3_SIZE, {0, 0, 0});
            ht_word.assign(HT_WORD_SIZE, {0, 0, -1, -1, 0});
        }
        if (word_fin.size() < n_words) {
            word_idx.resize(n_words * 6);
            word_fin.resize(n_words);
            next_row.resize(n_words);
            active_a.reserve(n_words);
            active_b.reserve(n_words);
            visited.reserve(n_words);
            bucket_rows.reserve(4096);
            ranked_rows.reserve(4096);
            rem_rows.resize(128);
            sel_flags.resize(128);
        }
    }
};

struct CpuContext {
    std::vector<RawRow> char_rows;
    std::vector<RawRow> word_rows;
    std::vector<int32_t> w3_indices; // indices into word_rows where kind == 2
    std::vector<float> m_l2, m_l3i1, m_l3i2, m_l4i1, m_l4i2, m_l4i3;
    std::vector<float> e_l2, e_l3i1, e_l3i2, e_l4i1, e_l4i2, e_l4i3;
    double ref_v52_motor[4];
    double ref_v52_cog[4];
    double ref_v51_eff[4];
    std::vector<ThreadWorkspace> tls;
};

static CpuContext* g_ctx = nullptr;

static inline double motor_cost_v52(const uint8_t* idx, int len, const CpuContext& c, double* out_v51 = nullptr) {
    int pair = (int)idx[0] * 30 + (int)idx[1];
    if (len == 2) {
        double v = (double)c.m_l2[pair];
        if (out_v51) *out_v51 = v;
        return v;
    }
    if (len == 3) {
        int tri = pair * 30 + (int)idx[2];
        double v = (double)c.m_l3i1[tri] + (double)c.m_l3i2[tri];
        if (out_v51) *out_v51 = v;
        return v;
    }
    int first_tri = pair * 30 + (int)idx[2];
    int last_tri = ((int)idx[len - 3] * 30 + (int)idx[len - 2]) * 30 + (int)idx[len - 1];
    double val = (double)c.m_l4i1[first_tri] + (double)c.m_l4i3[last_tri];
    double roll = (double)c.e_l4i1[first_tri] + (double)c.e_l4i3[last_tri];
    for (int s = 0; s < len - 3; ++s) {
        int win = (((int)idx[s] * 30 + (int)idx[s + 1]) * 30 + (int)idx[s + 2]) * 30 + (int)idx[s + 3];
        val += (double)c.m_l4i2[win];
        roll += (double)c.e_l4i2[win];
    }
    if (out_v51) *out_v51 = val;
    if (len > 4) {
        double e1 = (double)c.e_l4i1[first_tri];
        double e2 = (double)c.e_l4i2[first_tri * 30 + (int)idx[3]];
        double e3 = (double)c.e_l4i3[((int)idx[1] * 30 + (int)idx[2]) * 30 + (int)idx[3]];
        double tail = (len == 5)
            ? (double)c.e_l2[(int)idx[3] * 30 + (int)idx[4]]
            : (1.0 - (1.0 - (double)c.e_l3i1[last_tri]) * (1.0 - (double)c.e_l3i2[last_tri]));
        val += ERR_RECOVERY_MS * (e1 + e2 + e3 + (1.0 - e1) * (1.0 - e2) * (1.0 - e3) * tail - roll);
    }
    return val;
}

static inline void balanced_sort(
    const int32_t* ids, int n, const std::vector<RawRow>& word_rows,
    std::vector<int32_t>& out, std::vector<int32_t>& rem, std::vector<uint8_t>& sel
) {
    out.resize(n);
    int out_pos = 0;
    for (int offset = 0; offset < n; offset += 120) {
        int size = std::min(120, n - offset);
        for (int i = 0; i < size; ++i) rem[i] = ids[offset + i];
        while (size > 0) {
            int page = std::min(6, size);
            int avail[3] = {0, 0, 0};
            for (int i = 0; i < size; ++i) avail[word_rows[rem[i]].kind - 1]++;
            int targets[3] = {0, 0, 0};
            for (int s = 0; s < page; ++s) {
                int chosen = -1;
                for (int g = 0; g < 3; ++g) {
                    if (targets[g] < avail[g] && (chosen < 0 || targets[g] < targets[chosen])) {
                        chosen = g;
                    }
                }
                if (chosen >= 0) targets[chosen]++;
            }
            int counts[3] = {0, 0, 0};
            for (int i = 0; i < size; ++i) sel[i] = 0;
            for (int i = 0; i < page; ++i) {
                sel[i] = 1;
                counts[word_rows[rem[i]].kind - 1]++;
            }
            for (int needed = 0; needed < 3; ++needed) {
                while (counts[needed] < targets[needed]) {
                    int repl = -1;
                    for (int i = page; i < size; ++i) {
                        if (!sel[i] && word_rows[rem[i]].kind - 1 == needed) {
                            repl = i;
                            break;
                        }
                    }
                    if (repl < 0) break;
                    int disp = -1;
                    for (int i = page - 1; i >= 0; --i) {
                        int g = word_rows[rem[i]].kind - 1;
                        if (sel[i] && counts[g] > targets[g]) {
                            disp = i;
                            break;
                        }
                    }
                    if (disp < 0) break;
                    counts[word_rows[rem[disp]].kind - 1]--;
                    counts[needed]++;
                    sel[disp] = 0;
                    sel[repl] = 1;
                }
            }
            int at = 0;
            for (int i = 0; i < size; ++i) {
                if (sel[i]) out[out_pos++] = rem[i];
                else rem[at++] = rem[i];
            }
            size = at;
        }
    }
}

struct TrackStats {
    double motor_v52;
    double motor_v51;
    double aux1;
    double aux2;
    double sel;
    double rej;
    double page;
    double keys;
    double weight;
    double fgroup[8];
    double home_hits;
    double trans_total;
    double trans_sfb;
    void clear() { std::memset(this, 0, sizeof(*this)); }
};

static inline void accum_row(
    TrackStats& ts, const uint8_t* idx, int len, int base_len, int rank,
    double weight, const CpuContext& c
) {
    double mv51 = 0.0;
    double mv52 = motor_cost_v52(idx, len, c, &mv51);
    int aux = len > base_len ? (len - base_len) : 0;
    ts.motor_v52 += weight * mv52;
    ts.motor_v51 += weight * mv51;
    if (aux >= 1) ts.aux1 += weight;
    if (aux >= 2) ts.aux2 += weight;
    if (rank > 0) ts.sel += weight;
    ts.rej += weight * (double)rank;
    ts.page += weight * (double)(rank / 6);
    ts.keys += weight * (double)len;
    ts.weight += weight;
    ts.trans_total += weight * (double)(len - 1);
    for (int j = 0; j < len; ++j) {
        uint8_t k = idx[j];
        ts.fgroup[FGROUP[k]] += weight;
        if (IS_HOME[k]) ts.home_hits += weight;
    }
    for (int j = 1; j < len; ++j) {
        if (idx[j - 1] != idx[j] && FINGERS[idx[j - 1]] == FINGERS[idx[j]]) {
            ts.trans_sfb += weight;
        }
    }
}

// Output vector per state (24 doubles):
//   0: cktV52
//   1: doubleScoreV52
//   2: cktV51
//   3: leftPinkyPeak
//   4: rightPinkyPeak
//   5: minHome
//   6: maxFingerPeak
//   7: bothIndexPeak
//   8: charSFB
//   9: word2SFB
//  10: word3SFB
//  11: word4SFB
//  12..15: effectiveMsV52 (char, w2, w3, w4)
//  16..19: motorUpperMsV52 (char, w2, w3, w4)
//  20..23: leftPinky per track (char, w2, w3, w4)
static constexpr int OUT_STRIDE = 24;

static void eval_one(const uint8_t* codes, const CpuContext& c, ThreadWorkspace& ws, double* out) {
    TrackStats tr[4];
    for (int k = 0; k < 4; ++k) tr[k].clear();

    // 1. Character pool (kind=0, lengths 2..4, independent, greedy rank==1 exits immediately)
    {
        uint32_t g = ++ws.gen_char;
        if (g == 0) {
            std::memset(ws.ht_char.data(), 0, ws.ht_char.size() * sizeof(SimpleSlot));
            g = ws.gen_char = 1;
        }
        auto& ht = ws.ht_char;
        for (const auto& r : c.char_rows) {
            uint8_t idx[4];
            int t = r.tok[0];
            idx[0] = codes[t * 2];
            idx[1] = codes[t * 2 + 1];
            idx[2] = (uint8_t)r.aux[0];
            idx[3] = (uint8_t)r.aux[1];

            uint64_t packed = 1;
            int rank = 0;
            int len = 2;
            for (int pos = 0; pos < 4; ++pos) {
                packed = (packed << 5) | (uint64_t)idx[pos];
                if (pos >= 1) {
                    uint32_t slot = (uint32_t)(((packed * 2654435761ULL) ^ (packed >> 12)) & HT_CHAR_MASK);
                    while (ht[slot].gen == g && ht[slot].code != packed) {
                        slot = (slot + 1) & HT_CHAR_MASK;
                    }
                    if (ht[slot].gen != g) {
                        ht[slot].gen = g;
                        ht[slot].code = packed;
                        ht[slot].count = 1;
                    } else {
                        ht[slot].count++;
                    }
                    rank = ht[slot].count - 1;
                    len = pos + 1;
                    if (rank == 0 || pos == 3) break;
                }
            }
            accum_row(tr[0], idx, len, 2, rank, (double)r.weight, c);
        }
    }

    // 2. Shared word pool (word2, word3, word4)
    const int n_words = (int)c.word_rows.size();
    uint8_t* widx = ws.word_idx.data();
    uint8_t* wfin = ws.word_fin.data();
    std::memset(wfin, 0, n_words);

    for (int i = 0; i < n_words; ++i) {
        const auto& r = c.word_rows[i];
        uint8_t* dst = widx + (size_t)i * 6;
        if (r.kind == 1) {
            int t0 = r.tok[0], t1 = r.tok[1];
            dst[0] = codes[t0 * 2];
            dst[1] = codes[t0 * 2 + 1];
            dst[2] = codes[t1 * 2];
            dst[3] = codes[t1 * 2 + 1];
            dst[4] = (uint8_t)r.aux[1]; // word2="21"
            dst[5] = (uint8_t)r.aux[0];
        } else if (r.kind == 2) {
            int t0 = r.tok[0], t1 = r.tok[1], t2 = r.tok[2];
            dst[0] = codes[t0 * 2];
            dst[1] = codes[t1 * 2];
            dst[2] = codes[t2 * 2];
            dst[3] = codes[t2 * 2 + 1];
            dst[4] = (uint8_t)r.aux[0]; // word3="12"
            dst[5] = (uint8_t)r.aux[1];
        } else {
            int t0 = r.tok[0], t1 = r.tok[1], t2 = r.tok[2], t3 = r.tok[3];
            dst[0] = codes[t0 * 2];
            dst[1] = codes[t1 * 2];
            dst[2] = codes[t2 * 2];
            dst[3] = codes[t3 * 2];
            dst[4] = (uint8_t)r.aux[1]; // word4="23"
            dst[5] = (uint8_t)r.aux[2];
        }
    }

    // Length == 3: ONLY word3 participates, no balanced()
    {
        uint32_t g = ++ws.gen_w3;
        if (g == 0) {
            std::memset(ws.ht_w3.data(), 0, ws.ht_w3.size() * sizeof(SimpleSlot));
            g = ws.gen_w3 = 1;
        }
        auto& ht = ws.ht_w3;
        for (int32_t i : c.w3_indices) {
            const uint8_t* idx = widx + (size_t)i * 6;
            uint64_t packed = ((((2ULL << 5) | idx[0]) << 5 | idx[1]) << 5) | idx[2];
            uint32_t slot = (uint32_t)(((packed * 2654435761ULL) ^ (packed >> 12)) & HT_W3_MASK);
            while (ht[slot].gen == g && ht[slot].code != packed) {
                slot = (slot + 1) & HT_W3_MASK;
            }
            if (ht[slot].gen != g) {
                ht[slot].gen = g;
                ht[slot].code = packed;
                ht[slot].count = 1;
                // rank == 0: finishes immediately at length 3!
                wfin[i] = 1;
                accum_row(tr[2], idx, 3, 4, 0, (double)c.word_rows[i].weight, c);
            }
            // else rank > 0 and length 3 < 6 -> continues to length 4
        }
    }

    // Build initial active list for length == 4 (in strictly increasing word_rows index order)
    ws.active_a.clear();
    for (int i = 0; i < n_words; ++i) {
        if (!wfin[i]) ws.active_a.push_back(i);
    }

    auto* cur_active = &ws.active_a;
    auto* nxt_active = &ws.active_b;

    for (int length = 4; length <= 6; ++length) {
        if (cur_active->empty()) break;
        uint32_t g = ++ws.gen_word;
        if (g == 0) {
            std::memset(ws.ht_word.data(), 0, ws.ht_word.size() * sizeof(BucketSlot));
            g = ws.gen_word = 1;
        }
        auto& ht = ws.ht_word;
        ws.visited.clear();
        for (int32_t i : *cur_active) {
            const uint8_t* idx = widx + (size_t)i * 6;
            uint64_t packed = 2ULL;
            for (int j = 0; j < length; ++j) packed = (packed << 5) | idx[j];
            uint32_t slot = (uint32_t)(((packed * 2654435761ULL) ^ (packed >> 12)) & HT_WORD_MASK);
            while (ht[slot].gen == g && ht[slot].code != packed) {
                slot = (slot + 1) & HT_WORD_MASK;
            }
            if (ht[slot].gen != g) {
                ht[slot].gen = g;
                ht[slot].code = packed;
                ht[slot].head = i;
                ht[slot].tail = i;
                ht[slot].size = 1;
                ws.visited.push_back((int32_t)slot);
            } else {
                ws.next_row[ht[slot].tail] = i;
                ht[slot].tail = i;
                ht[slot].size++;
            }
            ws.next_row[i] = -1;
        }

        for (int32_t slot : ws.visited) {
            int sz = ht[slot].size;
            if (sz == 1) {
                int32_t i = ht[slot].head;
                wfin[i] = 1;
                const auto& r = c.word_rows[i];
                accum_row(tr[r.kind], widx + (size_t)i * 6, length, 4, 0, (double)r.weight, c);
            } else {
                ws.bucket_rows.clear();
                int32_t i = ht[slot].head;
                while (i >= 0) {
                    ws.bucket_rows.push_back(i);
                    i = ws.next_row[i];
                }
                balanced_sort(ws.bucket_rows.data(), sz, c.word_rows, ws.ranked_rows, ws.rem_rows, ws.sel_flags);
                if (length < 6) {
                    int32_t winner = ws.ranked_rows[0];
                    wfin[winner] = 1;
                    const auto& r = c.word_rows[winner];
                    accum_row(tr[r.kind], widx + (size_t)winner * 6, length, 4, 0, (double)r.weight, c);
                } else {
                    for (int rank = 0; rank < sz; ++rank) {
                        int32_t wi = ws.ranked_rows[rank];
                        wfin[wi] = 1;
                        const auto& r = c.word_rows[wi];
                        accum_row(tr[r.kind], widx + (size_t)wi * 6, 6, 4, rank, (double)r.weight, c);
                    }
                }
            }
        }

        if (length < 6) {
            nxt_active->clear();
            for (int32_t i : *cur_active) {
                if (!wfin[i]) nxt_active->push_back(i);
            }
            std::swap(cur_active, nxt_active);
        }
    }

    // Aggregate CKT v5.2, doubleScoreV52, CKT v5.1, and ergonomics
    static constexpr double W[4] = {1.0, 3.0, 1.0, 1.0};
    double p_v52 = 0.0, p_dbl = 0.0, p_v51 = 0.0;
    double lp_peak = 0.0, rp_peak = 0.0, min_home = 1.0, mf_peak = 0.0, bi_peak = 0.0;

    for (int k = 0; k < 4; ++k) {
        double inv_w = 1.0 / tr[k].weight;
        double m52 = tr[k].motor_v52 * inv_w;
        double m51 = tr[k].motor_v51 * inv_w;
        double cog = (300.0 * (tr[k].aux1 + tr[k].aux2)
                    + 600.0 * tr[k].sel
                    + 50.0 * tr[k].rej
                    + 300.0 * tr[k].page) * inv_w;
        double eff52 = m52 + cog;
        double dbl52 = m52 + 2.0 * cog;
        double eff51 = m51 + cog;

        double ref_eff52 = c.ref_v52_motor[k] + c.ref_v52_cog[k];
        double ref_dbl52 = c.ref_v52_motor[k] + 2.0 * c.ref_v52_cog[k];
        double r1 = eff52 / ref_eff52;
        double r2 = dbl52 / ref_dbl52;
        double r3 = eff51 / c.ref_v51_eff[k];
        p_v52 += W[k] * r1 * r1 * r1 * r1;
        p_dbl += W[k] * r2 * r2 * r2 * r2;
        p_v51 += W[k] * r3 * r3 * r3 * r3;

        out[12 + k] = eff52;
        out[16 + k] = m52;

        double inv_keys = 1.0 / tr[k].keys;
        double lp = tr[k].fgroup[0] * inv_keys;
        double rp = tr[k].fgroup[7] * inv_keys;
        double home = tr[k].home_hits * inv_keys;
        double bi = (tr[k].fgroup[3] + tr[k].fgroup[4]) * inv_keys;
        double mf = 0.0;
        for (int fg = 0; fg < 8; ++fg) mf = std::max(mf, tr[k].fgroup[fg] * inv_keys);

        out[20 + k] = lp;
        out[8 + k] = tr[k].trans_sfb / tr[k].trans_total;

        lp_peak = std::max(lp_peak, lp);
        rp_peak = std::max(rp_peak, rp);
        min_home = std::min(min_home, home);
        mf_peak = std::max(mf_peak, mf);
        bi_peak = std::max(bi_peak, bi);
    }

    out[0] = 10.0 * std::pow(p_v52 / 6.0, 0.25);
    out[1] = 10.0 * std::pow(p_dbl / 6.0, 0.25);
    out[2] = 10.0 * std::pow(p_v51 / 6.0, 0.25);
    out[3] = lp_peak;
    out[4] = rp_peak;
    out[5] = min_home;
    out[6] = mf_peak;
    out[7] = bi_peak;
}

API int cpu_init(
    const int32_t* raw_rows, int n_rows,
    const float* m_l2, const float* m_l3i1, const float* m_l3i2,
    const float* m_l4i1, const float* m_l4i2, const float* m_l4i3,
    const float* e_l2, const float* e_l3i1, const float* e_l3i2,
    const float* e_l4i1, const float* e_l4i2, const float* e_l4i3,
    const double* ref_v52_motor, const double* ref_v52_cog, const double* ref_v51_eff,
    int n_threads
) {
    delete g_ctx;
    auto* c = new CpuContext();
    c->char_rows.reserve(6000);
    c->word_rows.reserve(n_rows);
    for (int i = 0; i < n_rows; ++i) {
        const int32_t* src = raw_rows + (size_t)i * 10;
        RawRow r;
        r.kind = src[0];
        r.weight = src[1];
        for (int j = 0; j < 4; ++j) {
            r.tok[j] = src[2 + j];
            r.aux[j] = src[6 + j];
        }
        if (r.kind == 0) {
            c->char_rows.push_back(r);
        } else {
            if (r.kind == 2) c->w3_indices.push_back((int32_t)c->word_rows.size());
            c->word_rows.push_back(r);
        }
    }
    auto cp = [](const float* p, size_t n) { return std::vector<float>(p, p + n); };
    c->m_l2 = cp(m_l2, 900);
    c->m_l3i1 = cp(m_l3i1, 27000);
    c->m_l3i2 = cp(m_l3i2, 27000);
    c->m_l4i1 = cp(m_l4i1, 27000);
    c->m_l4i2 = cp(m_l4i2, 810000);
    c->m_l4i3 = cp(m_l4i3, 27000);
    c->e_l2 = cp(e_l2, 900);
    c->e_l3i1 = cp(e_l3i1, 27000);
    c->e_l3i2 = cp(e_l3i2, 27000);
    c->e_l4i1 = cp(e_l4i1, 27000);
    c->e_l4i2 = cp(e_l4i2, 810000);
    c->e_l4i3 = cp(e_l4i3, 27000);
    for (int k = 0; k < 4; ++k) {
        c->ref_v52_motor[k] = ref_v52_motor[k];
        c->ref_v52_cog[k] = ref_v52_cog[k];
        c->ref_v51_eff[k] = ref_v51_eff[k];
    }
    if (n_threads < 1) n_threads = 1;
    omp_set_num_threads(n_threads);
    c->tls.resize(n_threads);
    for (int t = 0; t < n_threads; ++t) c->tls[t].init(c->word_rows.size());
    g_ctx = c;
    return 0;
}

API int cpu_eval_batch(const uint8_t* codes_batch, int n_states, double* out_buf) {
    if (!g_ctx) return -1;
    const auto& c = *g_ctx;
    int nt = (int)c.tls.size();
    #pragma omp parallel for schedule(dynamic, 2) num_threads(nt)
    for (int s = 0; s < n_states; ++s) {
        int tid = omp_get_thread_num();
        eval_one(codes_batch + (size_t)s * N_TOKENS * 2, c, g_ctx->tls[tid], out_buf + (size_t)s * OUT_STRIDE);
    }
    return 0;
}

// Extract resolved (len, rank) & motor/cog constants for a single layout to feed GPU QAP relabeling!
// Output arrays must be preallocated by caller:
//   char_out: n_chars * 8 uint8s (f1, r1_slot, a1, a2, len, 0, 0, 0) + char_w (double)
//   w2_out:   n_w2 * 8 uint8s    (f1, r1_slot, f2, r2_slot, a1, a2, len, 0) + w2_w (double)
//   w3_out:   n_w3 * 8 uint8s    (f1, f2, f3, r3_slot, a1, a2, len, 0) + w3_w (double)
//   meta_out: 16 doubles:
//     0..3: weights[0..3]
//     4..7: cog_total[0..3] (sum weight * cog_cost)
//     8:    w4_motor_total (constant under second-key relabeling!)
//     9..11: reserved
//     12..14: counts (n_chars, n_w2, n_w3)
API int cpu_extract_qap_rows(
    const uint8_t* codes,
    const int8_t* key_to_slot, // 26 entries: physical key 0..25 -> slot 0..25 (0..9 Row0, 10..18 Row1, 19..25 Row2)
    uint8_t* char_u8, double* char_w,
    uint8_t* w2_u8, double* w2_w,
    uint8_t* w3_u8, double* w3_w,
    double* meta_out
) {
    if (!g_ctx) return -1;
    const auto& c = *g_ctx;
    auto& ws = g_ctx->tls[0];
    double weights[4] = {0, 0, 0, 0};
    double cog_tot[4] = {0, 0, 0, 0};
    double w4_motor = 0.0;
    int nc = 0, nw2 = 0, nw3 = 0;

    // 1. Char pool
    {
        uint32_t g = ++ws.gen_char;
        if (g == 0) {
            std::memset(ws.ht_char.data(), 0, ws.ht_char.size() * sizeof(SimpleSlot));
            g = ws.gen_char = 1;
        }
        auto& ht = ws.ht_char;
        for (const auto& r : c.char_rows) {
            uint8_t idx[4];
            int t = r.tok[0];
            idx[0] = codes[t * 2];
            idx[1] = codes[t * 2 + 1];
            idx[2] = (uint8_t)r.aux[0];
            idx[3] = (uint8_t)r.aux[1];
            uint64_t packed = 1;
            int rank = 0, len = 2;
            for (int pos = 0; pos < 4; ++pos) {
                packed = (packed << 5) | (uint64_t)idx[pos];
                if (pos >= 1) {
                    uint32_t slot = (uint32_t)(((packed * 2654435761ULL) ^ (packed >> 12)) & HT_CHAR_MASK);
                    while (ht[slot].gen == g && ht[slot].code != packed) slot = (slot + 1) & HT_CHAR_MASK;
                    if (ht[slot].gen != g) { ht[slot].gen = g; ht[slot].code = packed; ht[slot].count = 1; }
                    else ht[slot].count++;
                    rank = ht[slot].count - 1;
                    len = pos + 1;
                    if (rank == 0 || pos == 3) break;
                }
            }
            double w = (double)r.weight;
            int aux = len > 2 ? (len - 2) : 0;
            weights[0] += w;
            cog_tot[0] += w * (300.0 * aux + (rank > 0 ? 600.0 : 0.0) + 50.0 * rank + 300.0 * (rank / 6));
            uint8_t* dst = char_u8 + (size_t)nc * 8;
            dst[0] = idx[0];
            dst[1] = (uint8_t)key_to_slot[idx[1]];
            dst[2] = idx[2];
            dst[3] = idx[3];
            dst[4] = (uint8_t)len;
            dst[5] = dst[6] = dst[7] = 0;
            char_w[nc++] = w;
        }
    }

    // 2. Shared word pool
    const int n_words = (int)c.word_rows.size();
    uint8_t* widx = ws.word_idx.data();
    uint8_t* wfin = ws.word_fin.data();
    std::memset(wfin, 0, n_words);
    for (int i = 0; i < n_words; ++i) {
        const auto& r = c.word_rows[i];
        uint8_t* dst = widx + (size_t)i * 6;
        if (r.kind == 1) {
            int t0 = r.tok[0], t1 = r.tok[1];
            dst[0] = codes[t0 * 2]; dst[1] = codes[t0 * 2 + 1];
            dst[2] = codes[t1 * 2]; dst[3] = codes[t1 * 2 + 1];
            dst[4] = (uint8_t)r.aux[1]; dst[5] = (uint8_t)r.aux[0];
        } else if (r.kind == 2) {
            int t0 = r.tok[0], t1 = r.tok[1], t2 = r.tok[2];
            dst[0] = codes[t0 * 2]; dst[1] = codes[t1 * 2];
            dst[2] = codes[t2 * 2]; dst[3] = codes[t2 * 2 + 1];
            dst[4] = (uint8_t)r.aux[0]; dst[5] = (uint8_t)r.aux[1];
        } else {
            int t0 = r.tok[0], t1 = r.tok[1], t2 = r.tok[2], t3 = r.tok[3];
            dst[0] = codes[t0 * 2]; dst[1] = codes[t1 * 2];
            dst[2] = codes[t2 * 2]; dst[3] = codes[t3 * 2];
            dst[4] = (uint8_t)r.aux[1]; dst[5] = (uint8_t)r.aux[2];
        }
    }

    auto emit_word = [&](int32_t i, int len, int rank) {
        const auto& r = c.word_rows[i];
        const uint8_t* idx = widx + (size_t)i * 6;
        double w = (double)r.weight;
        int aux = len > 4 ? (len - 4) : 0;
        weights[r.kind] += w;
        cog_tot[r.kind] += w * (300.0 * aux + (rank > 0 ? 600.0 : 0.0) + 50.0 * rank + 300.0 * (rank / 6));
        if (r.kind == 1) {
            uint8_t* dst = w2_u8 + (size_t)nw2 * 8;
            dst[0] = idx[0];
            dst[1] = (uint8_t)key_to_slot[idx[1]];
            dst[2] = idx[2];
            dst[3] = (uint8_t)key_to_slot[idx[3]];
            dst[4] = idx[4];
            dst[5] = idx[5];
            dst[6] = (uint8_t)len;
            dst[7] = 0;
            w2_w[nw2++] = w;
        } else if (r.kind == 2) {
            uint8_t* dst = w3_u8 + (size_t)nw3 * 8;
            dst[0] = idx[0];
            dst[1] = idx[1];
            dst[2] = idx[2];
            dst[3] = (uint8_t)key_to_slot[idx[3]];
            dst[4] = idx[4];
            dst[5] = idx[5];
            dst[6] = (uint8_t)len;
            dst[7] = 0;
            w3_w[nw3++] = w;
        } else {
            w4_motor += w * motor_cost_v52(idx, len, c);
        }
    };

    // Length == 3
    {
        uint32_t g = ++ws.gen_w3;
        if (g == 0) {
            std::memset(ws.ht_w3.data(), 0, ws.ht_w3.size() * sizeof(SimpleSlot));
            g = ws.gen_w3 = 1;
        }
        auto& ht = ws.ht_w3;
        for (int32_t i : c.w3_indices) {
            const uint8_t* idx = widx + (size_t)i * 6;
            uint64_t packed = ((((2ULL << 5) | idx[0]) << 5 | idx[1]) << 5) | idx[2];
            uint32_t slot = (uint32_t)(((packed * 2654435761ULL) ^ (packed >> 12)) & HT_W3_MASK);
            while (ht[slot].gen == g && ht[slot].code != packed) slot = (slot + 1) & HT_W3_MASK;
            if (ht[slot].gen != g) {
                ht[slot].gen = g; ht[slot].code = packed; ht[slot].count = 1;
                wfin[i] = 1;
                emit_word(i, 3, 0);
            }
        }
    }

    ws.active_a.clear();
    for (int i = 0; i < n_words; ++i) if (!wfin[i]) ws.active_a.push_back(i);
    auto* cur_active = &ws.active_a;
    auto* nxt_active = &ws.active_b;

    for (int length = 4; length <= 6; ++length) {
        if (cur_active->empty()) break;
        uint32_t g = ++ws.gen_word;
        if (g == 0) {
            std::memset(ws.ht_word.data(), 0, ws.ht_word.size() * sizeof(BucketSlot));
            g = ws.gen_word = 1;
        }
        auto& ht = ws.ht_word;
        ws.visited.clear();
        for (int32_t i : *cur_active) {
            const uint8_t* idx = widx + (size_t)i * 6;
            uint64_t packed = 2ULL;
            for (int j = 0; j < length; ++j) packed = (packed << 5) | idx[j];
            uint32_t slot = (uint32_t)(((packed * 2654435761ULL) ^ (packed >> 12)) & HT_WORD_MASK);
            while (ht[slot].gen == g && ht[slot].code != packed) slot = (slot + 1) & HT_WORD_MASK;
            if (ht[slot].gen != g) {
                ht[slot].gen = g; ht[slot].code = packed;
                ht[slot].head = i; ht[slot].tail = i; ht[slot].size = 1;
                ws.visited.push_back((int32_t)slot);
            } else {
                ws.next_row[ht[slot].tail] = i;
                ht[slot].tail = i;
                ht[slot].size++;
            }
            ws.next_row[i] = -1;
        }
        for (int32_t slot : ws.visited) {
            int sz = ht[slot].size;
            if (sz == 1) {
                int32_t i = ht[slot].head;
                wfin[i] = 1;
                emit_word(i, length, 0);
            } else {
                ws.bucket_rows.clear();
                int32_t i = ht[slot].head;
                while (i >= 0) { ws.bucket_rows.push_back(i); i = ws.next_row[i]; }
                balanced_sort(ws.bucket_rows.data(), sz, c.word_rows, ws.ranked_rows, ws.rem_rows, ws.sel_flags);
                if (length < 6) {
                    int32_t winner = ws.ranked_rows[0];
                    wfin[winner] = 1;
                    emit_word(winner, length, 0);
                } else {
                    for (int rank = 0; rank < sz; ++rank) {
                        int32_t wi = ws.ranked_rows[rank];
                        wfin[wi] = 1;
                        emit_word(wi, 6, rank);
                    }
                }
            }
        }
        if (length < 6) {
            nxt_active->clear();
            for (int32_t i : *cur_active) if (!wfin[i]) nxt_active->push_back(i);
            std::swap(cur_active, nxt_active);
        }
    }

    for (int k = 0; k < 4; ++k) {
        meta_out[k] = weights[k];
        meta_out[4 + k] = cog_tot[k];
    }
    meta_out[8] = w4_motor;
    meta_out[9] = 0.0;
    meta_out[10] = 0.0;
    meta_out[11] = 0.0;
    meta_out[12] = (double)nc;
    meta_out[13] = (double)nw2;
    meta_out[14] = (double)nw3;
    meta_out[15] = 0.0;
    return 0;
}
