// Exact GPU QAP relabeling scorer for 21x21 toned CKT v5.2.
// Given a fixed codebook/collision resolution (character + word2 rows),
// builds exact unary (character) and quadratic (word2) motor+block-error tables
// over all 149 within-row (old_slot -> new_key) assignments, then scores
// arbitrary batches of 21-key within-row permutations in parallel on CUDA.
//
// Precision: tables stored as float32 (matching upstream JSON <f4>), all
// accumulations and CKT v5.2 reductions performed in float64 (< 1e-11 vs CPU).

#include <cuda_runtime.h>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <vector>

#ifdef _WIN32
#define API extern "C" __declspec(dllexport)
#else
#define API extern "C"
#endif

static constexpr int N_SLOTS = 21;
static constexpr int N_STATES = 149; // 7*7 + 8*8 + 6*6
static constexpr double ERR_RECOVERY_MS = 782.2;

// Tone region physical key indices (A=0 .. Z=25)
// Upper (0..6): Q(16), W(22), E(4), R(17), T(19), Y(24), P(15)
// Home  (7..14): S(18), D(3), F(5), G(6), H(7), J(9), K(10), L(11)
// Lower (15..20): Z(25), X(23), C(2), B(1), N(13), M(12)
__constant__ int c_region_keys[21] = {
    16, 22, 4, 17, 19, 24, 15,
    18, 3, 5, 6, 7, 9, 10, 11,
    25, 23, 2, 1, 13, 12
};
__constant__ int c_slot_region[21] = {
    0,0,0,0,0,0,0,
    1,1,1,1,1,1,1,1,
    2,2,2,2,2,2
};
__constant__ int c_reg_start[3] = {0, 7, 15};
__constant__ int c_reg_len[3] = {7, 8, 6};
__constant__ int c_slot_state_base[21] = {
    0, 7, 14, 21, 28, 35, 42,
    49, 57, 65, 73, 81, 89, 97, 105,
    113, 119, 125, 131, 137, 143
};
// Finger map for A..Z (0..25), matching f19_v52_ergonomics.py
__constant__ int c_finger[26] = {
    0,3,2,2,2,3,3,6,7,6,7,8,6,6,8,9,0,3,1,3,6,3,1,1,6,0
};

struct CharRow {
    uint8_t f1, r1, a1, a2, len, pad0, pad1, pad2;
    double weight;
};

struct Word2Row {
    uint8_t f1, r1, f2, r2, a1, a2, len, pad0;
    double weight;
};

struct GpuTables {
    float *m_l2, *m_l3i1, *m_l3i2, *m_l4i1, *m_l4i2, *m_l4i3;
    float *e_l2, *e_l3i1, *e_l3i2, *e_l4i1, *e_l4i2, *e_l4i3;
};

struct GpuContext {
    GpuTables t{};
    // Pre-allocated dynamic workspace
    CharRow* d_char_rows = nullptr;
    int char_cap = 0;
    Word2Row* d_w2_rows = nullptr;
    int w2_cap = 0;
    int* d_bucket_off = nullptr;   // 442 ints
    int* d_bucket_cnt = nullptr;   // 441 ints
    double* d_u_char = nullptr;    // 149 doubles
    double* d_u_sfb = nullptr;     // 149 doubles
    double* d_q_w2 = nullptr;      // 149*149 doubles
    int* d_pair_s1 = nullptr;      // max 22201 ints
    int* d_pair_s2 = nullptr;      // max 22201 ints
    uint8_t* d_perms = nullptr;    // batch_cap * 21
    int perm_cap = 0;
    double* d_out = nullptr;       // batch_cap * 6
    int out_cap = 0;
    // Ergonomics base loads (for char and word2)
    double* d_ergo = nullptr;      // small buffer for key/finger loads
};

static GpuContext* g_ctx = nullptr;

__device__ __forceinline__ double motor_cost_dev(
    const int* idx, int len, const GpuTables& t) {
    int pair = idx[0] * 30 + idx[1];
    if (len == 2) return (double)t.m_l2[pair];
    if (len == 3) {
        int tri = pair * 30 + idx[2];
        return (double)t.m_l3i1[tri] + (double)t.m_l3i2[tri];
    }
    int first_tri = pair * 30 + idx[2];
    int last_tri = (idx[len - 3] * 30 + idx[len - 2]) * 30 + idx[len - 1];
    double val = (double)t.m_l4i1[first_tri] + (double)t.m_l4i3[last_tri];
    double roll = (double)t.e_l4i1[first_tri] + (double)t.e_l4i3[last_tri];
    for (int s = 0; s < len - 3; ++s) {
        int win = ((idx[s] * 30 + idx[s + 1]) * 30 + idx[s + 2]) * 30 + idx[s + 3];
        val += (double)t.m_l4i2[win];
        roll += (double)t.e_l4i2[win];
    }
    if (len > 4) {
        double e1 = (double)t.e_l4i1[first_tri];
        double e2 = (double)t.e_l4i2[first_tri * 30 + idx[3]];
        double e3 = (double)t.e_l4i3[(idx[1] * 30 + idx[2]) * 30 + idx[3]];
        double tail = (len == 5)
            ? (double)t.e_l2[idx[3] * 30 + idx[4]]
            : (1.0 - (1.0 - (double)t.e_l3i1[last_tri]) * (1.0 - (double)t.e_l3i2[last_tri]));
        val += ERR_RECOVERY_MS * (e1 + e2 + e3 + (1.0 - e1) * (1.0 - e2) * (1.0 - e3) * tail - roll);
    }
    return val;
}

__device__ __forceinline__ void state_to_slot_key(int st, int& slot, int& phys_key) {
    if (st < 49) {
        slot = st / 7;
        phys_key = c_region_keys[st % 7];
    } else if (st < 113) {
        int loc = st - 49;
        slot = 7 + (loc / 8);
        phys_key = c_region_keys[7 + (loc % 8)];
    } else {
        int loc = st - 113;
        slot = 15 + (loc / 6);
        phys_key = c_region_keys[15 + (loc % 6)];
    }
}

__global__ void build_char_unary_kernel(
    const CharRow* rows, int n_rows, GpuTables t,
    double* u_char, double* u_sfb) {
    int st = blockIdx.x; // 0..148
    int target_slot, phys_k;
    state_to_slot_key(st, target_slot, phys_k);

    double sum_m = 0.0;
    double sum_sfb = 0.0;
    int fk_phys = c_finger[phys_k];
    for (int i = threadIdx.x; i < n_rows; i += blockDim.x) {
        CharRow r = rows[i];
        if ((int)r.r1 != target_slot) continue;
        int idx[4] = {(int)r.f1, phys_k, (int)r.a1, (int)r.a2};
        sum_m += r.weight * motor_cost_dev(idx, (int)r.len, t);
        // Same-finger different-key transitions in character code
        if (idx[0] != phys_k && c_finger[idx[0]] == fk_phys) sum_sfb += r.weight;
        if (r.len >= 3) {
            if (phys_k != idx[2] && fk_phys == c_finger[idx[2]]) sum_sfb += r.weight;
            if (r.len == 4 && idx[2] != idx[3] && c_finger[idx[2]] == c_finger[idx[3]])
                sum_sfb += r.weight;
        }
    }
    __shared__ double sh_m[128];
    __shared__ double sh_s[128];
    sh_m[threadIdx.x] = sum_m;
    sh_s[threadIdx.x] = sum_sfb;
    __syncthreads();
    for (int s = 64; s > 0; s >>= 1) {
        if (threadIdx.x < s) {
            sh_m[threadIdx.x] += sh_m[threadIdx.x + s];
            sh_s[threadIdx.x] += sh_s[threadIdx.x + s];
        }
        __syncthreads();
    }
    if (threadIdx.x == 0) {
        u_char[st] = sh_m[0];
        u_sfb[st] = sh_s[0];
    }
}

__global__ void build_w2_qap_kernel(
    const Word2Row* rows, const int* bucket_off, const int* bucket_cnt,
    const int* pair_s1, const int* pair_s2, int n_pairs,
    GpuTables t, double* q_w2) {
    int p = blockIdx.x;
    if (p >= n_pairs) return;
    int s1 = pair_s1[p];
    int s2 = pair_s2[p];
    int r1, k1, r2, k2;
    state_to_slot_key(s1, r1, k1);
    state_to_slot_key(s2, r2, k2);
    int b = r1 * 21 + r2;
    int off = bucket_off[b];
    int cnt = bucket_cnt[b];

    double sum = 0.0;
    for (int i = threadIdx.x; i < cnt; i += blockDim.x) {
        Word2Row w = rows[off + i];
        int idx[6] = {(int)w.f1, k1, (int)w.f2, k2, (int)w.a1, (int)w.a2};
        sum += w.weight * motor_cost_dev(idx, (int)w.len, t);
    }
    __shared__ double sh[64];
    sh[threadIdx.x] = sum;
    __syncthreads();
    for (int s = 32; s > 0; s >>= 1) {
        if (threadIdx.x < s) sh[threadIdx.x] += sh[threadIdx.x + s];
        __syncthreads();
    }
    if (threadIdx.x == 0) {
        q_w2[s1 * N_STATES + s2] = sh[0];
    }
}

struct ScoreScalars {
    double w_char;
    double w_w2;
    double cog_char;
    double cog_w2;
    double ref_eff_char;
    double ref_eff_w2;
    double ref_dbl_char;
    double ref_dbl_w2;
    // Constant contribution of word3 + word4 to the weighted 4th-power sum
    // sum4_const_1 = 1*(eff_w3/ref_w3)^4 + 1*(eff_w4/ref_w4)^4
    double sum4_const_1;
    double sum4_const_2;
    double char_trans_denom;
    // Ergonomics constants from word3 & word4
    double base_pinky_w34;
    double base_rpinky_w34;
    double base_maxfinger_w34;
    // Per-track total hits (char, word2)
    double char_hits;
    double w2_hits;
    // Fixed finger loads (10 floats) for char (first+aux) and word2 (first+aux)
    double char_finger_fixed[10];
    double w2_finger_fixed[10];
    // Fixed pinky loads (left QAZ, right P) for char and word2
    double char_lpinky_fixed;
    double char_rpinky_fixed;
    double w2_lpinky_fixed;
    double w2_rpinky_fixed;
    // Rhyme-slot hit counts (21 slots) in char and word2
    double char_slot_hits[21];
    double w2_slot_hits[21];
};

__global__ void score_relabelings_kernel(
    const uint8_t* perms, int n_perms,
    const double* __restrict__ u_char,
    const double* __restrict__ u_sfb,
    const double* __restrict__ q_w2,
    ScoreScalars sc,
    double* out) {
    int tid = blockIdx.x * blockDim.x + threadIdx.x;
    if (tid >= n_perms) return;

    const uint8_t* perm = perms + (size_t)tid * N_SLOTS;
    int st[N_SLOTS];
    int pk[N_SLOTS];
    double char_m = 0.0;
    double char_sfb = 0.0;

    double cf[10], wf[10];
    #pragma unroll
    for (int f = 0; f < 10; ++f) {
        cf[f] = sc.char_finger_fixed[f];
        wf[f] = sc.w2_finger_fixed[f];
    }
    double clp = sc.char_lpinky_fixed;
    double crp = sc.char_rpinky_fixed;
    double wlp = sc.w2_lpinky_fixed;
    double wrp = sc.w2_rpinky_fixed;

    #pragma unroll
    for (int i = 0; i < N_SLOTS; ++i) {
        int loc = (int)perm[i];
        int s = c_slot_state_base[i] + loc;
        st[i] = s;
        int k = c_region_keys[c_reg_start[c_slot_region[i]] + loc];
        pk[i] = k;
        char_m += u_char[s];
        char_sfb += u_sfb[s];
        int f = c_finger[k];
        double ch = sc.char_slot_hits[i];
        double wh = sc.w2_slot_hits[i];
        cf[f] += ch;
        wf[f] += wh;
        if (k == 16 || k == 0 || k == 25) { clp += ch; wlp += wh; }
        if (k == 15) { crp += ch; wrp += wh; }
    }

    double w2_m = 0.0;
    for (int i = 0; i < N_SLOTS; ++i) {
        const double* row_ptr = q_w2 + st[i] * N_STATES;
        double acc = 0.0;
        #pragma unroll
        for (int j = 0; j < N_SLOTS; ++j) {
            acc += row_ptr[st[j]];
        }
        w2_m += acc;
    }

    double cm = char_m / sc.w_char;
    double wm = w2_m / sc.w_w2;

    double r_c1 = (cm + sc.cog_char) / sc.ref_eff_char;
    double r_w1 = (wm + sc.cog_w2) / sc.ref_eff_w2;
    double r_c1_2 = r_c1 * r_c1;
    double r_w1_2 = r_w1 * r_w1;
    double ckt_v52 = 10.0 * pow((r_c1_2 * r_c1_2 + 3.0 * r_w1_2 * r_w1_2 + sc.sum4_const_1) / 6.0, 0.25);

    double r_c2 = (cm + 2.0 * sc.cog_char) / sc.ref_dbl_char;
    double r_w2 = (wm + 2.0 * sc.cog_w2) / sc.ref_dbl_w2;
    double r_c2_2 = r_c2 * r_c2;
    double r_w2_2 = r_w2 * r_w2;
    double dbl_v52 = 10.0 * pow((r_c2_2 * r_c2_2 + 3.0 * r_w2_2 * r_w2_2 + sc.sum4_const_2) / 6.0, 0.25);

    double pinky = fmax(sc.base_pinky_w34, fmax(clp / sc.char_hits, wlp / sc.w2_hits));
    double rpinky = fmax(sc.base_rpinky_w34, fmax(crp / sc.char_hits, wrp / sc.w2_hits));
    double maxf = sc.base_maxfinger_w34;
    #pragma unroll
    for (int f = 0; f < 10; ++f) {
        maxf = fmax(maxf, fmax(cf[f] / sc.char_hits, wf[f] / sc.w2_hits));
    }
    double sfb = char_sfb / sc.char_trans_denom;

    double* o = out + (size_t)tid * 6;
    o[0] = ckt_v52;
    o[1] = dbl_v52;
    o[2] = pinky;
    o[3] = rpinky;
    o[4] = maxf;
    o[5] = sfb;
}

static bool gpu_alloc_copy(float** dst, const float* src, size_t n) {
    if (cudaMalloc(dst, n * sizeof(float)) != cudaSuccess) return false;
    if (cudaMemcpy(*dst, src, n * sizeof(float), cudaMemcpyHostToDevice) != cudaSuccess) return false;
    return true;
}

API int gpu_qap_init(
    const float* m_l2, const float* m_l3i1, const float* m_l3i2,
    const float* m_l4i1, const float* m_l4i2, const float* m_l4i3,
    const float* e_l2, const float* e_l3i1, const float* e_l3i2,
    const float* e_l4i1, const float* e_l4i2, const float* e_l4i3) {
    if (g_ctx != nullptr) return 0;
    auto* c = new GpuContext();
    if (!gpu_alloc_copy(&c->t.m_l2, m_l2, 900) ||
        !gpu_alloc_copy(&c->t.m_l3i1, m_l3i1, 27000) ||
        !gpu_alloc_copy(&c->t.m_l3i2, m_l3i2, 27000) ||
        !gpu_alloc_copy(&c->t.m_l4i1, m_l4i1, 27000) ||
        !gpu_alloc_copy(&c->t.m_l4i2, m_l4i2, 810000) ||
        !gpu_alloc_copy(&c->t.m_l4i3, m_l4i3, 27000) ||
        !gpu_alloc_copy(&c->t.e_l2, e_l2, 900) ||
        !gpu_alloc_copy(&c->t.e_l3i1, e_l3i1, 27000) ||
        !gpu_alloc_copy(&c->t.e_l3i2, e_l3i2, 27000) ||
        !gpu_alloc_copy(&c->t.e_l4i1, e_l4i1, 27000) ||
        !gpu_alloc_copy(&c->t.e_l4i2, e_l4i2, 810000) ||
        !gpu_alloc_copy(&c->t.e_l4i3, e_l4i3, 27000)) {
        delete c;
        return -1;
    }
    cudaMalloc(&c->d_bucket_off, 442 * sizeof(int));
    cudaMalloc(&c->d_bucket_cnt, 441 * sizeof(int));
    cudaMalloc(&c->d_u_char, N_STATES * sizeof(double));
    cudaMalloc(&c->d_u_sfb, N_STATES * sizeof(double));
    cudaMalloc(&c->d_q_w2, N_STATES * N_STATES * sizeof(double));
    cudaMalloc(&c->d_pair_s1, N_STATES * N_STATES * sizeof(int));
    cudaMalloc(&c->d_pair_s2, N_STATES * N_STATES * sizeof(int));
    g_ctx = c;
    return 0;
}

API int gpu_qap_prepare(
    const CharRow* char_rows, int n_char,
    const Word2Row* w2_rows, int n_w2,
    const int* bucket_off, const int* bucket_cnt) {
    if (!g_ctx) return -1;
    auto* c = g_ctx;
    if (n_char > c->char_cap) {
        cudaFree(c->d_char_rows);
        cudaMalloc(&c->d_char_rows, (size_t)n_char * sizeof(CharRow));
        c->char_cap = n_char;
    }
    if (n_w2 > c->w2_cap) {
        cudaFree(c->d_w2_rows);
        cudaMalloc(&c->d_w2_rows, (size_t)n_w2 * sizeof(Word2Row));
        c->w2_cap = n_w2;
    }
    cudaMemcpy(c->d_char_rows, char_rows, (size_t)n_char * sizeof(CharRow), cudaMemcpyHostToDevice);
    cudaMemcpy(c->d_w2_rows, w2_rows, (size_t)n_w2 * sizeof(Word2Row), cudaMemcpyHostToDevice);
    cudaMemcpy(c->d_bucket_off, bucket_off, 442 * sizeof(int), cudaMemcpyHostToDevice);
    cudaMemcpy(c->d_bucket_cnt, bucket_cnt, 441 * sizeof(int), cudaMemcpyHostToDevice);
    cudaMemset(c->d_q_w2, 0, N_STATES * N_STATES * sizeof(double));

    // Build list of valid (s1, s2) pairs whose bucket is non-empty
    std::vector<int> ps1, ps2;
    ps1.reserve(N_STATES * N_STATES);
    ps2.reserve(N_STATES * N_STATES);
    auto slot_of = [](int st) {
        if (st < 49) return st / 7;
        if (st < 113) return 7 + (st - 49) / 8;
        return 15 + (st - 113) / 6;
    };
    auto loc_of = [](int st) {
        if (st < 49) return st % 7;
        if (st < 113) return (st - 49) % 8;
        return (st - 113) % 6;
    };
    for (int s1 = 0; s1 < N_STATES; ++s1) {
        int r1 = slot_of(s1);
        int l1 = loc_of(s1);
        for (int s2 = 0; s2 < N_STATES; ++s2) {
            int r2 = slot_of(s2);
            if (bucket_cnt[r1 * 21 + r2] == 0) continue;
            if (r1 == r2 && s1 != s2) continue;
            // Same region, different slots cannot map to same key in bijection
            if (r1 != r2 && ((r1 < 7 && r2 < 7) || (r1 >= 7 && r1 < 15 && r2 >= 7 && r2 < 15) || (r1 >= 15 && r2 >= 15))) {
                if (l1 == loc_of(s2)) continue;
            }
            ps1.push_back(s1);
            ps2.push_back(s2);
        }
    }
    int n_pairs = (int)ps1.size();
    cudaMemcpy(c->d_pair_s1, ps1.data(), (size_t)n_pairs * sizeof(int), cudaMemcpyHostToDevice);
    cudaMemcpy(c->d_pair_s2, ps2.data(), (size_t)n_pairs * sizeof(int), cudaMemcpyHostToDevice);

    build_char_unary_kernel<<<N_STATES, 128>>>(c->d_char_rows, n_char, c->t, c->d_u_char, c->d_u_sfb);
    if (n_pairs > 0) {
        build_w2_qap_kernel<<<n_pairs, 64>>>(
            c->d_w2_rows, c->d_bucket_off, c->d_bucket_cnt,
            c->d_pair_s1, c->d_pair_s2, n_pairs, c->t, c->d_q_w2);
    }
    cudaError_t err = cudaDeviceSynchronize();
    return err == cudaSuccess ? n_pairs : -(int)err;
}

API int gpu_qap_score_batch(
    const uint8_t* perms, int n_perms,
    const ScoreScalars* scalars, double* out_host) {
    if (!g_ctx || n_perms <= 0) return -1;
    auto* c = g_ctx;
    if (n_perms > c->perm_cap) {
        cudaFree(c->d_perms);
        cudaMalloc(&c->d_perms, (size_t)n_perms * N_SLOTS);
        c->perm_cap = n_perms;
    }
    if (n_perms > c->out_cap) {
        cudaFree(c->d_out);
        cudaMalloc(&c->d_out, (size_t)n_perms * 6 * sizeof(double));
        c->out_cap = n_perms;
    }
    cudaMemcpy(c->d_perms, perms, (size_t)n_perms * N_SLOTS, cudaMemcpyHostToDevice);
    int threads = 256;
    int blocks = (n_perms + threads - 1) / threads;
    score_relabelings_kernel<<<blocks, threads>>>(
        c->d_perms, n_perms, c->d_u_char, c->d_u_sfb, c->d_q_w2, *scalars, c->d_out);
    cudaError_t err = cudaDeviceSynchronize();
    if (err != cudaSuccess) return -(int)err;
    cudaMemcpy(out_host, c->d_out, (size_t)n_perms * 6 * sizeof(double), cudaMemcpyDeviceToHost);
    return 0;
}

API void gpu_qap_shutdown() {
    if (!g_ctx) return;
    auto* c = g_ctx;
    cudaFree(c->t.m_l2); cudaFree(c->t.m_l3i1); cudaFree(c->t.m_l3i2);
    cudaFree(c->t.m_l4i1); cudaFree(c->t.m_l4i2); cudaFree(c->t.m_l4i3);
    cudaFree(c->t.e_l2); cudaFree(c->t.e_l3i1); cudaFree(c->t.e_l3i2);
    cudaFree(c->t.e_l4i1); cudaFree(c->t.e_l4i2); cudaFree(c->t.e_l4i3);
    cudaFree(c->d_char_rows); cudaFree(c->d_w2_rows);
    cudaFree(c->d_bucket_off); cudaFree(c->d_bucket_cnt);
    cudaFree(c->d_u_char); cudaFree(c->d_u_sfb); cudaFree(c->d_q_w2);
    cudaFree(c->d_pair_s1); cudaFree(c->d_pair_s2);
    cudaFree(c->d_perms); cudaFree(c->d_out);
    delete c;
    g_ctx = nullptr;
}
